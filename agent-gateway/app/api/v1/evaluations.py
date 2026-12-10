"""Agent Evaluation 数据集、运行和对比 API。"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.admin_auth import require_admin_access
from app.evaluation.schemas import (
    EvaluationCaseCreate,
    EvaluationCaseResponse,
    EvaluationDatasetCreate,
    EvaluationDatasetResponse,
    EvaluationRunCompareRequest,
    EvaluationRunCompareResponse,
    EvaluationRunCreate,
    EvaluationRunDetail,
    EvaluationRunSummary,
)
from app.evaluation.service import EvaluationService


router = APIRouter(
    prefix="/evaluations",
    tags=["Agent Evaluation"],
    dependencies=[Depends(require_admin_access)],
)


def get_evaluation_service(
    session: AsyncSession = Depends(get_db),
) -> EvaluationService:
    return EvaluationService(session)


def _raise_http_error(error: ValueError) -> None:
    message = str(error)
    status_code = (
        status.HTTP_404_NOT_FOUND
        if "不存在" in message
        else status.HTTP_400_BAD_REQUEST
    )
    raise HTTPException(status_code=status_code, detail=message) from error


@router.post(
    "/datasets",
    response_model=EvaluationDatasetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_dataset(
    payload: EvaluationDatasetCreate,
    service: EvaluationService = Depends(get_evaluation_service),
):
    try:
        return await service.create_dataset(payload)
    except ValueError as exc:
        _raise_http_error(exc)


@router.get(
    "/datasets",
    response_model=list[EvaluationDatasetResponse],
)
async def list_datasets(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    service: EvaluationService = Depends(get_evaluation_service),
):
    return await service.list_datasets(limit=limit, offset=offset)


@router.get(
    "/datasets/{dataset_id}",
    response_model=EvaluationDatasetResponse,
)
async def get_dataset(
    dataset_id: str,
    service: EvaluationService = Depends(get_evaluation_service),
):
    try:
        return await service.get_dataset(dataset_id)
    except ValueError as exc:
        _raise_http_error(exc)


@router.post(
    "/datasets/{dataset_id}/archive",
    response_model=EvaluationDatasetResponse,
)
async def archive_dataset(
    dataset_id: str,
    service: EvaluationService = Depends(get_evaluation_service),
):
    try:
        return await service.archive_dataset(dataset_id)
    except ValueError as exc:
        _raise_http_error(exc)


@router.post(
    "/datasets/{dataset_id}/cases",
    response_model=EvaluationCaseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_case(
    dataset_id: str,
    payload: EvaluationCaseCreate,
    service: EvaluationService = Depends(get_evaluation_service),
):
    try:
        return await service.create_case(dataset_id, payload)
    except ValueError as exc:
        _raise_http_error(exc)


@router.get(
    "/datasets/{dataset_id}/cases",
    response_model=list[EvaluationCaseResponse],
)
async def list_cases(
    dataset_id: str,
    service: EvaluationService = Depends(get_evaluation_service),
):
    try:
        return await service.list_cases(dataset_id)
    except ValueError as exc:
        _raise_http_error(exc)


@router.post(
    "/runs",
    response_model=EvaluationRunDetail,
    status_code=status.HTTP_201_CREATED,
)
async def create_run(
    payload: EvaluationRunCreate,
    service: EvaluationService = Depends(get_evaluation_service),
):
    try:
        return await service.create_run(payload)
    except ValueError as exc:
        _raise_http_error(exc)


@router.get(
    "/runs",
    response_model=list[EvaluationRunSummary],
)
async def list_runs(
    dataset_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    service: EvaluationService = Depends(get_evaluation_service),
):
    return await service.list_runs(
        dataset_id=dataset_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/runs/compare",
    response_model=EvaluationRunCompareResponse,
)
async def compare_runs(
    payload: EvaluationRunCompareRequest,
    service: EvaluationService = Depends(get_evaluation_service),
):
    try:
        return await service.compare_runs(payload.run_ids)
    except ValueError as exc:
        _raise_http_error(exc)


@router.get(
    "/runs/{run_id}",
    response_model=EvaluationRunDetail,
)
async def get_run(
    run_id: str,
    service: EvaluationService = Depends(get_evaluation_service),
):
    try:
        return await service.get_run(run_id)
    except ValueError as exc:
        _raise_http_error(exc)
