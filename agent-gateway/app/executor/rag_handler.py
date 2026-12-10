"""ExecutionEngine 的通用 RAG_RETRIEVAL 适配器。"""

import asyncio
from typing import Any

from app.core.config import settings
from app.observability.recorder import observe_span
from app.rag.schemas import RagSearchRequest


class RagRetrievalTimeoutError(TimeoutError):
    """Agent RAG 检索超过允许时限。"""


class RagRetrievalHandler:
    """调用请求上下文中的 RagHybridSearchService 并限制下游上下文。"""

    RUNTIME_CONTEXT_KEY = "_rag_search_service"

    @staticmethod
    def _get_query(step: Any, context: Any) -> str:
        input_data = step.input_data or {}
        query = str(
            input_data.get("query")
            or getattr(context, "user_input", "")
            or ""
        ).strip()

        if not query:
            raise ValueError("RAG_RETRIEVAL 缺少检索问题")

        return query

    @staticmethod
    def _get_top_k(step: Any) -> int:
        input_data = step.input_data or {}
        raw_top_k = input_data.get("top_k", settings.AGENT_RAG_TOP_K)

        if isinstance(raw_top_k, bool):
            return settings.AGENT_RAG_TOP_K

        try:
            top_k = int(raw_top_k)
        except (TypeError, ValueError):
            return settings.AGENT_RAG_TOP_K

        return max(1, min(top_k, settings.AGENT_RAG_TOP_K))

    @staticmethod
    def _get_service(context: Any) -> Any:
        shared_data = getattr(context, "shared_data", {}) or {}
        service = shared_data.get(
            RagRetrievalHandler.RUNTIME_CONTEXT_KEY
        )

        if service is None:
            raise RuntimeError(
                "ExecutionContext 未注入 RagHybridSearchService"
            )

        return service

    @staticmethod
    def _build_output(response: Any) -> dict[str, Any]:
        remaining_chars = settings.AGENT_RAG_MAX_CONTENT_CHARS
        results = []
        content_truncated = False

        for item in response.results:
            if remaining_chars <= 0:
                content_truncated = True
                break

            content = str(item.content or "")
            included_content = content[:remaining_chars]

            if len(included_content) < len(content):
                content_truncated = True

            remaining_chars -= len(included_content)
            results.append({
                "document_id": item.document_id,
                "title": item.title,
                "source": item.source,
                "chunk_index": item.chunk_index,
                "content": included_content,
                "similarity": item.similarity,
                "rrf_score": item.rrf_score,
                "matched_by": list(item.matched_by or []),
            })

        if len(results) < len(response.results):
            content_truncated = True

        return {
            "success": True,
            "retrieval_type": "rag",
            "query": response.query,
            "result_count": len(response.results),
            "returned_count": len(results),
            "content_truncated": content_truncated,
            "results": results,
        }

    async def handle(self, step: Any, context: Any) -> dict[str, Any]:
        query = self._get_query(step, context)
        top_k = self._get_top_k(step)
        service = self._get_service(context)

        async with observe_span(
            "rag_retrieval",
            "rag",
            {
                "step_id": (
                    str(step.step_id)
                    if getattr(step, "step_id", None) is not None
                    else None
                ),
                "query": query,
                "top_k": top_k,
            },
        ) as span:
            try:
                async with asyncio.timeout(
                    settings.RAG_RETRIEVAL_TIMEOUT
                ):
                    response = await service.search(
                        RagSearchRequest(
                            query=query,
                            top_k=top_k,
                        )
                    )
            except TimeoutError as exc:
                raise RagRetrievalTimeoutError(
                    "RAG 检索超时："
                    f"{settings.RAG_RETRIEVAL_TIMEOUT:g} 秒"
                ) from exc

            output = self._build_output(response)
            span.set_output({
                "result_count": output["result_count"],
                "returned_count": output["returned_count"],
                "content_truncated": output["content_truncated"],
                "sources": list(dict.fromkeys(
                    item["source"]
                    for item in output["results"]
                    if item["source"]
                )),
            })

            return output


rag_retrieval_handler = RagRetrievalHandler()
