"""Agent Evaluation 请求、观测与响应契约。"""

from datetime import datetime
from typing import Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


class ExpectedToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=200)
    arguments: dict[str, Any] = Field(default_factory=dict)
    require_success: bool = True


class EvaluationExpectedOutput(BaseModel):
    """单条用例的结构化判定标准。"""

    model_config = ConfigDict(extra="forbid")

    intent: str | None = Field(default=None, max_length=200)
    tools: list[ExpectedToolCall] = Field(default_factory=list)
    tool_order_matters: bool = True
    answer_exact: str | None = None
    answer_contains: list[str] = Field(default_factory=list)
    answer_facts: dict[str, Any] = Field(default_factory=dict)
    relevant_rag_document_ids: list[str] = Field(default_factory=list)
    requires_completion: bool = True

    @model_validator(mode="after")
    def normalize(self) -> Self:
        if self.intent is not None:
            self.intent = self.intent.strip() or None

        if self.answer_exact is not None:
            self.answer_exact = self.answer_exact.strip()

        self.answer_contains = list(dict.fromkeys(
            value.strip()
            for value in self.answer_contains
            if value and value.strip()
        ))
        self.relevant_rag_document_ids = list(dict.fromkeys(
            value.strip()
            for value in self.relevant_rag_document_ids
            if value and value.strip()
        ))
        return self


class ObservedToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=200)
    arguments: dict[str, Any] = Field(default_factory=dict)
    success: bool


class EvaluationObservation(BaseModel):
    """一次 Agent 执行的统一评测观测。"""

    model_config = ConfigDict(extra="forbid")

    intent: str | None = Field(default=None, max_length=200)
    tool_calls: list[ObservedToolCall] = Field(default_factory=list)
    answer: str | None = None
    answer_facts: dict[str, Any] = Field(default_factory=dict)
    rag_document_ids: list[str] = Field(default_factory=list)
    execution_status: str | None = Field(default=None, max_length=64)
    duration_ms: int | None = Field(default=None, ge=0)
    token_usage: int | None = Field(default=None, ge=0)
    failure_reasons: list[str] = Field(default_factory=list)
    model_name: str | None = Field(default=None, max_length=200)
    prompt_version: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def normalize(self) -> Self:
        self.rag_document_ids = list(dict.fromkeys(
            value.strip()
            for value in self.rag_document_ids
            if value and value.strip()
        ))
        self.failure_reasons = list(dict.fromkeys(
            value.strip()[:512]
            for value in self.failure_reasons
            if value and value.strip()
        ))
        return self


class EvaluationDatasetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    version: str = Field(default="1.0.0", min_length=1, max_length=64)
    description: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvaluationDatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    dataset_id: str
    name: str
    version: str
    description: str
    status: str
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias="metadata_json",
    )
    created_at: datetime
    updated_at: datetime


class EvaluationCaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_key: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=200)
    user_input: str = Field(min_length=1, max_length=20_000)
    expected_output: EvaluationExpectedOutput
    tags: list[str] = Field(default_factory=list)
    weight: float = Field(default=1.0, gt=0, le=100)
    pass_threshold: float = Field(default=1.0, ge=0, le=1)

    @model_validator(mode="after")
    def normalize_tags(self) -> Self:
        self.tags = list(dict.fromkeys(
            value.strip()
            for value in self.tags
            if value and value.strip()
        ))
        return self


class EvaluationCaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    case_id: str
    dataset_id: str
    case_key: str
    name: str
    user_input: str
    expected_output: EvaluationExpectedOutput
    tags: list[str]
    weight: float
    pass_threshold: float
    created_at: datetime


class EvaluationRunCaseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=36)
    trace_id: str | None = Field(default=None, max_length=36)
    observation: EvaluationObservation | None = None

    @model_validator(mode="after")
    def require_one_observation_source(self) -> Self:
        source_count = int(self.trace_id is not None) + int(
            self.observation is not None
        )

        if source_count != 1:
            raise ValueError(
                "trace_id 与 observation 必须且只能提供一个"
            )

        return self


class EvaluationRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: str = Field(min_length=1, max_length=36)
    name: str = Field(min_length=1, max_length=200)
    model_name: str | None = Field(default=None, max_length=200)
    prompt_version: str | None = Field(default=None, max_length=128)
    config: dict[str, Any] = Field(default_factory=dict)
    require_all_cases: bool = True
    cases: list[EvaluationRunCaseInput] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_cases(self) -> Self:
        case_ids = [item.case_id for item in self.cases]

        if len(case_ids) != len(set(case_ids)):
            raise ValueError("同一评测运行不能重复提交 case_id")

        return self


class EvaluationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    result_id: str
    evaluation_run_id: str
    case_id: str
    trace_id: str | None
    case_snapshot: dict[str, Any]
    actual_output: EvaluationObservation
    metrics: dict[str, Any]
    passed: bool
    score: float
    failure_reasons: list[str]
    duration_ms: int | None
    token_usage: int | None
    created_at: datetime


class EvaluationRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    evaluation_run_id: str
    dataset_id: str
    name: str
    status: str
    model_name: str | None
    prompt_version: str | None
    config: dict[str, Any]
    metrics: dict[str, Any]
    total_cases: int
    completed_cases: int
    passed_cases: int
    error_message: str | None
    started_at: datetime
    ended_at: datetime | None
    duration_ms: int | None
    created_at: datetime


class EvaluationRunDetail(EvaluationRunSummary):
    results: list[EvaluationResultResponse] = Field(default_factory=list)


class EvaluationRunCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_ids: list[str] = Field(min_length=2, max_length=20)

    @model_validator(mode="after")
    def unique_run_ids(self) -> Self:
        if len(self.run_ids) != len(set(self.run_ids)):
            raise ValueError("run_ids 不能重复")
        return self


class EvaluationRunComparisonItem(BaseModel):
    evaluation_run_id: str
    model_name: str | None
    prompt_version: str | None
    metrics: dict[str, Any]
    delta_from_baseline: dict[str, float]


class EvaluationRunCompareResponse(BaseModel):
    baseline_run_id: str
    runs: list[EvaluationRunComparisonItem]
