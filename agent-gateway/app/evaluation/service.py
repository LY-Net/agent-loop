"""Agent Evaluation 数据集与评测运行编排。"""

import time

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.evaluation.metrics import EvaluationMetricEngine
from app.evaluation.repository import EvaluationRepository
from app.evaluation.schemas import (
    EvaluationCaseCreate,
    EvaluationCaseResponse,
    EvaluationDatasetCreate,
    EvaluationDatasetResponse,
    EvaluationExpectedOutput,
    EvaluationObservation,
    EvaluationResultResponse,
    EvaluationRunCompareResponse,
    EvaluationRunComparisonItem,
    EvaluationRunCreate,
    EvaluationRunDetail,
    EvaluationRunSummary,
)
from app.evaluation.trace_adapter import TraceObservationAdapter


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class EvaluationService:
    def __init__(
        self,
        session: AsyncSession,
        metric_engine: type[EvaluationMetricEngine] = EvaluationMetricEngine,
    ):
        self.session = session
        self.repository = EvaluationRepository(session)
        self.metric_engine = metric_engine
        self.trace_adapter = TraceObservationAdapter(session)

    async def create_dataset(
        self,
        payload: EvaluationDatasetCreate,
    ) -> EvaluationDatasetResponse:
        existing = await self.repository.find_dataset(
            payload.name.strip(),
            payload.version.strip(),
        )

        if existing is not None:
            raise ValueError(
                "同名同版本的评测数据集已存在: "
                f"{payload.name}@{payload.version}"
            )

        try:
            dataset = await self.repository.create_dataset(payload)
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise ValueError(
                "同名同版本的评测数据集已存在: "
                f"{payload.name}@{payload.version}"
            ) from exc

        return EvaluationDatasetResponse.model_validate(dataset)

    async def get_dataset(
        self,
        dataset_id: str,
    ) -> EvaluationDatasetResponse:
        dataset = await self.repository.get_dataset(dataset_id)

        if dataset is None:
            raise ValueError(f"评测数据集不存在: {dataset_id}")

        return EvaluationDatasetResponse.model_validate(dataset)

    async def list_datasets(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> list[EvaluationDatasetResponse]:
        datasets = await self.repository.list_datasets(limit, offset)
        return [
            EvaluationDatasetResponse.model_validate(item)
            for item in datasets
        ]

    async def archive_dataset(
        self,
        dataset_id: str,
    ) -> EvaluationDatasetResponse:
        dataset = await self.repository.get_dataset(dataset_id)

        if dataset is None:
            raise ValueError(f"评测数据集不存在: {dataset_id}")

        dataset.status = "archived"
        dataset.updated_at = utc_now()
        await self.session.commit()
        return EvaluationDatasetResponse.model_validate(dataset)

    async def create_case(
        self,
        dataset_id: str,
        payload: EvaluationCaseCreate,
    ) -> EvaluationCaseResponse:
        dataset = await self.repository.get_dataset(dataset_id)

        if dataset is None:
            raise ValueError(f"评测数据集不存在: {dataset_id}")

        if dataset.status != "active":
            raise ValueError("已归档的评测数据集不能新增用例")

        if await self.repository.dataset_has_runs(dataset_id):
            raise ValueError(
                "已有评测运行的数据集不能再新增用例，"
                "请创建新的数据集版本"
            )

        existing = await self.repository.find_case(
            dataset_id,
            payload.case_key.strip(),
        )

        if existing is not None:
            raise ValueError(
                f"评测用例 case_key 已存在: {payload.case_key}"
            )

        try:
            evaluation_case = await self.repository.create_case(
                dataset_id,
                payload,
            )
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise ValueError(
                f"评测用例 case_key 已存在: {payload.case_key}"
            ) from exc

        return EvaluationCaseResponse.model_validate(evaluation_case)

    async def list_cases(
        self,
        dataset_id: str,
    ) -> list[EvaluationCaseResponse]:
        if await self.repository.get_dataset(dataset_id) is None:
            raise ValueError(f"评测数据集不存在: {dataset_id}")

        cases = await self.repository.list_cases(dataset_id)
        return [
            EvaluationCaseResponse.model_validate(item)
            for item in cases
        ]

    @staticmethod
    def _build_case_snapshot(
        dataset: Any,
        evaluation_case: Any,
    ) -> dict[str, Any]:
        return {
            "dataset": {
                "dataset_id": dataset.dataset_id,
                "name": dataset.name,
                "version": dataset.version,
            },
            "case_key": evaluation_case.case_key,
            "name": evaluation_case.name,
            "user_input": evaluation_case.user_input,
            "expected_output": evaluation_case.expected_output,
            "tags": evaluation_case.tags,
            "weight": evaluation_case.weight,
            "pass_threshold": evaluation_case.pass_threshold,
        }

    @staticmethod
    def _with_run_metadata(
        observation: EvaluationObservation,
        payload: EvaluationRunCreate,
    ) -> EvaluationObservation:
        updates = {}

        if observation.model_name is None and payload.model_name:
            updates["model_name"] = payload.model_name

        if observation.prompt_version is None and payload.prompt_version:
            updates["prompt_version"] = payload.prompt_version

        return (
            observation.model_copy(update=updates)
            if updates
            else observation
        )

    async def create_run(
        self,
        payload: EvaluationRunCreate,
    ) -> EvaluationRunDetail:
        started_clock = time.perf_counter()
        dataset = await self.repository.get_dataset(payload.dataset_id)

        if dataset is None:
            raise ValueError(
                f"评测数据集不存在: {payload.dataset_id}"
            )

        dataset_cases = await self.repository.list_cases(payload.dataset_id)
        dataset_case_ids = {item.case_id for item in dataset_cases}
        input_by_case_id = {
            item.case_id: item
            for item in payload.cases
        }
        submitted_case_ids = set(input_by_case_id)
        unknown_case_ids = submitted_case_ids - dataset_case_ids

        if unknown_case_ids:
            raise ValueError(
                "以下用例不属于目标数据集: "
                + ", ".join(sorted(unknown_case_ids))
            )

        if payload.require_all_cases and submitted_case_ids != dataset_case_ids:
            missing = dataset_case_ids - submitted_case_ids
            raise ValueError(
                "完整评测运行缺少用例: "
                + ", ".join(sorted(missing))
            )

        selected_cases = [
            item
            for item in dataset_cases
            if item.case_id in submitted_case_ids
        ]

        if not selected_cases:
            raise ValueError("评测运行至少需要一个有效用例")

        run_config = dict(payload.config)
        run_config["require_all_cases"] = payload.require_all_cases
        run_config["dataset_version"] = dataset.version
        run_config["case_ids"] = sorted(submitted_case_ids)

        try:
            run = await self.repository.create_run(
                dataset_id=payload.dataset_id,
                name=payload.name,
                model_name=payload.model_name,
                prompt_version=payload.prompt_version,
                config=run_config,
                total_cases=len(selected_cases),
            )
            case_evaluations = []
            observations = []

            for evaluation_case in selected_cases:
                case_input = input_by_case_id[evaluation_case.case_id]
                observation = (
                    await self.trace_adapter.build(case_input.trace_id)
                    if case_input.trace_id is not None
                    else case_input.observation
                )

                if observation is None:
                    raise ValueError(
                        f"评测用例缺少执行观测: {evaluation_case.case_id}"
                    )

                observation = self._with_run_metadata(
                    observation,
                    payload,
                )
                expected = EvaluationExpectedOutput.model_validate(
                    evaluation_case.expected_output
                )
                evaluated = self.metric_engine.evaluate_case(
                    expected=expected,
                    actual=observation,
                    pass_threshold=evaluation_case.pass_threshold,
                )
                case_evaluations.append((evaluated, evaluation_case.weight))
                observations.append(observation)

                await self.repository.create_result(
                    run_id=run.evaluation_run_id,
                    case_id=evaluation_case.case_id,
                    trace_id=case_input.trace_id,
                    case_snapshot=self._build_case_snapshot(
                        dataset,
                        evaluation_case,
                    ),
                    actual_output=observation.model_dump(mode="json"),
                    metrics=evaluated.metrics,
                    passed=evaluated.passed,
                    score=evaluated.score,
                    failure_reasons=evaluated.failure_reasons,
                    duration_ms=observation.duration_ms,
                    token_usage=observation.token_usage,
                )

            run.metrics = self.metric_engine.aggregate(
                case_evaluations,
                observations,
            )
            run.completed_cases = len(selected_cases)
            run.passed_cases = sum(
                item.passed
                for item, _ in case_evaluations
            )
            run.status = "completed"
            run.ended_at = utc_now()
            run.duration_ms = int(
                (time.perf_counter() - started_clock) * 1000
            )
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

        return await self.get_run(run.evaluation_run_id)

    async def get_run(self, run_id: str) -> EvaluationRunDetail:
        run = await self.repository.get_run(run_id)

        if run is None:
            raise ValueError(f"评测运行不存在: {run_id}")

        results = await self.repository.list_results(run_id)
        summary = EvaluationRunSummary.model_validate(run)
        return EvaluationRunDetail(
            **summary.model_dump(),
            results=[
                EvaluationResultResponse.model_validate(item)
                for item in results
            ],
        )

    async def list_runs(
        self,
        dataset_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[EvaluationRunSummary]:
        runs = await self.repository.list_runs(
            dataset_id=dataset_id,
            limit=limit,
            offset=offset,
        )
        return [
            EvaluationRunSummary.model_validate(item)
            for item in runs
        ]

    async def compare_runs(
        self,
        run_ids: list[str],
    ) -> EvaluationRunCompareResponse:
        runs = []

        for run_id in run_ids:
            run = await self.repository.get_run(run_id)

            if run is None:
                raise ValueError(f"评测运行不存在: {run_id}")

            if run.status != "completed":
                raise ValueError(f"评测运行尚未完成: {run_id}")

            runs.append(run)

        dataset_ids = {item.dataset_id for item in runs}

        if len(dataset_ids) != 1:
            raise ValueError("只能比较同一数据集上的评测运行")

        case_sets = {
            tuple(item.config.get("case_ids") or [])
            for item in runs
        }

        if len(case_sets) != 1:
            raise ValueError("只能比较使用同一组用例的评测运行")

        baseline = runs[0]
        comparison_items = []

        for run in runs:
            deltas = {}

            for key, baseline_value in baseline.metrics.items():
                current_value = run.metrics.get(key)

                if (
                    isinstance(baseline_value, (int, float))
                    and not isinstance(baseline_value, bool)
                    and isinstance(current_value, (int, float))
                    and not isinstance(current_value, bool)
                ):
                    deltas[key] = float(current_value - baseline_value)

            comparison_items.append(EvaluationRunComparisonItem(
                evaluation_run_id=run.evaluation_run_id,
                model_name=run.model_name,
                prompt_version=run.prompt_version,
                metrics=run.metrics,
                delta_from_baseline=deltas,
            ))

        return EvaluationRunCompareResponse(
            baseline_run_id=baseline.evaluation_run_id,
            runs=comparison_items,
        )
