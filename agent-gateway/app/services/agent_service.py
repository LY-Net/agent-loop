
import uuid
import time

from datetime import datetime, timezone

from sqlalchemy import update

from app.db.session import AsyncSessionLocal

from app.models.observability import (
    AgentTrace,
    AgentRun,
)

from app.schemas.agent import (
    AgentChatRequest,
    AgentChatResponse,
)

from app.intent.engine import intent_engine
from app.intent.schemas import IntentStatus

from app.planner.planner import execution_planner
from app.planner.validation import execution_plan_validator
from app.planner.schemas import (
    StepType,
    StepStatus,
    PlanStatus,
)

from app.executor.executor import ExecutionEngine
from app.executor.registry import ExecutorRegistry
from app.executor.llm_handler import llm_generation_handler
from app.executor.rag_handler import (
    RagRetrievalHandler,
    rag_retrieval_handler,
)

from app.observability.context import (
    set_execution_context,
    reset_execution_context,
)

from app.observability.recorder import (
    SpanRecorder,
    observe_span,
    record_event,
)

from app.repositories.agent_session_repository import (
    AgentSessionRepository,
)

from app.services.clarification_manager import (
    ClarificationManager,
)

from app.tools.dispatcher import ToolDispatcher
from app.tools.registry import ToolRegistry, tool_registry
from app.tools.catalog.runtime import create_tool_runtime
from app.rag.hybrid import RagHybridSearchService

from app.executor.tool_loop import ToolLoopHandler

def utc_now():
    return datetime.now(timezone.utc)


