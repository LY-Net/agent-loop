"""Agent Evaluation 持久化、Trace 回放与版本对比集成测试。"""

import asyncio
import uuid

from sqlalchemy import delete, select

from app.api.v1.evaluations import router as evaluation_router
from app.db.session import AsyncSessionLocal
from app.evaluation.schemas import (
    EvaluationCaseCreate,
    EvaluationDatasetCreate,
    EvaluationExpectedOutput,
    EvaluationObservation,
    EvaluationRunCaseInput,
    EvaluationRunCreate,
    ExpectedToolCall,
    ObservedToolCall,
)
from app.evaluation.service import EvaluationService
from app.main import app
from app.models.evaluation import (
    EvaluationCase,
    EvaluationDataset,
    EvaluationResult,
    EvaluationRun,
)
from app.models.observability import AgentRun, AgentSpan, AgentTrace


async def create_trace_fixture(trace_id: str, run_id: str):
    async with AsyncSessionLocal() as session:
        session.add(AgentTrace(
            trace_id=trace_id,
            request_id=str(uuid.uuid4()),
            user_id="evaluation-test-user",
            session_id=f"evaluation-{trace_id}",
            status="success",
            input_data={
                "message": "执行 Trace 评测",
                "metadata": {"prompt_version": "trace-v1"},
            },
            output_data={
                "intent": {"final_intent": "trace_intent"},
                "execution_status": "completed",
                "answer": "Trace 任务已经完成。",
                "errors": [],
                "execution_plan": {
                    "steps": [
                        {
                            "step_type": "rag_retrieval",
                            "output_data": {
                                "retrieval_type": "rag",
                                "results": [
                                    {"document_id": "trace-doc-1"}
                                ],
                            },
                        },
                        {
                            "step_type": "llm_generation",
                            "output_data": {
                                "model": "trace-model",
                                "usage": {"total_tokens": 33},
                            },
                        },
                    ]
                },
            },
            duration_ms=123,
        ))
        await session.flush()
        session.add(AgentRun(
            run_id=run_id,
            trace_id=trace_id,
            agent_name="evaluation-test-agent",
            status="success",
            input_data={"message": "执行 Trace 评测"},
            output_data={},
            duration_ms=123,
        ))
        await session.flush()
        session.add(AgentSpan(
            trace_id=trace_id,
            run_id=run_id,
            span_name="tool_execution",
            span_type="tool_execution",
            status="success",
            input_data={
                "tool_name": "trace_tool",
                "arguments": {"city": "上海"},
            },
            output_data={
                "tool_name": "trace_tool",
                "success": True,
            },
            duration_ms=20,
        ))
        await session.commit()


async def cleanup(
    dataset_id: str | None,
    trace_id: str,
):
    async with AsyncSessionLocal() as session:
        if dataset_id:
            run_ids = [
                item
                for item in (
                    await session.scalars(
                        select(EvaluationRun.evaluation_run_id)
                        .where(EvaluationRun.dataset_id == dataset_id)
                    )
                ).all()
            ]

            if run_ids:
                await session.execute(
                    delete(EvaluationResult).where(
                        EvaluationResult.evaluation_run_id.in_(run_ids)
                    )
                )
                await session.execute(
                    delete(EvaluationRun).where(
                        EvaluationRun.evaluation_run_id.in_(run_ids)
                    )
                )

            await session.execute(
                delete(EvaluationCase).where(
                    EvaluationCase.dataset_id == dataset_id
                )
            )
            await session.execute(
                delete(EvaluationDataset).where(
                    EvaluationDataset.dataset_id == dataset_id
                )
            )

        await session.execute(
            delete(AgentSpan).where(AgentSpan.trace_id == trace_id)
        )
        await session.execute(
            delete(AgentRun).where(AgentRun.trace_id == trace_id)
        )
        await session.execute(
            delete(AgentTrace).where(AgentTrace.trace_id == trace_id)
        )
        await session.commit()


