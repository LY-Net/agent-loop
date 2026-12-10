"""将现有 Agent Trace 转换为统一评测观测。"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.evaluation.schemas import (
    EvaluationObservation,
    ObservedToolCall,
)
from app.models.observability import AgentSpan, AgentTrace


class TraceObservationAdapter:
    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _extract_intent(output: dict) -> str | None:
        intent = output.get("intent")

        if not isinstance(intent, dict):
            return None

        final_intent = intent.get("final_intent")

        if final_intent:
            return str(final_intent)

        fine = intent.get("fine")

        if isinstance(fine, dict) and fine.get("primary_intent"):
            return str(fine["primary_intent"])

        return None

    @staticmethod
    def _extract_plan_steps(output: dict) -> list[dict]:
        plan = output.get("execution_plan")

        if not isinstance(plan, dict):
            return []

        steps = plan.get("steps")
        return (
            [item for item in steps if isinstance(item, dict)]
            if isinstance(steps, list)
            else []
        )

    @classmethod
    def _extract_rag_document_ids(cls, output: dict) -> list[str]:
        document_ids = []

        for step in cls._extract_plan_steps(output):
            if step.get("step_type") != "rag_retrieval":
                continue

            step_output = step.get("output_data")

            if not isinstance(step_output, dict):
                continue

            results = step_output.get("results")

            if not isinstance(results, list):
                continue

            for result in results:
                if isinstance(result, dict) and result.get("document_id"):
                    document_ids.append(str(result["document_id"]))

        return list(dict.fromkeys(document_ids))

    @classmethod
    def _extract_generation_metadata(
        cls,
        output: dict,
    ) -> tuple[str | None, int | None]:
        for step in cls._extract_plan_steps(output):
            if step.get("step_type") != "llm_generation":
                continue

            step_output = step.get("output_data")

            if not isinstance(step_output, dict):
                continue

            model = step_output.get("model")
            usage = step_output.get("usage")
            token_usage = (
                usage.get("total_tokens")
                if isinstance(usage, dict)
                else None
            )

            return (
                str(model) if model else None,
                int(token_usage) if isinstance(token_usage, int) else None,
            )

        return None, None

    @classmethod
    def _extract_failure_reasons(cls, trace: AgentTrace) -> list[str]:
        reasons = []
        output = trace.output_data or {}

        if trace.status != "success":
            reasons.append("agent_trace_failed")

        errors = output.get("errors")

        if isinstance(errors, list):
            for error in errors:
                if not isinstance(error, dict):
                    continue

                step_type = str(error.get("step_type") or "unknown")
                reasons.append(f"step_failed:{step_type}"[:512])

        return list(dict.fromkeys(reasons))

    @staticmethod
    def _extract_tool_calls(spans: list[AgentSpan]) -> list[ObservedToolCall]:
        tool_calls = []

        for span in spans:
            input_data = span.input_data or {}
            output_data = span.output_data or {}
            tool_name = (
                output_data.get("tool_name")
                or input_data.get("tool_name")
                or "unknown_tool"
            )
            arguments = input_data.get("arguments")

            tool_calls.append(ObservedToolCall(
                tool_name=str(tool_name),
                arguments=(
                    arguments
                    if isinstance(arguments, dict)
                    else {}
                ),
                success=(
                    span.status == "success"
                    and output_data.get("success") is True
                ),
            ))

        return tool_calls

    async def build(self, trace_id: str) -> EvaluationObservation:
        trace = await self.session.get(AgentTrace, trace_id)

        if trace is None:
            raise ValueError(f"Agent Trace 不存在: {trace_id}")

        spans_result = await self.session.scalars(
            select(AgentSpan)
            .where(
                AgentSpan.trace_id == trace_id,
                AgentSpan.span_type == "tool_execution",
            )
            .order_by(AgentSpan.started_at, AgentSpan.span_id)
        )
        spans = list(spans_result.all())
        output = trace.output_data or {}
        model_name, token_usage = self._extract_generation_metadata(output)
        trace_metadata = trace.input_data.get("metadata")
        prompt_version = (
            trace_metadata.get("prompt_version")
            if isinstance(trace_metadata, dict)
            else None
        )

        return EvaluationObservation(
            intent=self._extract_intent(output),
            tool_calls=self._extract_tool_calls(spans),
            answer=output.get("answer"),
            rag_document_ids=self._extract_rag_document_ids(output),
            execution_status=(
                output.get("execution_status")
                or trace.status
            ),
            duration_ms=trace.duration_ms,
            token_usage=token_usage,
            failure_reasons=self._extract_failure_reasons(trace),
            model_name=model_name,
            prompt_version=(
                str(prompt_version)
                if prompt_version
                else None
            ),
        )
