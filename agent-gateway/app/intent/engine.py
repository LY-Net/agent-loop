
import logging
from app.observability.recorder import (
    observe_span,
    record_event,
)
from app.observability.context import trace_id_var, run_id_var
from app.intent.schemas import (
    CoarseIntentResult,
    ExecutionMode,
    IntentCategory,
    IntentFineResult,
    IntentStatus,
    IntentResult,
)
from app.intent.coarse import (
    CoarseIntentRecognizer,
    coarse_intent_recognizer,
)
from app.intent.fine import (
    FineIntentRecognizer,
    fine_intent_recognizer,
)


logger = logging.getLogger(__name__)


class IntentEngine:
    """统一意图识别引擎。"""

    # 低于该阈值时，即使模型建议跳过精细识别，也继续分析
    COARSE_CONFIDENCE_THRESHOLD = 0.75

    # 低于该阈值时，最终结果标记为 UNCERTAIN
    FINAL_CONFIDENCE_THRESHOLD = 0.60

    # 这些类别在满足条件时允许跳过精细识别
    SIMPLE_CATEGORIES = {
        IntentCategory.GENERAL,
        IntentCategory.KNOWLEDGE_QA,
    }

    RAG_FALLBACK_HINTS = (
        "知识库",
        "文档",
        "资料",
        "记录",
        "内部",
        "我的",
        "我们",
        "年度",
        "年终",
        "总结",
        "历史",
    )

    def __init__(
        self,
        coarse_recognizer: CoarseIntentRecognizer,
        fine_recognizer: FineIntentRecognizer,
    ):
        self.coarse_recognizer = coarse_recognizer
        self.fine_recognizer = fine_recognizer

    def _should_run_fine(self, coarse_result) -> bool:
        """通过代码规则判断是否需要精细识别。"""

        # 模型明确要求进一步识别
        if coarse_result.need_fine:
            return True

        # 置信度过低，不能直接采用粗粒度结果
        if (
            coarse_result.confidence
            < self.COARSE_CONFIDENCE_THRESHOLD
        ):
            return True

        # 复杂业务类别不允许直接跳过精细识别
        if coarse_result.category not in self.SIMPLE_CATEGORIES:
            return True

        return False

    async def _safe_record_event(
            self,
            event_type: str,
            event_data: dict,
    ) -> None:
        """
        安全记录事件。

        事件记录失败不能覆盖原始业务异常。
        """
        if not trace_id_var.get() or not run_id_var.get():
            return

        try:
            await record_event(
                event_type=event_type,
                event_data=event_data,
            )
        except Exception as exc:
            logger.warning(
                "Intent Engine 事件记录失败: %s, error_type=%s",
                event_type,
                type(exc).__name__,
            )

    @staticmethod
    def _build_simple_result(coarse_result) -> IntentResult:
        """为简单请求构建无需精细识别的结果。"""

        final_intent = coarse_result.category.value

        if coarse_result.candidates:
            final_intent = coarse_result.candidates[0].intent_name

        status = IntentStatus.SUCCESS

        if (
            coarse_result.confidence
            < IntentEngine.FINAL_CONFIDENCE_THRESHOLD
        ):
            status = IntentStatus.UNCERTAIN

        need_clarification = status == IntentStatus.UNCERTAIN

        return IntentResult(
            status=status,
            coarse=coarse_result,
            fine=None,
            final_intent=final_intent,
            total_confidence=coarse_result.confidence,
            need_clarification=need_clarification,
            clarification_question=(
                "请再具体说明您希望完成的任务。"
                if need_clarification
                else None
            ),
        )

    @staticmethod
    def _build_final_result(
        coarse_result,
        fine_result,
    ) -> IntentResult:
        """整合粗粒度与精细识别结果。"""

        # 两阶段结果都参与最终置信度评估。
        # 采用较低值，避免其中一个阶段过度自信。
        total_confidence = min(
            coarse_result.confidence,
            fine_result.confidence,
        )

        missing_parameters = list(
            fine_result.missing_parameters or []
        )
        need_clarification = (
            fine_result.need_clarification
            or bool(missing_parameters)
        )
        safe_rag_resolution = (
            fine_result.need_rag
            and not fine_result.need_tool
            and fine_result.confidence
            >= IntentEngine.FINAL_CONFIDENCE_THRESHOLD
        )

        if need_clarification:
            status = IntentStatus.NEED_CLARIFICATION

        elif (
            total_confidence
            < IntentEngine.FINAL_CONFIDENCE_THRESHOLD
            and not safe_rag_resolution
        ):
            status = IntentStatus.UNCERTAIN

        else:
            status = IntentStatus.SUCCESS

        clarification_question = fine_result.clarification_question

        if need_clarification and not clarification_question:
            clarification_question = (
                "请补充以下必要信息："
                + "、".join(missing_parameters)
                + "。"
                if missing_parameters
                else "请补充完成该任务所需的必要信息。"
            )

        if status == IntentStatus.UNCERTAIN:
            need_clarification = True
            clarification_question = (
                clarification_question
                or "请确认您的任务目标是否为："
                f"{fine_result.intent_description or fine_result.primary_intent}。"
            )

        return IntentResult(
            status=status,
            coarse=coarse_result,
            fine=fine_result,
            final_intent=fine_result.primary_intent,
            total_confidence=total_confidence,
            need_clarification=need_clarification,
            clarification_question=clarification_question,
        )

    @classmethod
    def _build_fine_failure_fallback(
        cls,
        user_input: str,
        coarse_result: CoarseIntentResult,
        error: Exception,
    ) -> IntentResult:
        """精识别不可用时只执行安全的 RAG 降级，否则请求澄清。"""

        candidate = (
            coarse_result.candidates[0]
            if coarse_result.candidates
            else None
        )
        final_intent = (
            candidate.intent_name
            if candidate is not None
            else coarse_result.category.value
        )
        should_use_rag = (
            coarse_result.category == IntentCategory.KNOWLEDGE_QA
            or (
                coarse_result.category in {
                    IntentCategory.CONTENT_CREATION,
                    IntentCategory.DATA_ANALYSIS,
                    IntentCategory.GENERAL,
                }
                and any(
                    hint in user_input
                    for hint in cls.RAG_FALLBACK_HINTS
                )
            )
        )

        if should_use_rag:
            fine = IntentFineResult(
                primary_intent=(
                    f"{coarse_result.category.value}_rag_fallback"
                ),
                intent_description=(
                    candidate.description
                    if candidate is not None
                    else "检索知识库并回答用户问题"
                ),
                confidence=coarse_result.confidence,
                required_capabilities=["knowledge_retrieval"],
                execution_mode=ExecutionMode.RAG,
                need_rag=True,
                reason=(
                    "精细意图识别不可用，基于粗粒度分类和知识型关键词"
                    f"安全降级为 RAG；error_type={type(error).__name__}"
                ),
            )
            return IntentResult(
                status=IntentStatus.SUCCESS,
                coarse=coarse_result,
                fine=fine,
                final_intent=fine.primary_intent,
                total_confidence=coarse_result.confidence,
                need_clarification=False,
            )

        return IntentResult(
            status=IntentStatus.UNCERTAIN,
            coarse=coarse_result,
            fine=None,
            final_intent=final_intent,
            total_confidence=coarse_result.confidence,
            need_clarification=True,
            clarification_question=(
                "我暂时无法确定该请求需要使用的数据或执行方式。"
                "请补充数据来源、期望结果或需要调用的能力。"
            ),
        )


    @staticmethod
    def _coarse_output(coarse_result) -> dict:
        """整理粗粒度识别结果，供 Span 保存。"""

        return {
            "category": coarse_result.category.value,
            "confidence": coarse_result.confidence,
            "need_fine": coarse_result.need_fine,
            "candidates": [
                candidate.model_dump(mode="json")
                for candidate in coarse_result.candidates
            ],
            "reason": coarse_result.reason,
        }

    @staticmethod
    def _fine_output(fine_result) -> dict:
        """整理精细识别结果，供 Span 保存。"""

        return fine_result.model_dump(mode="json")

    @staticmethod
    def _final_output(result) -> dict:
        """整理最终意图结果。"""

        return {
            "status": result.status.value,
            "final_intent": result.final_intent,
            "total_confidence": result.total_confidence,
            "need_clarification": result.need_clarification,
            "clarification_question": result.clarification_question,
        }



    async def recognize(self, user_input: str) -> IntentResult:
        """
        意图识别统一入口，并记录完整 Span / Event。

        执行链：
        intent_recognition
            ├── intent_coarse
            └── intent_fine（按需执行）
        """

        user_input = user_input.strip()

        if not user_input:
            raise ValueError("用户输入不能为空")

        coarse_result = None
        fine_result = None

        logger.info(
            "开始意图识别，input_length=%s",
            len(user_input),
        )

        try:
            async with observe_span(
                span_name="intent_recognition",
                span_type="intent",
                input_data={
                    "input_length": len(user_input),
                },
            ) as intent_span:

                # 第一阶段：粗粒度识别
                async with observe_span(
                    span_name="intent_coarse",
                    span_type="llm",
                    input_data={
                        "input_length": len(user_input),
                    },
                ) as coarse_span:

                    coarse_result = (
                        await self.coarse_recognizer.recognize(
                            user_input
                        )
                    )

                    coarse_output = self._coarse_output(
                        coarse_result
                    )

                    coarse_span.set_output(
                        coarse_output
                    )

                await self._safe_record_event(
                    event_type="intent.coarse.completed",
                    event_data=coarse_output,
                )

                logger.info(
                    "粗粒度识别完成: category=%s, confidence=%.2f",
                    coarse_result.category.value,
                    coarse_result.confidence,
                )

                # 第二阶段：判断是否需要精细识别
                if self._should_run_fine(coarse_result):
                    try:
                        async with observe_span(
                            span_name="intent_fine",
                            span_type="llm",
                            input_data={
                                "category": coarse_result.category.value,
                                "input_length": len(user_input),
                            },
                        ) as fine_span:

                            fine_result = (
                                await self.fine_recognizer.recognize(
                                    user_input=user_input,
                                    coarse_result=coarse_result,
                                )
                            )

                            fine_output = self._fine_output(
                                fine_result
                            )

                            fine_span.set_output(
                                fine_output
                            )

                    except Exception as exc:
                        logger.warning(
                            "精细意图识别失败，进入安全降级: error_type=%s",
                            type(exc).__name__,
                        )
                        final_result = self._build_fine_failure_fallback(
                            user_input,
                            coarse_result,
                            exc,
                        )
                        fallback_output = self._final_output(
                            final_result
                        )
                        intent_span.set_output(fallback_output)
                        await self._safe_record_event(
                            event_type="intent.fine.fallback",
                            event_data={
                                **fallback_output,
                                "error_type": type(exc).__name__,
                                "execution_mode": (
                                    final_result.fine.execution_mode.value
                                    if final_result.fine is not None
                                    else "clarification"
                                ),
                            },
                        )
                        return final_result

                    await self._safe_record_event(
                        event_type="intent.fine.completed",
                        event_data=fine_output,
                    )

                    final_result = self._build_final_result(
                        coarse_result,
                        fine_result,
                    )

                else:
                    logger.info(
                        "当前请求跳过精细意图识别"
                    )

                    final_result = self._build_simple_result(
                        coarse_result
                    )

                # 记录最终结果
                final_output = self._final_output(
                    final_result
                )

                intent_span.set_output(
                    final_output
                )

                await self._safe_record_event(
                    event_type="intent.recognition.completed",
                    event_data=final_output,
                )

                return final_result



        except Exception as exc:
            logger.warning(
                "Intent Engine 执行失败: error_type=%s",
                type(exc).__name__,
            )
            await self._safe_record_event(
                event_type="intent.recognition.failed",
                event_data={
                    "error_type": type(exc).__name__,
                    "error_message": str(exc)[:500],
                },
            )

            if coarse_result is None:
                coarse_result = CoarseIntentResult(
                    category=IntentCategory.OTHER,
                    confidence=0.0,
                    need_fine=True,
                    reason=(
                        "意图识别执行失败: "
                        f"{type(exc).__name__}"
                    ),
                )

            return IntentResult(
                status=IntentStatus.FAILED,
                coarse=coarse_result,
                fine=None,
                final_intent=None,
                total_confidence=0.0,
                need_clarification=False,
                clarification_question=None,
            )


# 全局引擎实例
intent_engine = IntentEngine(
    coarse_recognizer=coarse_intent_recognizer,
    fine_recognizer=fine_intent_recognizer,
)