def build_manual_observation():
    return EvaluationObservation(
        intent="manual_intent",
        tool_calls=[
            ObservedToolCall(
                tool_name="manual_tool",
                arguments={"region": "华东", "limit": 10},
                success=True,
            )
        ],
        answer="查询成功，共返回 10 条。",
        answer_facts={"count": 10},
        execution_status="completed",
        duration_ms=50,
        token_usage=10,
    )


def build_trace_observation(success=True):
    return EvaluationObservation(
        intent="trace_intent" if success else "wrong_intent",
        tool_calls=[
            ObservedToolCall(
                tool_name="trace_tool",
                arguments={"city": "上海"},
                success=success,
            )
        ],
        answer=(
            "Trace 任务已经完成。"
            if success
            else "执行失败"
        ),
        rag_document_ids=["trace-doc-1"] if success else [],
        execution_status="completed" if success else "failed",
        duration_ms=80,
        token_usage=20,
    )


async def main():
    suffix = uuid.uuid4().hex[:10]
    trace_id = str(uuid.uuid4())
    agent_run_id = str(uuid.uuid4())
    dataset_id = None

    try:
        await create_trace_fixture(trace_id, agent_run_id)

        async with AsyncSessionLocal() as session:
            service = EvaluationService(session)
            dataset = await service.create_dataset(
                EvaluationDatasetCreate(
                    name=f"agent-eval-{suffix}",
                    version="1.0.0",
                    description="Agent Evaluation 集成测试数据集",
                    metadata={"owner": "test"},
                )
            )
            dataset_id = dataset.dataset_id
            assert dataset.metadata == {"owner": "test"}

            try:
                await service.create_dataset(EvaluationDatasetCreate(
                    name=f"agent-eval-{suffix}",
                    version="1.0.0",
                ))
            except ValueError as exc:
                assert "已存在" in str(exc)
            else:
                raise AssertionError("同名同版本数据集应被拒绝")

            manual_case = await service.create_case(
                dataset_id,
                EvaluationCaseCreate(
                    case_key="manual-case",
                    name="结构化观测用例",
                    user_input="查询华东数据",
                    expected_output=EvaluationExpectedOutput(
                        intent="manual_intent",
                        tools=[ExpectedToolCall(
                            tool_name="manual_tool",
                            arguments={"region": "华东"},
                        )],
                        answer_contains=["查询成功", "10 条"],
                        answer_facts={"count": 10},
                    ),
                    tags=["tool", "manual"],
                ),
            )
            trace_case = await service.create_case(
                dataset_id,
                EvaluationCaseCreate(
                    case_key="trace-case",
                    name="Trace 回放用例",
                    user_input="执行 Trace 评测",
                    expected_output=EvaluationExpectedOutput(
                        intent="trace_intent",
                        tools=[ExpectedToolCall(
                            tool_name="trace_tool",
                            arguments={"city": "上海"},
                        )],
                        answer_contains=["已经完成"],
                        relevant_rag_document_ids=["trace-doc-1"],
                    ),
                    tags=["trace", "rag"],
                ),
            )

            try:
                await service.create_case(
                    dataset_id,
                    EvaluationCaseCreate(
                        case_key="trace-case",
                        name="重复用例",
                        user_input="重复用例",
                        expected_output=EvaluationExpectedOutput(),
                    ),
                )
            except ValueError as exc:
                assert "已存在" in str(exc)
            else:
                raise AssertionError("重复 case_key 应被拒绝")

            complete_run = await service.create_run(
                EvaluationRunCreate(
                    dataset_id=dataset_id,
                    name="baseline-run",
                    model_name="run-model-a",
                    prompt_version="run-v1",
                    config={"temperature": 0},
                    cases=[
                        EvaluationRunCaseInput(
                            case_id=manual_case.case_id,
                            observation=build_manual_observation(),
                        ),
                        EvaluationRunCaseInput(
                            case_id=trace_case.case_id,
                            trace_id=trace_id,
                        ),
                    ],
                )
            )

            assert complete_run.status == "completed"
            assert complete_run.total_cases == 2
            assert complete_run.completed_cases == 2
            assert complete_run.passed_cases == 2
            assert complete_run.metrics["pass_rate"] == 1.0
            assert complete_run.metrics["task_completion_rate"] == 1.0
            assert complete_run.metrics["total_token_usage"] == 43
            assert complete_run.metrics["average_duration_ms"] == 86.5
            assert len(complete_run.results) == 2

            trace_result = next(
                item
                for item in complete_run.results
                if item.trace_id == trace_id
            )
            assert trace_result.actual_output.model_name == "trace-model"
            assert trace_result.actual_output.prompt_version == "trace-v1"
            assert trace_result.actual_output.token_usage == 33
            assert trace_result.actual_output.rag_document_ids == [
                "trace-doc-1"
            ]
            assert trace_result.actual_output.tool_calls[0].arguments == {
                "city": "上海"
            }
            assert trace_result.case_snapshot["dataset"]["version"] == "1.0.0"

            candidate_run = await service.create_run(
                EvaluationRunCreate(
                    dataset_id=dataset_id,
                    name="candidate-run",
                    model_name="run-model-b",
                    prompt_version="run-v2",
                    cases=[
                        EvaluationRunCaseInput(
                            case_id=manual_case.case_id,
                            observation=build_manual_observation(),
                        ),
                        EvaluationRunCaseInput(
                            case_id=trace_case.case_id,
                            observation=build_trace_observation(False),
                        ),
                    ],
                )
            )
            assert candidate_run.passed_cases == 1
            assert candidate_run.metrics["pass_rate"] == 0.5
            assert candidate_run.metrics["failure_reason_counts"]

            comparison = await service.compare_runs([
                complete_run.evaluation_run_id,
                candidate_run.evaluation_run_id,
            ])
            assert comparison.baseline_run_id == complete_run.evaluation_run_id
            assert comparison.runs[0].delta_from_baseline["pass_rate"] == 0
            assert comparison.runs[1].delta_from_baseline["pass_rate"] == -0.5

            assert len(await service.list_datasets()) >= 1
            assert len(await service.list_cases(dataset_id)) == 2
            assert len(await service.list_runs(dataset_id=dataset_id)) == 2

            try:
                await service.create_run(EvaluationRunCreate(
                    dataset_id=dataset_id,
                    name="incomplete-run",
                    cases=[EvaluationRunCaseInput(
                        case_id=manual_case.case_id,
                        observation=build_manual_observation(),
                    )],
                ))
            except ValueError as exc:
                assert "缺少用例" in str(exc)
            else:
                raise AssertionError("完整运行缺少用例时应被拒绝")

            try:
                await service.create_case(
                    dataset_id,
                    EvaluationCaseCreate(
                        case_key="late-case",
                        name="运行后新增用例",
                        user_input="不应被创建",
                        expected_output=EvaluationExpectedOutput(),
                    ),
                )
            except ValueError as exc:
                assert "新的数据集版本" in str(exc)
            else:
                raise AssertionError("已有运行的数据集不应允许新增用例")

            archived = await service.archive_dataset(dataset_id)
            assert archived.status == "archived"

            try:
                await service.create_case(
                    dataset_id,
                    EvaluationCaseCreate(
                        case_key="archived-case",
                        name="归档后新增用例",
                        user_input="不应被创建",
                        expected_output=EvaluationExpectedOutput(),
                    ),
                )
            except ValueError as exc:
                assert "已归档" in str(exc)
            else:
                raise AssertionError("归档数据集不应允许新增用例")

        assert any(
            getattr(route, "original_router", None) is evaluation_router
            for route in app.routes
        )
        route_paths = {route.path for route in evaluation_router.routes}
        assert "/evaluations/datasets" in route_paths
        assert "/evaluations/datasets/{dataset_id}/archive" in route_paths
        assert "/evaluations/runs/compare" in route_paths
        assert "/evaluations/runs/{run_id}" in route_paths

        print("[PASS] Agent Evaluation 平台集成测试通过")
    finally:
        await cleanup(dataset_id, trace_id)


if __name__ == "__main__":
    asyncio.run(main())
