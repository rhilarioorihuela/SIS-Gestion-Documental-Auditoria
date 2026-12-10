from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    email: Short
    password: Annotated[str, Field(min_length=1, max_length=150)]


Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=5, max_length=250,
                                         pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Secret = Annotated[str, Field(min_length=1, max_length=128)]


class PasswordChange(Input):
    current: Secret
    new: Secret


class UserInput(Input):
    email: Email
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=150)]
    is_admin: bool = False
    password: Secret | None = None


class UserEdit(Input):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=150)]
    is_admin: bool
    active: bool


class AuditInput(Input):
    code: Annotated[Code, Field(max_length=40)]
    name: Short
    entity: Short
    period: Annotated[Code, Field(max_length=60)]


class AuditEdit(Input):
    name: Short
    entity: Short
    period: Annotated[Code, Field(max_length=60)]
    stage: Annotated[Code, Field(max_length=40)]


class MemberInput(Input):
    email: Short
    role: Literal["jefe", "integrante"] = "integrante"


class MemberEdit(Input):
    role: Literal["jefe", "integrante"]


class CalendarInput(Input):
    holidays: list[date] = Field(max_length=400)


class LetterInput(Input):
    kind: Annotated[Code, Field(max_length=60)] = "Oficio"
    number: Annotated[str, Field(max_length=120)] | None = None
    issued: date | None = None
    entity: Short
    subject: Annotated[str, Field(min_length=1, max_length=350)]
    paper_code: Code | None = None
    unit: Short | None = None
    reference: Short | None = None
    comment: str = Field(default="", max_length=12000)


class DeadlineInput(Input):
    business_days: int = Field(default=5, ge=1, le=260)
    explicit_due: date | None = None


class RequirementInput(DeadlineInput):
    letter: LetterInput


class ImportProposal(Input):
    received: date | None = None
    channel: str = Field(default="", max_length=60)
    sgd_codes: list[Code] = Field(default_factory=list, max_length=20)
    link_kind: Literal["responde", "complementa", "solicita_ampliacion", "concede_ampliacion", "adjunta",
                       "reitera", "referencia"] | None = None
    requerimiento: bool | None = None


class ItemInput(Input):
    numeral: Annotated[Code, Field(max_length=40)]
    text: Long
    parent_id: UUID | None = None
    requirements: list[Long] = Field(default_factory=list, max_length=60)


class NotificationInput(Input):
    effective: date
    channel: Annotated[Code, Field(max_length=60)]
    reference: str = Field(default="", max_length=150)
    document_id: UUID | None = None


class ExtensionInput(Input):
    reference: Annotated[str, Field(min_length=1, max_length=150)]
    decision: Literal["solicitada", "concedida", "denegada"]
    effective: date | None = None
    granted_due: date | None = None


class ReceiptInput(Input):
    received: date | None = None
    channel: Annotated[Code, Field(max_length=60)]
    sgd_codes: list[Code] = Field(default_factory=list, max_length=20)
    completeness: Literal["parcial", "completa"] = "parcial"


class ResponseInput(Input):
    letter: LetterInput
    receipt: ReceiptInput
    request_ids: list[UUID] = Field(default_factory=list, max_length=60)


class EvidenceInput(Input):
    document_id: UUID
    chunk_id: UUID | None = None
    justification: str = Field(default="", max_length=3000)
    state: Literal["propuesta", "confirmada", "rechazada"] = "propuesta"


class EvidenceEdit(Input):
    justification: str = Field(default="", max_length=3000)
    state: Literal["propuesta", "confirmada", "rechazada"]


class AssessmentInput(Input):
    coverage: Literal["completa", "parcial", "sin_evidencia", "no_evaluable", "no_aplicable_propuesta"]
    missing: str = Field(default="", max_length=6000)
    limitations: str = Field(default="", max_length=6000)


class SearchInput(Input):
    query: Annotated[str, Field(min_length=1, max_length=250)]
    group: Code | None = None
    mode: Literal["textual", "hibrida"] = "textual"
