"""可复现的 Agent Evaluation 指标计算。"""

import math
import re
import unicodedata

from collections import Counter
from dataclasses import dataclass
from typing import Any

from app.evaluation.schemas import (
    EvaluationExpectedOutput,
    EvaluationObservation,
)


@dataclass(frozen=True)
class CaseEvaluation:
    metrics: dict[str, float | int | None]
    score: float
    passed: bool
    failure_reasons: list[str]


class EvaluationMetricEngine:
    """只使用结构化标准进行确定性评分，不调用 LLM Judge。"""

    _COMPLETED_STATUSES = {"completed", "success", "succeeded"}

    @staticmethod
    def _normalize_text(value: str | None) -> str:
        normalized = unicodedata.normalize("NFKC", str(value or ""))
        return re.sub(r"\s+", " ", normalized).strip().casefold()

    @classmethod
    def _value_matches(cls, expected: Any, actual: Any) -> bool:
        """字典按期望子集匹配，其余结构严格匹配。"""

        if isinstance(expected, dict):
            if not isinstance(actual, dict):
                return False
            return all(
                key in actual
                and cls._value_matches(value, actual[key])
                for key, value in expected.items()
            )

        if isinstance(expected, list):
            if not isinstance(actual, list):
                return False
            if len(expected) != len(actual):
                return False
            return all(
                cls._value_matches(left, right)
                for left, right in zip(expected, actual)
            )

        if isinstance(expected, str) and isinstance(actual, str):
            return cls._normalize_text(expected) == cls._normalize_text(actual)

        return expected == actual

    @staticmethod
    def _safe_ratio(numerator: int, denominator: int) -> float | None:
        if denominator <= 0:
            return None
        return numerator / denominator

    @classmethod
    def _match_tool_calls(
        cls,
        expected: EvaluationExpectedOutput,
        actual: EvaluationObservation,
    ) -> list[int | None]:
        """返回每个期望工具对应的实际调用索引。"""

        if expected.tool_order_matters:
            matches = []

            for index, expected_call in enumerate(expected.tools):
                if (
                    index < len(actual.tool_calls)
                    and actual.tool_calls[index].tool_name
                    == expected_call.tool_name
                ):
                    matches.append(index)
                else:
                    matches.append(None)

            return matches

        unused = set(range(len(actual.tool_calls)))
        matches = []

        for expected_call in expected.tools:
            matched_index = next(
                (
                    index
                    for index in sorted(unused)
                    if actual.tool_calls[index].tool_name
                    == expected_call.tool_name
                ),
                None,
            )
            matches.append(matched_index)

            if matched_index is not None:
                unused.remove(matched_index)

        return matches

    @classmethod
    def _tool_metrics(
        cls,
        expected: EvaluationExpectedOutput,
        actual: EvaluationObservation,
    ) -> dict[str, float | None]:
        actual_success_rate = cls._safe_ratio(
            sum(call.success for call in actual.tool_calls),
            len(actual.tool_calls),
        )

        if not expected.tools:
            return {
                "tool_discovery_accuracy": None,
                "tool_discovery_precision": None,
                "tool_discovery_recall": None,
                "tool_argument_accuracy": None,
                "expected_tool_success_rate": None,
                "tool_call_success_rate": actual_success_rate,
                "multi_tool_execution_success": None,
            }

        expected_names = [item.tool_name for item in expected.tools]
        actual_names = [item.tool_name for item in actual.tool_calls]
        expected_counts = Counter(expected_names)
        actual_counts = Counter(actual_names)
        matched_count = sum(
            min(count, actual_counts[name])
            for name, count in expected_counts.items()
        )

        if expected.tool_order_matters:
            discovery_accuracy = float(actual_names == expected_names)
        else:
            discovery_accuracy = float(actual_counts == expected_counts)

        matches = cls._match_tool_calls(expected, actual)
        argument_matches = 0
        required_successes = 0
        required_success_total = 0

        for expected_call, actual_index in zip(expected.tools, matches):
            if actual_index is not None and cls._value_matches(
                expected_call.arguments,
                actual.tool_calls[actual_index].arguments,
            ):
                argument_matches += 1

            if expected_call.require_success:
                required_success_total += 1
                if (
                    actual_index is not None
                    and actual.tool_calls[actual_index].success
                ):
                    required_successes += 1

        expected_success_rate = (
            cls._safe_ratio(required_successes, required_success_total)
            if required_success_total
            else 1.0
        )
        multi_tool_success = (
            float(
                discovery_accuracy == 1.0
                and argument_matches == len(expected.tools)
                and expected_success_rate == 1.0
            )
            if len(expected.tools) > 1
            else None
        )

        return {
            "tool_discovery_accuracy": discovery_accuracy,
            "tool_discovery_precision": cls._safe_ratio(
                matched_count,
                len(actual_names),
            ),
            "tool_discovery_recall": cls._safe_ratio(
                matched_count,
                len(expected_names),
            ),
            "tool_argument_accuracy": argument_matches / len(expected.tools),
            "expected_tool_success_rate": expected_success_rate,
            "tool_call_success_rate": actual_success_rate,
            "multi_tool_execution_success": multi_tool_success,
        }

    @classmethod
    def _answer_accuracy(
        cls,
        expected: EvaluationExpectedOutput,
        actual: EvaluationObservation,
    ) -> float | None:
        checks = []
        normalized_answer = cls._normalize_text(actual.answer)

        if expected.answer_exact is not None:
            checks.append(
                normalized_answer
                == cls._normalize_text(expected.answer_exact)
            )

        checks.extend(
            cls._normalize_text(fragment) in normalized_answer
            for fragment in expected.answer_contains
        )
        checks.extend(
            key in actual.answer_facts
            and cls._value_matches(value, actual.answer_facts[key])
            for key, value in expected.answer_facts.items()
        )

        if not checks:
            return None

        return sum(checks) / len(checks)

    @staticmethod
    def _rag_metrics(
        expected: EvaluationExpectedOutput,
        actual: EvaluationObservation,
    ) -> dict[str, float | None]:
        relevant = set(expected.relevant_rag_document_ids)

        if not relevant:
            return {
                "rag_recall": None,
                "rag_mrr": None,
                "rag_ndcg": None,
            }

        ranked = actual.rag_document_ids
        recalled = len(relevant.intersection(ranked))
        recall = recalled / len(relevant)

        first_relevant_rank = next(
            (
                index
                for index, document_id in enumerate(ranked, start=1)
                if document_id in relevant
            ),
            None,
        )
        mrr = (
            1.0 / first_relevant_rank
            if first_relevant_rank is not None
            else 0.0
        )

        dcg = sum(
            1.0 / math.log2(index + 1)
            for index, document_id in enumerate(ranked, start=1)
            if document_id in relevant
        )
        ideal_hits = min(len(relevant), len(ranked))
        ideal_dcg = sum(
            1.0 / math.log2(index + 1)
            for index in range(1, ideal_hits + 1)
        )
        ndcg = dcg / ideal_dcg if ideal_dcg else 0.0

        return {
            "rag_recall": recall,
            "rag_mrr": mrr,
            "rag_ndcg": ndcg,
        }

    @classmethod
    def evaluate_case(
        cls,
        expected: EvaluationExpectedOutput,
        actual: EvaluationObservation,
        pass_threshold: float = 1.0,
    ) -> CaseEvaluation:
        intent_accuracy = (
            float(
                cls._normalize_text(expected.intent)
                == cls._normalize_text(actual.intent)
            )
            if expected.intent is not None
            else None
        )
        tool_metrics = cls._tool_metrics(expected, actual)
        final_answer_accuracy = cls._answer_accuracy(expected, actual)
        rag_metrics = cls._rag_metrics(expected, actual)
        execution_completed = float(
            cls._normalize_text(actual.execution_status)
            in cls._COMPLETED_STATUSES
        )

        required_metrics = [
            intent_accuracy,
            tool_metrics["tool_discovery_accuracy"],
            tool_metrics["tool_argument_accuracy"],
            tool_metrics["expected_tool_success_rate"],
            tool_metrics["multi_tool_execution_success"],
            final_answer_accuracy,
            rag_metrics["rag_recall"],
        ]
        configured_metrics = [
            value
            for value in required_metrics
            if value is not None
        ]
        completion_checks = list(configured_metrics)

        if expected.requires_completion:
            completion_checks.append(execution_completed)

        task_completion = float(
            all(value == 1.0 for value in completion_checks)
        )

        quality_components = [
            intent_accuracy,
            tool_metrics["tool_discovery_accuracy"],
            tool_metrics["tool_argument_accuracy"],
            tool_metrics["expected_tool_success_rate"],
            final_answer_accuracy,
            rag_metrics["rag_ndcg"],
        ]
        quality_components = [
            value
            for value in quality_components
            if value is not None
        ]
        score = (
            sum(quality_components) / len(quality_components)
            if quality_components
            else task_completion
        )

        metrics: dict[str, float | int | None] = {
            "intent_accuracy": intent_accuracy,
            **tool_metrics,
            "task_completion": task_completion,
            "final_answer_accuracy": final_answer_accuracy,
            **rag_metrics,
            "duration_ms": actual.duration_ms,
            "token_usage": actual.token_usage,
        }

        failure_reasons = list(actual.failure_reasons)
        failures = (
            ("execution_not_completed", execution_completed),
            ("intent_mismatch", intent_accuracy),
            (
                "tool_discovery_mismatch",
                tool_metrics["tool_discovery_accuracy"],
            ),
            (
                "tool_argument_mismatch",
                tool_metrics["tool_argument_accuracy"],
            ),
            (
                "tool_execution_failed",
                tool_metrics["expected_tool_success_rate"],
            ),
            ("answer_mismatch", final_answer_accuracy),
            ("rag_retrieval_miss", rag_metrics["rag_recall"]),
        )

        for reason, metric_value in failures:
            if (
                reason == "execution_not_completed"
                and not expected.requires_completion
            ):
                continue

            if metric_value is not None and metric_value < 1.0:
                failure_reasons.append(reason)

        failure_reasons = list(dict.fromkeys(failure_reasons))
        completion_gate = (
            execution_completed == 1.0
            if expected.requires_completion
            else True
        )
        passed = completion_gate and score >= pass_threshold

        return CaseEvaluation(
            metrics=metrics,
            score=max(0.0, min(float(score), 1.0)),
            passed=passed,
            failure_reasons=failure_reasons,
        )

    @staticmethod
    def _percentile(values: list[int], percentile: float) -> int | None:
        if not values:
            return None
        ordered = sorted(values)
        index = max(0, math.ceil(percentile * len(ordered)) - 1)
        return ordered[index]

    @classmethod
    def aggregate(
        cls,
        evaluations: list[tuple[CaseEvaluation, float]],
        observations: list[EvaluationObservation],
    ) -> dict[str, Any]:
        if len(evaluations) != len(observations):
            raise ValueError("评测结果与观测数量不一致")

        total_weight = sum(weight for _, weight in evaluations)
        passed_count = sum(item.passed for item, _ in evaluations)
        weighted_passes = sum(
            weight
            for item, weight in evaluations
            if item.passed
        )

        metric_names = (
            "intent_accuracy",
            "tool_discovery_accuracy",
            "tool_discovery_precision",
            "tool_discovery_recall",
            "tool_argument_accuracy",
            "expected_tool_success_rate",
            "tool_call_success_rate",
            "multi_tool_execution_success",
            "task_completion",
            "final_answer_accuracy",
            "rag_recall",
            "rag_mrr",
            "rag_ndcg",
        )
        aggregated: dict[str, Any] = {
            "case_count": len(evaluations),
            "passed_count": passed_count,
            "pass_rate": (
                passed_count / len(evaluations)
                if evaluations
                else 0.0
            ),
            "weighted_pass_rate": (
                weighted_passes / total_weight
                if total_weight
                else 0.0
            ),
        }

        for metric_name in metric_names:
            weighted_values = [
                (float(item.metrics[metric_name]), weight)
                for item, weight in evaluations
                if item.metrics.get(metric_name) is not None
            ]
            output_name = (
                "task_completion_rate"
                if metric_name == "task_completion"
                else metric_name
            )
            aggregated[output_name] = (
                sum(value * weight for value, weight in weighted_values)
                / sum(weight for _, weight in weighted_values)
                if weighted_values
                else None
            )

        durations = [
            item.duration_ms
            for item in observations
            if item.duration_ms is not None
        ]
        tokens = [
            item.token_usage
            for item in observations
            if item.token_usage is not None
        ]
        failure_counts = Counter(
            reason
            for item, _ in evaluations
            for reason in item.failure_reasons
        )

        aggregated.update({
            "average_duration_ms": (
                sum(durations) / len(durations)
                if durations
                else None
            ),
            "p50_duration_ms": cls._percentile(durations, 0.50),
            "p95_duration_ms": cls._percentile(durations, 0.95),
            "max_duration_ms": max(durations) if durations else None,
            "total_token_usage": sum(tokens) if tokens else None,
            "average_token_usage": (
                sum(tokens) / len(tokens)
                if tokens
                else None
            ),
            "failure_reason_counts": dict(sorted(failure_counts.items())),
            "models": sorted({
                item.model_name
                for item in observations
                if item.model_name
            }),
            "prompt_versions": sorted({
                item.prompt_version
                for item in observations
                if item.prompt_version
            }),
        })

        return aggregated
