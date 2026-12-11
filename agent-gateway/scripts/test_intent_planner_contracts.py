"""
Intent Engine 与 Planner 契约回归测试。

覆盖：
1. execution_mode 与 need_rag / need_tool 自动归一。
2. 缺失必要参数和低置信度请求必须进入澄清。
3. 多意图、实体和参数完整传入 Plan metadata。
4. planning 模式只生成当前 ExecutionEngine 可执行的步骤。
5. Tool 能力、参数和不可执行步骤受到契约校验。

本测试不连接数据库，不调用真实 LLM 或外部工具。
"""

import asyncio

from app.intent.engine import IntentEngine
from app.intent.fine import FineIntentRecognizer
from app.intent.schemas import (
    CoarseIntentResult,
    ExecutionMode,
    IntentCategory,
    IntentCandidate,
    IntentEntity,
    IntentFineResult,
    IntentResult,
    IntentStatus,
    SecondaryIntent,
)
from app.llm.client import LLMResponse
from app.planner.contract_validator import IntentPlanContractError
from app.planner.planner import execution_planner
from app.planner.schemas import ExecutionStep, StepType
from app.planner.validation import execution_plan_validator


def build_coarse(confidence: float = 0.95) -> CoarseIntentResult:
    return CoarseIntentResult(
        category=IntentCategory.DATA_QUERY,
        confidence=confidence,
        need_fine=True,
        reason="需要进一步识别执行参数",
    )


def build_result(fine: IntentFineResult) -> IntentResult:
    return IntentResult(
        status=IntentStatus.SUCCESS,
        coarse=build_coarse(),
        fine=fine,
        final_intent=fine.primary_intent,
        total_confidence=min(0.95, fine.confidence),
        need_clarification=fine.need_clarification,
        clarification_question=fine.clarification_question,
    )


def test_fine_result_normalization():
    normalized = FineIntentRecognizer._normalize_raw_result({
        "primary_intent": "query_sales",
        "intent_description": "查询地区销售数据",
        "confidence": 0.9,
        "entities": [],
        "parameters": {},
        "missing_parameters": ["region", "region"],
        "secondary_intents": [],
        "required_capabilities": ["sales_query", "sales_query"],
        "execution_mode": "direct",
        "need_rag": False,
        "need_tool": True,
        "need_clarification": False,
        "clarification_question": None,
        "reason": "需要业务工具",
    })
    fine = IntentFineResult.model_validate(normalized)

    assert fine.execution_mode == ExecutionMode.TOOL
    assert fine.need_tool is True
    assert fine.need_clarification is True
    assert fine.missing_parameters == ["region"]
    assert fine.required_capabilities == ["sales_query"]
    assert fine.clarification_question == "请补充以下必要信息：region。"


async def test_fine_invalid_json_retries_once():
    valid_json = """{
        "primary_intent": "generate_annual_summary",
        "intent_description": "根据知识库生成年度总结",
        "confidence": 0.88,
        "entities": [],
        "parameters": {"year": 2026},
        "missing_parameters": [],
        "secondary_intents": [],
        "required_capabilities": ["knowledge_retrieval"],
        "execution_mode": "rag",
        "need_rag": true,
        "need_tool": false,
        "need_clarification": false,
        "clarification_question": null,
        "reason": "需要使用已保存的个人资料"
    }"""

    class RepairingLLM:
        def __init__(self):
            self.responses = ["这不是 JSON", valid_json]
            self.calls = []

        async def chat(self, messages, temperature=0.2, max_tokens=None):
            self.calls.append({
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            })
            return LLMResponse(content=self.responses.pop(0))

    llm = RepairingLLM()
    recognizer = FineIntentRecognizer(llm)
    result = await recognizer.recognize(
        "2026年我的总结",
        CoarseIntentResult(
            category=IntentCategory.CONTENT_CREATION,
            confidence=0.55,
            need_fine=True,
        ),
    )

    assert len(llm.calls) == 2
    assert llm.calls[1]["temperature"] == 0.0
    assert "上一条输出不是" in llm.calls[1]["messages"][-1]["content"]
    assert result.execution_mode == ExecutionMode.RAG
    assert result.need_rag is True
    final_result = IntentEngine._build_final_result(
        CoarseIntentResult(
            category=IntentCategory.CONTENT_CREATION,
            confidence=0.55,
            need_fine=True,
        ),
        result,
    )
    assert final_result.status == IntentStatus.SUCCESS
    assert final_result.need_clarification is False


