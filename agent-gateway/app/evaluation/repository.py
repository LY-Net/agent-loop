"""Agent Evaluation 数据访问层。"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.evaluation.schemas import (
    EvaluationCaseCreate,
    EvaluationDatasetCreate,
)
from app.models.evaluation import (
    EvaluationCase,
    EvaluationDataset,
    EvaluationResult,
    EvaluationRun,
)


class EvaluationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def find_dataset(
        self,
        name: str,
        version: str,
    ) -> EvaluationDataset | None:
        return await self.session.scalar(
            select(EvaluationDataset).where(
                EvaluationDataset.name == name,
                EvaluationDataset.version == version,
            )
        )

    async def create_dataset(
        self,
        payload: EvaluationDatasetCreate,
    ) -> EvaluationDataset:
        dataset = EvaluationDataset(
            name=payload.name.strip(),
            version=payload.version.strip(),
            description=payload.description,
            metadata_json=payload.metadata,
        )
        self.session.add(dataset)
        await self.session.flush()
        return dataset

    async def get_dataset(
        self,
        dataset_id: str,
    ) -> EvaluationDataset | None:
        return await self.session.get(EvaluationDataset, dataset_id)

    async def list_datasets(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> list[EvaluationDataset]:
        result = await self.session.scalars(
            select(EvaluationDataset)
            .order_by(
                EvaluationDataset.created_at.desc(),
                EvaluationDataset.dataset_id,
            )
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())

    async def find_case(
        self,
        dataset_id: str,
        case_key: str,
    ) -> EvaluationCase | None:
        return await self.session.scalar(
            select(EvaluationCase).where(
                EvaluationCase.dataset_id == dataset_id,
                EvaluationCase.case_key == case_key,
            )
        )

    async def create_case(
        self,
        dataset_id: str,
        payload: EvaluationCaseCreate,
    ) -> EvaluationCase:
        evaluation_case = EvaluationCase(
            dataset_id=dataset_id,
            case_key=payload.case_key.strip(),
            name=payload.name.strip(),
            user_input=payload.user_input.strip(),
            expected_output=payload.expected_output.model_dump(mode="json"),
            tags=payload.tags,
            weight=payload.weight,
            pass_threshold=payload.pass_threshold,
        )
        self.session.add(evaluation_case)
        await self.session.flush()
        return evaluation_case

    async def list_cases(
        self,
        dataset_id: str,
    ) -> list[EvaluationCase]:
        result = await self.session.scalars(
            select(EvaluationCase)
            .where(EvaluationCase.dataset_id == dataset_id)
            .order_by(EvaluationCase.case_key, EvaluationCase.case_id)
        )
        return list(result.all())

    async def dataset_has_runs(self, dataset_id: str) -> bool:
        run_id = await self.session.scalar(
            select(EvaluationRun.evaluation_run_id)
            .where(EvaluationRun.dataset_id == dataset_id)
            .limit(1)
        )
        return run_id is not None

    async def create_run(
        self,
        *,
        dataset_id: str,
        name: str,
        model_name: str | None,
        prompt_version: str | None,
        config: dict[str, Any],
        total_cases: int,
    ) -> EvaluationRun:
        run = EvaluationRun(
            dataset_id=dataset_id,
            name=name.strip(),
            model_name=model_name,
            prompt_version=prompt_version,
            config=config,
            total_cases=total_cases,
        )
        self.session.add(run)
        await self.session.flush()
        return run

    async def create_result(
        self,
        *,
        run_id: str,
        case_id: str,
        trace_id: str | None,
        case_snapshot: dict[str, Any],
        actual_output: dict[str, Any],
        metrics: dict[str, Any],
        passed: bool,
        score: float,
        failure_reasons: list[str],
        duration_ms: int | None,
        token_usage: int | None,
    ) -> EvaluationResult:
        result = EvaluationResult(
            evaluation_run_id=run_id,
            case_id=case_id,
            trace_id=trace_id,
            case_snapshot=case_snapshot,
            actual_output=actual_output,
            metrics=metrics,
            passed=passed,
            score=score,
            failure_reasons=failure_reasons,
            duration_ms=duration_ms,
            token_usage=token_usage,
        )
        self.session.add(result)
        await self.session.flush()
        return result

    async def get_run(self, run_id: str) -> EvaluationRun | None:
        return await self.session.get(EvaluationRun, run_id)

    async def list_runs(
        self,
        dataset_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[EvaluationRun]:
        statement = select(EvaluationRun)

        if dataset_id is not None:
            statement = statement.where(
                EvaluationRun.dataset_id == dataset_id
            )

        result = await self.session.scalars(
            statement
            .order_by(
                EvaluationRun.created_at.desc(),
                EvaluationRun.evaluation_run_id,
            )
            .offset(offset)
            .limit(limit)
        )
        return list(result.all())

    async def list_results(
        self,
        run_id: str,
    ) -> list[EvaluationResult]:
        result = await self.session.scalars(
            select(EvaluationResult)
            .where(EvaluationResult.evaluation_run_id == run_id)
            .order_by(EvaluationResult.created_at, EvaluationResult.result_id)
        )
        return list(result.all())
