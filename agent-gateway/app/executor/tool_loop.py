
"""
通用 Agent Tool Loop。

职责：
1. 执行 Planner 生成的第一个 TOOL_CALL。
2. 将工具结果交给 LLM，判断是否需要继续调用工具。
3. 后续工具仍然经过 ToolDispatcher 自动发现和执行。
4. 防止重复调用和无限循环。
5. 汇总所有工具结果，交给最终 LLM_GENERATION。
"""

import json
import logging
import re
from typing import Any

from app.llm.deepseek import deepseek_client
from app.planner.schemas import ExecutionStep, StepType


logger = logging.getLogger(__name__)


class ToolLoopHandler:

    def __init__(
        self,
        dispatcher,
        llm_client=None,
        max_tool_calls: int = 5,
    ):
        self.dispatcher = dispatcher
        self.llm_client = llm_client or deepseek_client
        self.max_tool_calls = max_tool_calls

    @staticmethod
    def _contains_out_of_scope(value: Any) -> bool:
        """
        检查工具结果中是否明确表示不在用户账户范围内。

        这是安全停止条件，不能交给 LLM 自行决定是否忽略。
        """
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "in_your_plan" and item is False:
                    return True

                if ToolLoopHandler._contains_out_of_scope(item):
                    return True

        elif isinstance(value, list):
            return any(
                ToolLoopHandler._contains_out_of_scope(item)
                for item in value
            )

        return False

    @staticmethod
    def _parse_json(content: str) -> dict:
        content = (content or "").strip()

        content = re.sub(
            r"^```(?:json)?\s*",
            "",
            content,
            flags=re.IGNORECASE,
        )
        content = re.sub(r"\s*```$", "", content)

        try:
            result = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError(
                "Agent Loop 决策失败：LLM 未返回合法 JSON"
            ) from exc

        if not isinstance(result, dict):
            raise ValueError("Agent Loop 决策必须是 JSON 对象")

        return result

    async def _decide_next_action(
        self,
        user_input: str,
        tool_history: list[dict],
    ) -> dict:
        """
        根据用户问题和已执行工具的结果决定下一步。

        不指定具体 MCP 工具名称。
        后续工具通过 query 和 capabilities 交给 Discovery。
        """

        system_prompt = """
你是一个 Agent 工具调度决策器。

根据用户问题、已执行工具及其真实返回结果，
决定 Agent 下一步应该做什么。

只能返回一个 JSON 对象，不要输出 Markdown。

允许的 action：

1. final
{
  "action": "final"
}

2. call_tool
{
  "action": "call_tool",
  "tool_query": "描述下一项需要执行的工具任务",
  "arguments": {},
  "required_capabilities": []
}

3. clarify
{
  "action": "clarify",
  "question": "需要向用户确认的问题"
}

决策规则：

- 工具返回结果不足以回答用户问题时，可以继续调用工具。
- 可以依据工具返回的 suggested next calls 判断后续任务。
- 必须利用上一步工具的真实结果构造下一步参数。
- 不得编造工具结果或用户未提供的必要参数。
- 如果用户的问题已经得到回答，选择 final。
- 如果缺少必要信息且无法从上下文推导，选择 clarify。
- 不要重复执行已经成功完成且参数相同的工具任务。
- 如果工具结果明确表示用户不在账户授权范围内，
  必须选择 final，不允许继续调用其他工具。
- 不要自行假设工具存在，下一步工具由系统 Discovery 查找。
"""

        user_prompt = json.dumps(
            {
                "user_input": user_input,
                "tool_history": tool_history,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )

        response = await self.llm_client.chat(
            messages=[
                {
                    "role": "system",
                    "content": system_prompt.strip(),
                },
                {
                    "role": "user",
                    "content": user_prompt,
                },
            ],
            temperature=0,
            max_tokens=1200,
        )

        decision = self._parse_json(response.content)

        action = decision.get("action")

        if action not in ("final", "call_tool", "clarify"):
            raise ValueError(
                f"Agent Loop 返回了不支持的 action：{action}"
            )

        return decision

    @staticmethod
    def _build_call_fingerprint(
        query: str,
        arguments: dict,
        capabilities: list,
    ) -> str:
        return json.dumps(
            {
                "query": query.strip().lower(),
                "arguments": arguments,
                "capabilities": sorted(capabilities),
            },
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )

    async def handle(self, step, context) -> dict:
        """
        ExecutionEngine 注册的 TOOL_CALL Handler。

        第一个工具调用使用 Planner 已生成的 Step。
        后续工具调用动态创建临时 Step，
        但统一经过原有 Dispatcher。
        """

        user_input = context.user_input or ""

        if not user_input:
            raise ValueError("Agent Loop 缺少用户原始问题")

        tool_history: list[dict] = []
        fingerprints: set[str] = set()

        # --------------------------------------------------
        # 1. 执行 Planner 生成的第一个工具
        # --------------------------------------------------

        first_result = await self.dispatcher.dispatch(
            step,
            context,
        )

        tool_history.append({
            "index": 1,
            "tool_name": first_result.get("tool_name"),
            "tool_id": first_result.get("tool_id"),
            "provider_type": first_result.get("provider_type"),
            "output": first_result,
        })

        fingerprints.add(
            self._build_call_fingerprint(
                str(step.input_data.get("query", user_input)),
                step.input_data.get("arguments", {}),
                step.input_data.get("required_capabilities", []),
            )
        )

        # --------------------------------------------------
        # 2. 工具结果明确不在账户范围内，立即停止
        # --------------------------------------------------

        if self._contains_out_of_scope(first_result):
            return {
                "success": True,
                "loop_status": "completed",
                "stop_reason": "out_of_scope",
                "tool_call_count": 1,
                "tool_calls": tool_history,
            }

        # --------------------------------------------------
        # 3. Agent 根据工具结果自主决定下一步
        # --------------------------------------------------

        while len(tool_history) < self.max_tool_calls:

            decision = await self._decide_next_action(
                user_input=user_input,
                tool_history=tool_history,
            )

            action = decision["action"]

            if action == "final":
                break

            if action == "clarify":
                return {
                    "success": True,
                    "loop_status": "need_clarification",
                    "clarification_question": (
                        decision.get("question")
                        or "需要进一步确认您的需求。"
                    ),
                    "tool_call_count": len(tool_history),
                    "tool_calls": tool_history,
                }

            # --------------------------------------------------
            # 4. 校验下一次工具调用参数
            # --------------------------------------------------

            query = str(
                decision.get("tool_query") or ""
            ).strip()

            arguments = decision.get("arguments") or {}
            capabilities = decision.get("required_capabilities") or []

            if not query:
                raise ValueError(
                    "Agent Loop 决策缺少 tool_query"
                )

            if not isinstance(arguments, dict):
                raise ValueError(
                    "Agent Loop arguments 必须是 JSON 对象"
                )

            if not isinstance(capabilities, list):
                raise ValueError(
                    "Agent Loop required_capabilities 必须是数组"
                )

            fingerprint = self._build_call_fingerprint(
                query,
                arguments,
                capabilities,
            )

            if fingerprint in fingerprints:
                logger.warning(
                    "Agent Loop 检测到重复工具调用，停止循环"
                )
                break

            fingerprints.add(fingerprint)

            # --------------------------------------------------
            # 5. 动态创建下一次 TOOL_CALL
            # --------------------------------------------------

            next_step = ExecutionStep(
                step_type=StepType.TOOL_CALL,
                name=f"agent_loop_tool_{len(tool_history) + 1}",
                description=query,
                input_data={
                    "query": query,
                    "arguments": arguments,
                    "required_capabilities": capabilities,
                },
                required_capabilities=capabilities,
            )

            # 仍然经过 Discovery / Adapter / Schema / Dispatcher。
            next_result = await self.dispatcher.dispatch(
                next_step,
                context,
            )

            tool_history.append({
                "index": len(tool_history) + 1,
                "tool_name": next_result.get("tool_name"),
                "tool_id": next_result.get("tool_id"),
                "provider_type": next_result.get("provider_type"),
                "output": next_result,
            })

            # 每次工具执行后检查授权范围。
            if self._contains_out_of_scope(next_result):
                return {
                    "success": True,
                    "loop_status": "completed",
                    "stop_reason": "out_of_scope",
                    "tool_call_count": len(tool_history),
                    "tool_calls": tool_history,
                }

        # --------------------------------------------------
        # 6. 汇总结果交给最终 LLM_GENERATION
        # --------------------------------------------------

        stop_reason = (
            "max_tool_calls"
            if len(tool_history) >= self.max_tool_calls
            else "completed"
        )

        return {
            "success": True,
            "loop_status": "completed",
            "stop_reason": stop_reason,
            "tool_call_count": len(tool_history),
            "tool_calls": tool_history,
        }