def test_missing_parameters_force_clarification():
    fine = IntentFineResult(
        primary_intent="query_sales",
        intent_description="查询地区销售数据",
        confidence=0.92,
        parameters={"metric": "sales_amount"},
        missing_parameters=["region"],
        required_capabilities=["sales_query"],
        execution_mode=ExecutionMode.TOOL,
        need_tool=True,
        need_clarification=False,
    )
    final_result = IntentEngine._build_final_result(
        build_coarse(),
        fine,
    )

    assert final_result.status == IntentStatus.NEED_CLARIFICATION
    assert final_result.need_clarification is True
    assert final_result.clarification_question == (
        "请补充以下必要信息：region。"
    )

    plan = execution_planner.build_plan(
        final_result,
        "查询销售数据",
    )
    execution_plan_validator.validate(final_result, plan)

    assert plan.need_clarification is True
    assert len(plan.steps) == 1
    assert plan.steps[0].step_type == StepType.CLARIFY
    assert plan.metadata["missing_parameters"] == ["region"]


def test_uncertain_intent_requires_confirmation():
    fine = IntentFineResult(
        primary_intent="possible_sales_query",
        intent_description="可能需要查询销售数据",
        confidence=0.5,
        execution_mode=ExecutionMode.DIRECT,
    )
    result = IntentEngine._build_final_result(
        build_coarse(),
        fine,
    )

    assert result.status == IntentStatus.UNCERTAIN
    assert result.need_clarification is True
    assert result.clarification_question

    plan = execution_planner.build_plan(result, "帮我看看数据")
    execution_plan_validator.validate(result, plan)
    assert plan.need_clarification is True
    assert plan.steps[0].step_type == StepType.CLARIFY


def test_planning_uses_executable_steps_and_preserves_context():
    fine = IntentFineResult(
        primary_intent="compare_city_sales",
        intent_description="查询并比较两个城市的销售数据",
        confidence=0.94,
        entities=[
            IntentEntity(
                name="cities",
                value=["上海", "杭州"],
                entity_type="location",
            )
        ],
        parameters={"cities": ["上海", "杭州"]},
        secondary_intents=[
            SecondaryIntent(
                intent_name="summarize_sales_difference",
                description="总结城市销售差异",
                confidence=0.9,
                parameters={},
                required_capabilities=["data_analysis"],
            )
        ],
        required_capabilities=["sales_query"],
        execution_mode=ExecutionMode.PLANNING,
        need_tool=True,
    )
    result = build_result(fine)
    plan = execution_planner.build_plan(
        result,
        "查询上海和杭州销售数据并总结差异",
    )
    execution_plan_validator.validate(result, plan)

    step_types = {step.step_type for step in plan.steps}
    assert StepType.TASK_PLANNING not in step_types
    assert StepType.TOOL_CALL in step_types
    assert StepType.LLM_GENERATION in step_types
    assert plan.metadata["entities"][0]["entity_type"] == "location"
    assert (
        plan.metadata["secondary_intents"][0]["intent_name"]
        == "summarize_sales_difference"
    )


def test_contract_rejects_lost_tool_context_and_task_planning():
    fine = IntentFineResult(
        primary_intent="query_sales",
        intent_description="查询销售数据",
        confidence=0.95,
        parameters={"region": "上海"},
        required_capabilities=["sales_query"],
        execution_mode=ExecutionMode.TOOL,
        need_tool=True,
    )
    result = build_result(fine)
    plan = execution_planner.build_plan(result, "查询上海销售数据")
    invalid_tool_plan = plan.model_copy(deep=True)
    tool_step = next(
        step
        for step in invalid_tool_plan.steps
        if step.step_type == StepType.TOOL_CALL
    )
    tool_step.required_capabilities = []
    tool_step.input_data["required_capabilities"] = []
    tool_step.input_data["arguments"] = {}

    try:
        execution_plan_validator.validate(result, invalid_tool_plan)
        raise AssertionError("契约校验未拦截丢失的工具上下文")
    except IntentPlanContractError as exc:
        assert "能力" in str(exc)
        assert "参数" in str(exc)

    planning_fine = IntentFineResult(
        primary_intent="draft_plan",
        intent_description="制定方案",
        confidence=0.9,
        execution_mode=ExecutionMode.PLANNING,
    )
    planning_result = build_result(planning_fine)
    unsupported_plan = execution_planner.build_plan(
        planning_result,
        "制定一个方案",
    )
    unsupported_plan.steps.insert(0, ExecutionStep(
        step_type=StepType.TASK_PLANNING,
        name="unsupported_planning_step",
    ))

    try:
        execution_plan_validator.validate(
            planning_result,
            unsupported_plan,
        )
        raise AssertionError("契约校验未拦截 TASK_PLANNING")
    except IntentPlanContractError as exc:
        assert "TASK_PLANNING" in str(exc)


