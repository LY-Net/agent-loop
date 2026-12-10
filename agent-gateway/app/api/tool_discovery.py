
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.admin_auth import require_admin_access

from app.embedding.dependencies import get_embedding_space_service
from app.embedding.spaces.service import EmbeddingSpaceService

from app.tools.catalog.schemas import ToolDiscoveryQuery
from app.tools.catalog.repository import ToolCatalogRepository
from app.tools.catalog.service import ToolCatalogService

from app.tools.discovery.repository import ToolDiscoveryRepository
from app.tools.discovery.service import ToolDiscoveryService


router = APIRouter(
    prefix="/tool-discovery",
    tags=["Tool Discovery"],
    dependencies=[Depends(require_admin_access)],
)


def get_tool_discovery_service(
    db: AsyncSession = Depends(get_db),
    embedding_space_service: EmbeddingSpaceService = Depends(
        get_embedding_space_service
    ),
) -> ToolDiscoveryService:

    repository = ToolDiscoveryRepository(
        session=db,
    )

    return ToolDiscoveryService(
        repository=repository,
        embedding_space_service=embedding_space_service,
    )


def get_tool_catalog_service(
    db: AsyncSession = Depends(get_db),
    embedding_space_service: EmbeddingSpaceService = Depends(
        get_embedding_space_service
    ),
) -> ToolCatalogService:

    repository = ToolCatalogRepository(
        session=db,
    )

    return ToolCatalogService(
        repository=repository,
        embedding_space_service=embedding_space_service,
    )


# ============================================================
# 1. 工具混合检索
# POST /tool-discovery/search
# ============================================================

@router.post("/search")
async def discover_tools(
    query: ToolDiscoveryQuery,
    service: ToolDiscoveryService = Depends(
        get_tool_discovery_service
    ),
):
    try:
        result = await service.discover(query)

        return {
            "success": True,
            "data": result.model_dump(mode="json"),
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="工具发现失败",
        )


# ============================================================
# 2. 按需加载工具完整 Schema
# GET /tool-discovery/tools/{tool_id}
# ============================================================

@router.get("/tools/{tool_id}")
async def load_tool(
    tool_id: str,
    service: ToolCatalogService = Depends(
        get_tool_catalog_service
    ),
):
    try:
        tool = await service.load_tool(tool_id)

        if tool is None:
            raise HTTPException(
                status_code=404,
                detail="工具不存在或当前不可用",
            )

        return {
            "success": True,
            "data": tool.model_dump(mode="json"),
        }

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="工具 Schema 加载失败",
        )
