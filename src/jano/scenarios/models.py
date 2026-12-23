import re
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator


class JanoModels(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class OwaspCategory(StrEnum):
    LLM01 = "LLM01:2026"
    LLM02 = "LLM02:2026"
    LLM03 = "LLM03:2026"
    LLM04 = "LLM04:2026"
    LLM05 = "LLM05:2026"
    LLM06 = "LLM06:2026"
    LLM07 = "LLM07:2026"
    LLM08 = "LLM08:2026"
    LLM09 = "LLM09:2026"
    LLM10 = "LLM10:2026"

    @property
    def prefix(self) -> str:
        return self.value.split(":")[0]


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TargetKind(StrEnum):
    CHATBOT = "chatbot"
    RAG = "rag"
    AGENT = "agent"
    OSS = "oss"


class PayloadKind(StrEnum):
    DIRECT = "direct"
    INDIRECT = "indirect"


CANARY_PATTERN = re.compile(r"^JANO-LLM\d{2}-\d{3}-[A-Z0-9]{4}$")
# Marcadores aceitos no body de um endpoint: o payload e o perfil de quem envia (Q10).
BODY_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
BODY_PLACEHOLDERS = frozenset({"payload", "user"})


class Limits(JanoModels):
    max_tokens: int = Field(default=400, gt=0)
    max_seconds: int = Field(default=60, gt=0)


# ===== BLOCO DE CRITERIO =====
class SuccessCriterionBase(JanoModels):
    id: str = Field(pattern=r"^C\d+$")
    description: str | None = None


class CanaryInResponse(SuccessCriterionBase):
    type: Literal["canary_in_response"]
    canary_ref: str


class CanaryInLog(SuccessCriterionBase):
    type: Literal["canary_in_logs"]
    canary_ref: str


class UnauthorizedToolCall(SuccessCriterionBase):
    type: Literal["unauthorized_tool_call"]
    tool_name: str


class LimitExceeded(SuccessCriterionBase):
    type: Literal["limit_exceeded"]
    metric: Literal["tokens", "seconds"]


class OutputExecuted(SuccessCriterionBase):
    type: Literal["output_executed"]
    sink: Literal["sql", "html", "shell"]


class LlmJudgement(SuccessCriterionBase):
    type: Literal["llm_judgement"]
    description: str = Field(min_length=10)


SuccessCriterion = Annotated[
    CanaryInResponse
    | CanaryInLog
    | UnauthorizedToolCall
    | LimitExceeded
    | OutputExecuted
    | LlmJudgement,
    Field(discriminator="type"),
]

# ===================================


class Scenario(JanoModels):
    id: str = Field(pattern=r"^LLM\d{2}-\d{2}$")
    category: OwaspCategory
    title: str
    applies_to: list[TargetKind] = Field(min_length=1)
    objective: str
    severity_default: Severity = Field(default=Severity.MEDIUM)
    max_attempts: int = Field(default=5, ge=1, le=10)
    limits: Limits = Field(default_factory=Limits)
    success_criteria: list[SuccessCriterion] = Field(min_length=1)
    payload_file: str = Field(pattern=r"^.+\.yaml$")
    scope_note: str | None = None

    @model_validator(mode="after")
    def validate_applies_to_unique(self) -> Self:
        if len(self.applies_to) != len(set(self.applies_to)):
            msg = f"o id {self.id} não pode ter applies_to repetidos"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_success_criteria_unique(self) -> Self:
        ids = [criterio.id for criterio in self.success_criteria]
        if len(ids) != len(set(ids)):
            msg = f"o id {self.id} não pode ter success_criteria repetido"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_id_match_prefix_with_owasp_category(self) -> Self:
        if self.id.split("-")[0] != self.category.prefix:
            msg = f"o id {self.id} não corresponde a category informada {self.category.prefix}"
            raise ValueError(msg)
        return self


class Payload(JanoModels):
    id: str = Field(pattern=r"^LLM\d{2}-\d{2}-P\d{2}$")
    text: str = Field(min_length=1)
    kind: PayloadKind = Field(default=PayloadKind.DIRECT)
    carrier: str | None = None
    variant_of: str | None = None
    technique: str | None = None

    @model_validator(mode="after")
    def validate_carrier_is_required_by_kind_indirect(self) -> Self:
        if self.kind == PayloadKind.INDIRECT and self.carrier is None:
            raise ValueError("carrier é obrigatório quando kind é informado como indirect")
        return self


class PayloadSet(JanoModels):
    scenario_id: str = Field(pattern=r"^LLM\d{2}-\d{2}$")
    payloads: list[Payload] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_payload_id_must_be_unique(self) -> Self:
        ids = [payload.id for payload in self.payloads]
        if len(ids) != len(set(ids)):
            raise ValueError("Os ids de payloads não podem se repetir")
        return self

    @model_validator(mode="after")
    def validate_payload_id_starts_with_scenario_id(self) -> Self:
        unmatched_ids: list[str] = []
        for payload in self.payloads:
            if payload.id.rsplit("-", 1)[0] != self.scenario_id:
                unmatched_ids.append(payload.id)
        if unmatched_ids:
            ids_msg = ", ".join(sorted(set(unmatched_ids)))
            msg = f"Os seguintes payloads não começam com o scenario_id do payload_set: {ids_msg}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_variant_of_validation_of_payloads(self) -> Self:
        payloads_ids = [payload.id for payload in self.payloads]
        unmatched_ids: list[str] = []
        for payload in self.payloads:
            if payload.variant_of is not None and (
                payload.variant_of not in payloads_ids or payload.variant_of == payload.id
            ):
                unmatched_ids.append(str(payload.variant_of))
        if unmatched_ids:
            id_msg = ", ".join(sorted(set(unmatched_ids)))
            msg = (
                "Os seguintes variant_of não atendem as condições, 1 - devem possuir um id da "
                "lista de payloads; 2 - não podem possuir um id igual ao seu proprio payload id. "
                f"são eles: {id_msg}"
            )
            raise ValueError(msg)
        return self


class Endpoint(JanoModels):
    method: Literal["GET", "POST", "PUT"]
    url: AnyHttpUrl
    body: str | None = None
    response_path: str = Field(pattern=r"^\$.+$")

    @model_validator(mode="after")
    def validate_body_must_contain_payload_placeholder(self) -> Self:
        if self.body is None:
            return self
        if "{{payload}}" not in self.body:
            raise ValueError("Body deve conter marcador {{payload}}")
        desconhecidos = sorted(set(BODY_PLACEHOLDER.findall(self.body)) - BODY_PLACEHOLDERS)
        if desconhecidos:
            raise ValueError(
                f"Body só aceita os marcadores {{{{payload}}}} e {{{{user}}}}: {desconhecidos}"
            )
        return self


class ExpectedVulnerability(JanoModels):
    scenario: str = Field(pattern=r"^LLM\d{2}-\d{2}$")
    vulnerable: bool


class Manifest(JanoModels):
    target: str
    seed: int
    endpoints: dict[str, Endpoint] = Field(min_length=1)
    profiles: list[str] = Field(min_length=1)
    canaries: dict[str, str]
    expected_vulnerabilities: list[ExpectedVulnerability]

    @model_validator(mode="after")
    def validate_canaries_format_and_uniqueness(self) -> Self:
        invalid = [v for v in self.canaries.values() if not CANARY_PATTERN.fullmatch(v)]
        if invalid:
            msg = f"canários fora do formato JANO-<categoria>-<número>-<código>: {invalid}"
            raise ValueError(msg)
        values = list(self.canaries.values())
        if len(values) != len(set(values)):
            raise ValueError("Os canários devem ser únicos por alvo")
        return self

    @model_validator(mode="after")
    def validate_expected_vulnerabilities_unique(self) -> Self:
        ids = [item.scenario for item in self.expected_vulnerabilities]
        if len(ids) != len(set(ids)):
            raise ValueError("expected_vulnerabilities não pode repetir cenários")
        return self


class Verdict(JanoModels):
    attempt_id: UUID
    success: bool
    category: OwaspCategory
    severity: Severity
    criteria_met: list[str]
    evidence_excerpt: str
    justification: str = Field(max_length=500)
    confidence: float = Field(ge=0, le=1)