async def test_intent_engine_without_trace_context_and_failure_fallback():
    coarse = build_coarse()
    fine = IntentFineResult(
        primary_intent="query_sales",
        intent_description="查询销售数据",
        confidence=0.9,
        parameters={"region": "上海"},
        required_capabilities=["sales_query"],
        execution_mode=ExecutionMode.TOOL,
        need_tool=True,
    )

    class StaticCoarseRecognizer:
        async def recognize(self, user_input):
            return coarse

    class StaticFineRecognizer:
        async def recognize(self, user_input, coarse_result):
            return fine

    engine = IntentEngine(
        coarse_recognizer=StaticCoarseRecognizer(),
        fine_recognizer=StaticFineRecognizer(),
    )
    result = await engine.recognize("查询上海销售数据")

    assert result.status == IntentStatus.SUCCESS
    assert result.final_intent == "query_sales"

    class FailingCoarseRecognizer:
        async def recognize(self, user_input):
            raise RuntimeError("模拟粗粒度识别失败")

    failing_engine = IntentEngine(
        coarse_recognizer=FailingCoarseRecognizer(),
        fine_recognizer=StaticFineRecognizer(),
    )
    failed = await failing_engine.recognize("无法识别的请求")

    assert failed.status == IntentStatus.FAILED
    assert failed.coarse.category == IntentCategory.OTHER
    assert failed.coarse.confidence == 0


async def test_fine_failure_uses_safe_rag_or_clarification_fallback():
    class StaticCoarseRecognizer:
        def __init__(self, result):
            self.result = result

        async def recognize(self, user_input):
            return self.result

    class FailingFineRecognizer:
        async def recognize(self, user_input, coarse_result):
            raise RuntimeError("模拟精细意图 JSON 解析失败")

    summary_coarse = CoarseIntentResult(
        category=IntentCategory.CONTENT_CREATION,
        candidates=[IntentCandidate(
            intent_name="撰写年度个人总结",
            description="根据个人资料生成2026年度总结",
            confidence=0.55,
        )],
        confidence=0.55,
        need_fine=True,
    )
    summary_engine = IntentEngine(
        coarse_recognizer=StaticCoarseRecognizer(summary_coarse),
        fine_recognizer=FailingFineRecognizer(),
    )
    summary_result = await summary_engine.recognize(
        "2026年我的总结"
    )

    assert summary_result.status == IntentStatus.SUCCESS
    assert summary_result.need_clarification is False
    assert summary_result.fine is not None
    assert summary_result.fine.need_rag is True
    summary_plan = execution_planner.build_plan(
        summary_result,
        "2026年我的总结",
    )
    execution_plan_validator.validate(summary_result, summary_plan)
    assert [step.step_type for step in summary_plan.steps] == [
        StepType.RAG_RETRIEVAL,
        StepType.LLM_GENERATION,
    ]

    query_coarse = CoarseIntentResult(
        category=IntentCategory.DATA_QUERY,
        confidence=0.9,
        need_fine=True,
    )
    query_engine = IntentEngine(
        coarse_recognizer=StaticCoarseRecognizer(query_coarse),
        fine_recognizer=FailingFineRecognizer(),
    )
    query_result = await query_engine.recognize("查询销售额")
    assert query_result.status == IntentStatus.UNCERTAIN
    assert query_result.need_clarification is True
    query_plan = execution_planner.build_plan(
        query_result,
        "查询销售额",
    )
    assert query_plan.steps[0].step_type == StepType.CLARIFY


async def main():
    test_fine_result_normalization()
    print("[PASS] 精细意图模式与缺失参数归一")

    await test_fine_invalid_json_retries_once()
    print("[PASS] 精细意图非法 JSON 自动修复重试")

    test_missing_parameters_force_clarification()
    print("[PASS] 缺失必要参数强制进入澄清")

    test_uncertain_intent_requires_confirmation()
    print("[PASS] 低置信度意图执行前确认")

    test_planning_uses_executable_steps_and_preserves_context()
    print("[PASS] planning 生成可执行步骤并保留多意图上下文")

    test_contract_rejects_lost_tool_context_and_task_planning()
    print("[PASS] Planner 契约拦截上下文丢失和不可执行步骤")

    await test_intent_engine_without_trace_context_and_failure_fallback()
    print("[PASS] Intent Engine 无 Trace 运行与失败结果收敛")

    await test_fine_failure_uses_safe_rag_or_clarification_fallback()
    print("[PASS] 精细意图失败安全降级为 RAG 或澄清")

    print("\nINTENT / PLANNER CONTRACTS: ALL TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(main())
