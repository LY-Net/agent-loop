"""Agent Evaluation 确定性指标单元测试。"""

import math

from app.evaluation.metrics import EvaluationMetricEngine
from app.evaluation.schemas import (
    EvaluationExpectedOutput,
    EvaluationObservation,
    ExpectedToolCall,
    ObservedToolCall,
)


def build_expected():
    return EvaluationExpectedOutput(
        intent="release_status_query",
        tools=[
            ExpectedToolCall(
                tool_name="find_city",
                arguments={"name": "上海"},
            ),
            ExpectedToolCall(
                tool_name="query_release_status",
                arguments={"city_slug": "shanghai"},
            ),
        ],
        answer_contains=["ready", "允许发布"],
        answer_facts={
            "status": "ready",
            "checks": {"read_only": True},
        },
        relevant_rag_document_ids=["release-policy", "safety-policy"],
    )


def build_perfect_observation():
    return EvaluationObservation(
        intent="release_status_query",
        tool_calls=[
            ObservedToolCall(
                tool_name="find_city",
                arguments={"name": "上海", "country": "CN"},
                success=True,
            ),
            ObservedToolCall(
                tool_name="query_release_status",
                arguments={"city_slug": "shanghai"},
                success=True,
            ),
        ],
        answer="状态为 READY，当前允许发布。",
        answer_facts={
            "status": "READY",
            "checks": {"read_only": True, "approved": True},
        },
        rag_document_ids=["release-policy", "safety-policy"],
        execution_status="completed",
        duration_ms=100,
        token_usage=50,
        model_name="model-a",
        prompt_version="v1",
    )


def test_perfect_case():
    result = EvaluationMetricEngine.evaluate_case(
        build_expected(),
        build_perfect_observation(),
    )

    assert result.passed is True
    assert result.score == 1.0
    assert result.failure_reasons == []

    for name in (
        "intent_accuracy",
        "tool_discovery_accuracy",
        "tool_argument_accuracy",
        "expected_tool_success_rate",
        "tool_call_success_rate",
        "multi_tool_execution_success",
        "task_completion",
        "final_answer_accuracy",
        "rag_recall",
        "rag_mrr",
        "rag_ndcg",
    ):
        assert result.metrics[name] == 1.0, name


def test_partial_case_and_ranking_metrics():
    actual = EvaluationObservation(
        intent="wrong_intent",
        tool_calls=[
            ObservedToolCall(
                tool_name="find_city",
                arguments={"name": "上海"},
                success=False,
            )
        ],
        answer="当前状态为 ready。",
        answer_facts={"status": "ready"},
        rag_document_ids=["irrelevant", "release-policy"],
        execution_status="failed",
        duration_ms=300,
        token_usage=100,
        failure_reasons=["provider_error"],
        model_name="model-b",
        prompt_version="v2",
    )
    result = EvaluationMetricEngine.evaluate_case(
        build_expected(),
        actual,
    )

    assert result.passed is False
    assert result.metrics["intent_accuracy"] == 0.0
    assert result.metrics["tool_discovery_accuracy"] == 0.0
    assert result.metrics["tool_discovery_precision"] == 1.0
    assert result.metrics["tool_discovery_recall"] == 0.5
    assert result.metrics["tool_argument_accuracy"] == 0.5
    assert result.metrics["expected_tool_success_rate"] == 0.0
    assert result.metrics["tool_call_success_rate"] == 0.0
    assert result.metrics["multi_tool_execution_success"] == 0.0
    assert result.metrics["final_answer_accuracy"] == 0.5
    assert result.metrics["rag_recall"] == 0.5
    assert result.metrics["rag_mrr"] == 0.5

    expected_ndcg = (
        (1 / math.log2(3))
        / (1 + 1 / math.log2(3))
    )
    assert math.isclose(
        result.metrics["rag_ndcg"],
        expected_ndcg,
        rel_tol=1e-9,
    )
    assert result.metrics["task_completion"] == 0.0
    assert "provider_error" in result.failure_reasons
    assert "intent_mismatch" in result.failure_reasons
    assert "rag_retrieval_miss" in result.failure_reasons
    return result, actual


def test_aggregate_metrics():
    perfect_observation = build_perfect_observation()
    perfect = EvaluationMetricEngine.evaluate_case(
        build_expected(),
        perfect_observation,
    )
    partial, partial_observation = test_partial_case_and_ranking_metrics()
    aggregate = EvaluationMetricEngine.aggregate(
        [(perfect, 2.0), (partial, 1.0)],
        [perfect_observation, partial_observation],
    )

    assert aggregate["case_count"] == 2
    assert aggregate["passed_count"] == 1
    assert aggregate["pass_rate"] == 0.5
    assert math.isclose(aggregate["weighted_pass_rate"], 2 / 3)
    assert math.isclose(aggregate["intent_accuracy"], 2 / 3)
    assert math.isclose(aggregate["task_completion_rate"], 2 / 3)
    assert aggregate["average_duration_ms"] == 200
    assert aggregate["p50_duration_ms"] == 100
    assert aggregate["p95_duration_ms"] == 300
    assert aggregate["max_duration_ms"] == 300
    assert aggregate["total_token_usage"] == 150
    assert aggregate["average_token_usage"] == 75
    assert aggregate["models"] == ["model-a", "model-b"]
    assert aggregate["prompt_versions"] == ["v1", "v2"]
    assert aggregate["failure_reason_counts"]["provider_error"] == 1


def test_optional_completion_contract():
    result = EvaluationMetricEngine.evaluate_case(
        EvaluationExpectedOutput(requires_completion=False),
        EvaluationObservation(),
    )
    assert result.passed is True
    assert result.metrics["task_completion"] == 1.0
    assert "execution_not_completed" not in result.failure_reasons


def test_explicit_pass_threshold():
    result = EvaluationMetricEngine.evaluate_case(
        EvaluationExpectedOutput(
            intent="query",
            answer_contains=["结果", "来源"],
        ),
        EvaluationObservation(
            intent="query",
            answer="查询结果已返回。",
            execution_status="completed",
        ),
        pass_threshold=0.7,
    )
    assert result.metrics["task_completion"] == 0.0
    assert result.score == 0.75
    assert result.passed is True


def main():
    test_perfect_case()
    test_partial_case_and_ranking_metrics()
    test_aggregate_metrics()
    test_optional_completion_contract()
    test_explicit_pass_threshold()
    print("[PASS] Agent Evaluation 确定性指标测试通过")


if __name__ == "__main__":
    main()