class AgentService:

    def __init__(self):
        self.clarification_manager = ClarificationManager()

    async def _save_clarification_state(
        self,
        *,
        session_id: str,
        user_id: str,
        original_message: str,
        intent_name: str | None,
        question: str,
        known_parameters: dict | None = None,
        required_capabilities: list | None = None,
        session_context: dict | None = None,
    ) -> dict:
        """统一保存 Intent 或 Tool Loop 产生的澄清状态。"""

        if session_context is None:
            session_context = (
                self.clarification_manager.build_initial_context(
                    original_message=original_message,
                    intent_name=intent_name,
                    known_parameters=known_parameters or {},
                    required_capabilities=(
                        required_capabilities or []
                    ),
                )
            )

        pending_data = (
            self.clarification_manager.build_pending_clarification(
                question=question,
                known_parameters=known_parameters or {},
            )
        )

        async with AsyncSessionLocal() as session:
            repository = AgentSessionRepository(session)

            existing = await repository.get_by_session_id(
                session_id=session_id,
                user_id=user_id,
            )

            if existing is None:
                await repository.create_session(
                    user_id=user_id,
                    session_id=session_id,
                    context_data=session_context,
                )

            saved = await repository.save_clarification(
                session_id=session_id,
                user_id=user_id,
                context_data=session_context,
                pending_clarification=pending_data,
            )

            if saved is None:
                raise RuntimeError("保存 Agent 澄清状态失败")

        return session_context

    # ========================================================
    # 1. 创建当前请求的执行引擎
    # ========================================================

    def _create_execution_engine(self) -> ExecutionEngine:
        """
        为当前 Agent 请求创建独立的 ExecutionEngine。

        不修改全局 executor_registry。

        原因：
        如果多个请求共用全局 Registry，并在请求过程中
        注册不同的 Handler，可能发生并发请求之间的覆盖。

        每个请求独立创建 ExecutorRegistry，
        但业务工具仍然使用全局 tool_registry。
        """

        handler_registry = ExecutorRegistry()

        # TOOL_CALL Handler。
        dispatcher = ToolDispatcher(
            registry=tool_registry,
        )

        # TOOL_CALL 使用通用 Agent Loop。
        # 第一次调用由 Planner 提供，后续调用由 Agent 自主决策。
        tool_loop_handler = ToolLoopHandler(
            dispatcher=dispatcher,
            max_tool_calls=5,
        )

        handler_registry.register(
            StepType.TOOL_CALL,
            tool_loop_handler.handle,
        )

        # LLM_GENERATION Handler。
        handler_registry.register(
            StepType.LLM_GENERATION,
            llm_generation_handler.handle,
        )

        # RAG_RETRIEVAL Handler。具体检索 Service 由请求上下文注入，
        # 避免跨请求共享数据库 Session。
        handler_registry.register(
            StepType.RAG_RETRIEVAL,
            rag_retrieval_handler.handle,
        )

        return ExecutionEngine(
            registry=handler_registry,
        )

    # ========================================================
    # 2. 提取执行结果
    # ========================================================

    @staticmethod
    def _build_execution_result(
        execution_plan,
        intent_data: dict,
    ) -> dict:
        """
        将 ExecutionPlan 转换为 Agent API 返回的数据。

        ExecutionEngine 负责更新 Plan 和 Step 状态。
        AgentService 负责组织最终响应。
        """

        plan_status = execution_plan.status

        if isinstance(plan_status, PlanStatus):
            plan_status_value = plan_status.value
        else:
            plan_status_value = str(plan_status)

        plan_data = execution_plan.model_dump(
            mode="json",
        )

        # 查找 LLM 最终回答。
        generation_step = next(
            (
                step
                for step in execution_plan.steps
                if step.step_type == StepType.LLM_GENERATION
                and step.status == StepStatus.SUCCESS
            ),
            None,
        )

        answer = None

        if generation_step is not None:
            answer = (
                generation_step.output_data.get("answer")
            )

        # 收集执行失败信息。
        failed_steps = [
            step
            for step in execution_plan.steps
            if step.status == StepStatus.FAILED
        ]

        skipped_steps = [
            step
            for step in execution_plan.steps
            if step.status == StepStatus.SKIPPED
        ]

        errors = []

        for step in failed_steps:
            errors.append({
                "step_id": str(step.step_id),
                "step_name": step.name,
                "step_type": step.step_type.value,
                "error": step.output_data.get(
                    "error",
                    "执行失败",
                ),
            })

        if plan_status_value == PlanStatus.NEED_CLARIFICATION.value:

            execution_status = "need_clarification"

        elif plan_status_value == PlanStatus.FAILED.value:

            execution_status = "failed"

        elif plan_status_value == PlanStatus.COMPLETED.value:

            execution_status = "completed"

        else:

            execution_status = "unknown"

        return {
            "status": (
                "success"
                if execution_status in (
                    "completed",
                    "need_clarification",
                )
                else "failed"
            ),
            "intent": intent_data,
            "execution_plan": plan_data,
            "execution_status": execution_status,
            "answer": answer,
            "errors": errors,
            "skipped_steps": [
                {
                    "step_id": str(step.step_id),
                    "step_name": step.name,
                    "reason": step.output_data.get(
                        "reason",
                        "前置依赖未完成",
                    ),
                }
                for step in skipped_steps
            ],
        }

    # ========================================================
    # 3. Agent Chat 主入口
    # ========================================================

    async def chat(
        self,
        request: AgentChatRequest,
        request_id: str,
        trace_id: str,
        embedding_space_service=None,
        embedding_space_registry=None,
    ) -> AgentChatResponse:

        session_id = request.session_id or str(uuid.uuid4())
        run_id = str(uuid.uuid4())

        start_clock = time.perf_counter()

        # 设置当前请求的 Trace / Run 上下文。
        tokens = set_execution_context(
            trace_id,
            run_id,
        )

        trace_status = "success"
        error_message = None
        result = {}
        records_created = False

        response_message = ""

        try:

            # --------------------------------------------------
            # 1. 创建 Trace 和 Run
            # --------------------------------------------------

            async with AsyncSessionLocal() as session:

                trace = AgentTrace(
                    trace_id=trace_id,
                    request_id=request_id,
                    user_id=request.user_id,
                    session_id=session_id,
                    status="running",
                    input_data={
                        "message": request.message,
                        "metadata": request.metadata,
                    },
                )

                run = AgentRun(
                    run_id=run_id,
                    trace_id=trace_id,
                    agent_name="default_agent",
                    status="running",
                    input_data={
                        "message": request.message,
                    },
                )

                session.add(trace)
                await session.flush()

                print(
                    "TRACE INSERTED:",
                    trace.trace_id,
                    flush=True,
                )

                session.add(run)
                await session.flush()

                print(
                    "RUN INSERTED:",
                    run.run_id,
                    flush=True,
                )

                await session.commit()

                records_created = True

                print(
                    "TRACE AND RUN COMMITTED",
                    flush=True,
                )

            # --------------------------------------------------
            # 2. 开始 Agent Loop
            # --------------------------------------------------

            async with SpanRecorder(
                "agent_loop",
                "agent",
                {
                    "message": request.message,
                },
            ) as root_span:

                # --------------------------------------------------
                # 2.1 恢复会话上下文
                # --------------------------------------------------

                current_input = request.message
                session_context = None
                pending_clarification = None
                is_clarification_reply = False

                if request.session_id:

                    async with AsyncSessionLocal() as session:

                        repository = AgentSessionRepository(session)

                        agent_session = (
                            await repository.get_by_session_id(
                                session_id=session_id,
                                user_id=request.user_id,
                            )
                        )

                        if agent_session is not None:

                            if agent_session.status == "waiting_clarification":

                                session_context = (
                                    agent_session.context_data
                                )

                                pending_clarification = (
                                    agent_session.pending_clarification
                                )

                                is_clarification_reply = True

                # --------------------------------------------------
                # 2.2 合并用户补充信息
                # --------------------------------------------------

                if is_clarification_reply:

                    clarification_result = (
                        self.clarification_manager.apply_user_response(
                            context_data=session_context,
                            pending_clarification=pending_clarification,
                            user_response=request.message,
                        )
                    )

                    session_context = (
                        clarification_result["context_data"]
                    )

                    current_input = (
                        clarification_result["combined_input"]
                    )

                # --------------------------------------------------
                # 3. 调用 Intent Engine
                # --------------------------------------------------

                intent_result = await intent_engine.recognize(
                    current_input,
                )

                intent_data = intent_result.model_dump(
                    mode="json",
                )

                if intent_result.status == IntentStatus.FAILED:

                    raise RuntimeError(
                        "Intent recognition failed: "
                        f"{intent_data}"
                    )

                fine = intent_result.fine

                need_clarification = (
                    intent_result.need_clarification
                    or (
                        fine is not None
                        and fine.need_clarification
                    )
                )

                # --------------------------------------------------
                # 4. 保存或更新 AgentSession
                # --------------------------------------------------

                if need_clarification:

                    response_message = (
                        intent_result.clarification_question
                        or (
                            fine.clarification_question
                            if fine is not None
                            else None
                        )
                        or "需要进一步确认您的需求。"
                    )

                    session_context = (
                        await self._save_clarification_state(
                            session_id=session_id,
                            user_id=request.user_id,
                            original_message=request.message,
                            intent_name=intent_result.final_intent,
                            question=response_message,
                            known_parameters=(
                                fine.parameters
                                if fine is not None
                                else {}
                            ),
                            required_capabilities=(
                                fine.required_capabilities
                                if fine is not None
                                else []
                            ),
                            session_context=session_context,
                        )
                    )

                elif is_clarification_reply:

                    async with AsyncSessionLocal() as session:

                        repository = AgentSessionRepository(session)

                        await repository.complete_session(
                            session_id=session_id,
                            user_id=request.user_id,
                            context_data=session_context,
                        )

                # --------------------------------------------------
                # 5. 根据 Intent Result 生成 Execution Plan
                # --------------------------------------------------

                async with observe_span(
                    "planner",
                    "planner",
                    {
                        "intent": intent_result.final_intent,
                        "intent_status": intent_result.status,
                        "user_input_length": len(current_input),
                    },
                ) as planner_span:
                    execution_plan = execution_planner.build_plan(
                        intent_result,
                        current_input,
                    )

                    execution_plan_validator.validate(
                        intent_result,
                        execution_plan,
                    )

                    planner_span.set_output({
                        "plan_id": str(execution_plan.plan_id),
                        "intent": execution_plan.intent_name,
                        "execution_mode": (
                            execution_plan.execution_mode
                        ),
                        "status": execution_plan.status,
                        "steps": [
                            {
                                "step_id": str(step.step_id),
                                "step_type": step.step_type,
                                "name": step.name,
                                "depends_on": [
                                    str(item)
                                    for item in step.depends_on or []
                                ],
                            }
                            for step in execution_plan.steps
                        ],
                    })

                # --------------------------------------------------
                # 6. 校验 Execution Plan
                # --------------------------------------------------

                print("\n========== PLAN CONTRACT DEBUG ==========")

                print("Intent status:", intent_result.status)
                print("Intent final:", intent_result.final_intent)
                print(
                    "Intent need_clarification:",
                    intent_result.need_clarification,
                )

                if fine is None:

                    print("Intent fine: None")

                else:

                    print(
                        "Fine primary_intent:",
                        fine.primary_intent,
                    )

                    print(
                        "Fine need_tool:",
                        fine.need_tool,
                    )

                    print(
                        "Fine need_rag:",
                        fine.need_rag,
                    )

                    print(
                        "Fine execution_mode:",
                        fine.execution_mode,
                    )

                print("\nExecution Plan:")
                print("Plan intent:", execution_plan.intent_name)
                print("Plan mode:", execution_plan.execution_mode)

                for index, step in enumerate(execution_plan.steps):

                    print(
                        f"Step {index + 1}:",
                        "type =", step.step_type,
                        "| name =", step.name,
                        "| depends_on =", step.depends_on,
                    )

                print("========================================\n")

                # --------------------------------------------------
                # 7. 记录计划生成事件
                # --------------------------------------------------

                await record_event(
                    "agent.plan.created",
                    {
                        "plan_id": str(execution_plan.plan_id),
                        "intent": intent_result.final_intent,
                        "execution_mode": execution_plan.execution_mode,
                        "step_count": len(execution_plan.steps),
                        "status": execution_plan.status.value,
                    },
                )

                # --------------------------------------------------
                # 8. 创建当前请求独立的执行引擎
                # --------------------------------------------------

                engine = self._create_execution_engine()

                # 判断计划中是否包含 TOOL_CALL。
                has_tool_call = any(
                    step.step_type == StepType.TOOL_CALL
                    for step in execution_plan.steps
                )

                has_rag_retrieval = any(
                    step.step_type == StepType.RAG_RETRIEVAL
                    for step in execution_plan.steps
                )

                # 判断计划中是否包含暂未接入 Handler 的步骤。
                unsupported_steps = [
                    step
                    for step in execution_plan.steps
                    if step.step_type not in (
                        StepType.TOOL_CALL,
                        StepType.RAG_RETRIEVAL,
                        StepType.LLM_GENERATION,
                        StepType.CLARIFY,
                    )
                ]

                if unsupported_steps and not need_clarification:

                    unsupported_types = [
                        step.step_type.value
                        for step in unsupported_steps
                    ]

                    raise NotImplementedError(
                        "当前 Agent 执行引擎尚未注册以下 Step Handler："
                        f"{unsupported_types}"
                    )

                # --------------------------------------------------
                # 9. 真正执行 ExecutionPlan
                # --------------------------------------------------

                if need_clarification:

                    # 需要澄清的计划不进入普通执行阶段。
                    execution_plan.status = (
                        PlanStatus.NEED_CLARIFICATION
                    )

                elif has_tool_call or has_rag_retrieval:

                    if embedding_space_service is None:

                        raise RuntimeError(
                            "当前请求没有注入 EmbeddingSpaceService，"
                            "无法创建 RAG/Tool Runtime"
                        )

                    if (
                        has_rag_retrieval
                        and embedding_space_registry is None
                    ):
                        raise RuntimeError(
                            "当前请求没有注入 EmbeddingSpaceRegistry，"
                            "无法创建 RAG Runtime"
                        )

                    # RAG 与 Tool Runtime 共享当前请求数据库 Session，
                    # 但各自仍使用独立的业务 Space 和 Service。
                    async with AsyncSessionLocal() as execution_session:
                        shared_data = {
                            "user_id": request.user_id,
                            "session_id": session_id,
                        }

                        if has_tool_call:
                            runtime_registry = ToolRegistry()
                            runtime = create_tool_runtime(
                                session=execution_session,
                                embedding_space_service=(
                                    embedding_space_service
                                ),
                                tool_registry=runtime_registry,
                            )
                            shared_data[
                                ToolDispatcher.RUNTIME_CONTEXT_KEY
                            ] = runtime

                        if has_rag_retrieval:
                            rag_search_service = RagHybridSearchService(
                                session=execution_session,
                                embedding_space_service=(
                                    embedding_space_service
                                ),
                                space_registry=embedding_space_registry,
                            )
                            shared_data[
                                RagRetrievalHandler.RUNTIME_CONTEXT_KEY
                            ] = rag_search_service

                        execution_plan = await engine.execute(
                            plan=execution_plan,
                            user_input=current_input,
                            run_id=run_id,
                            trace_id=trace_id,
                            shared_data=shared_data,
                        )

                else:

                    # DIRECT 模式不需要创建 MCP Runtime。
                    execution_plan = await engine.execute(
                        plan=execution_plan,
                        user_input=current_input,
                        run_id=run_id,
                        trace_id=trace_id,
                        shared_data={
                            "user_id": request.user_id,
                            "session_id": session_id,
                        },
                    )

                # Tool Loop 可能在真实工具结果之后才发现缺失信息。
                # 该状态必须与 Intent 阶段的澄清使用同一套 Session 机制。
                if (
                    execution_plan.status
                    == PlanStatus.NEED_CLARIFICATION
                    and not need_clarification
                ):
                    response_message = (
                        execution_plan.clarification_question
                        or "需要进一步确认您的需求。"
                    )

                    session_context = (
                        await self._save_clarification_state(
                            session_id=session_id,
                            user_id=request.user_id,
                            original_message=current_input,
                            intent_name=intent_result.final_intent,
                            question=response_message,
                            known_parameters=(
                                fine.parameters
                                if fine is not None
                                else {}
                            ),
                            required_capabilities=(
                                fine.required_capabilities
                                if fine is not None
                                else []
                            ),
                            session_context=session_context,
                        )
                    )

                # --------------------------------------------------
                # 10. 汇总执行结果
                # --------------------------------------------------

                result = self._build_execution_result(
                    execution_plan=execution_plan,
                    intent_data=intent_data,
                )

                execution_status = result["execution_status"]

                # --------------------------------------------------
                # 11. 组织 API 返回消息
                # --------------------------------------------------

                if execution_status == "completed":

                    response_message = (
                        result.get("answer")
                        or "Agent 任务执行完成。"
                    )

                elif execution_status == "need_clarification":

                    response_message = (
                        execution_plan.clarification_question
                        or response_message
                        or "需要进一步确认您的需求。"
                    )

                elif execution_status == "failed":

                    response_message = (
                        "Agent 执行失败，请检查执行结果和日志。"
                    )

                else:

                    response_message = (
                        "Agent 执行状态异常，请检查执行日志。"
                    )

                # 注意：set_output 是同步方法。
                root_span.set_output(result)

            # --------------------------------------------------
            # 12. 记录 Agent 执行完成事件
            # --------------------------------------------------

            need_rag = any(
                step.step_type == StepType.RAG_RETRIEVAL
                for step in execution_plan.steps
            )

            await record_event(
                "agent.run.completed",
                {
                    "status": result["execution_status"],
                    "intent": intent_result.final_intent,
                    "need_rag": need_rag,
                    "plan_id": str(execution_plan.plan_id),
                },
            )

            if result["execution_status"] == "failed":

                # ExecutionEngine 会把 Step 异常记录在 Plan 中。
                # 这里将失败状态同步到 AgentRun / AgentTrace。
                trace_status = "error"

                error_message = str(
                    result.get("errors") or "ExecutionPlan failed"
                )

        except Exception as exc:

            import traceback

            trace_status = "error"
            error_message = str(exc)

            print(
                "\n========== ORIGINAL AGENT ERROR =========="
            )

            traceback.print_exc()

            print(
                "==========================================\n"
            )

            raise

        finally:

            duration_ms = int(
                (time.perf_counter() - start_clock) * 1000
            )

            try:

                if records_created:

                    async with AsyncSessionLocal() as session:

                        await session.execute(
                            update(AgentRun)
                            .where(
                                AgentRun.run_id == run_id
                            )
                            .values(
                                status=trace_status,
                                output_data=(
                                    result
                                    if result
                                    else None
                                ),
                                error_message=error_message,
                                ended_at=utc_now(),
                                duration_ms=duration_ms,
                            )
                        )

                        await session.execute(
                            update(AgentTrace)
                            .where(
                                AgentTrace.trace_id == trace_id
                            )
                            .values(
                                status=trace_status,
                                output_data=(
                                    result
                                    if result
                                    else None
                                ),
                                error_message=error_message,
                                ended_at=utc_now(),
                                duration_ms=duration_ms,
                            )
                        )

                        await session.commit()

            finally:

                reset_execution_context(tokens)

        return AgentChatResponse(
            success=(trace_status == "success"),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            message=response_message,
            data=result,
            error=error_message,
        )


agent_service = AgentService()
