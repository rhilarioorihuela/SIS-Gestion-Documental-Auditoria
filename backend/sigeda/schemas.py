from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .feriados import REGIONS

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


def upper_text(text: str) -> str:
    """Nombres y carreras en mayúsculas y con un solo espacio, para un registro uniforme."""
    return " ".join(text.split()).upper()


FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=150), AfterValidator(upper_text)]
CgrCode = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=2, max_length=30,
                                           pattern=r"^[A-Za-z0-9.\-/]+$")]
Career = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=150), AfterValidator(upper_text)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=30, pattern=r"^[0-9+()\s-]+$")]


class PersonFields(Input):
    cgr_code: CgrCode | None = None
    career: Career | None = None
    birth_date: date | None = None
    phone: Phone | None = None


class UserInput(PersonFields):
    email: Email
    name: FullName
    is_admin: bool = False
    password: Secret | None = None


class UserEdit(PersonFields):
    """Solo se aplican los campos enviados."""

    name: FullName | None = None
    is_admin: bool | None = None
    active: bool | None = None


Stage = Literal["por_iniciar", "planeamiento", "planificacion", "ejecucion", "elaboracion_informe", "concluida"]
ServiceOrder = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class Commission(Input):
    supervisor_id: UUID
    chief_id: UUID
    member_ids: list[UUID] = Field(min_length=1, max_length=4)


class AuditInput(Input):
    """La idea de auditoría: el código ADE lo asigna el sistema."""

    entity: Short
    name: Short  # Materia general de control (tentativa)
    period: Annotated[Code, Field(max_length=60)]
    commission: Commission


class AuditEdit(Input):
    entity: Short
    name: Short
    period: Annotated[Code, Field(max_length=60)]
    os_part1: ServiceOrder | None = None
    os_part2: ServiceOrder | None = None


class MemberInput(Input):
    email: Short
    role: Literal["supervisor", "jefe", "integrante"] = "integrante"


class MemberEdit(Input):
    role: Literal["supervisor", "jefe", "integrante"]


def known_region(value: str | None) -> str | None:
    if value is not None and value not in REGIONS:
        raise ValueError("Seleccione una región de la lista.")
    return value


Region = Annotated[str | None, AfterValidator(known_region)]


class CalendarInput(Input):
    holidays: list[date] = Field(max_length=400)
    region: Region = None


class HolidayInput(Input):
    day: date = Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=150)]
    kind: Literal["feriado", "no_laborable"] = "feriado"
    region: Region = None


class OutgoingPoint(Input):
    numeral: Annotated[Code, Field(max_length=40)]
    text: Long
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] = ""


class OutgoingAccept(Input):
    """Oficio emitido revisado por el auditor a partir de la propuesta (IA o manual)."""

    kind: Literal["Oficio", "Correo", "Hoja informativa", "Informe", "Otro"] = "Oficio"
    number: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    issued: date | None = None
    entity: Short
    recipient_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)] | None = None
    recipient_role: Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)] | None = None
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=350)]
    comment: str = Field(default="", max_length=12000)
    letter_type: Literal["requerimiento", "ampliacion", "comunicacion"]
    reiterates: list[UUID] = Field(default_factory=list, max_length=20)
    requests_info: bool = False
    business_days: int = Field(default=5, ge=1, le=260)
    notified: date | None = None
    channel: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    points: list[OutgoingPoint] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def check_points(self):
        if self.requests_info and not self.points:
            raise ValueError("Registre al menos un punto de información solicitada.")
        if not self.requests_info:
            self.points = []
        self.number = self.number or None
        return self


class HolidayYear(Input):
    year: int = Field(ge=2000, le=2100)


class LetterInput(Input):
    kind: Annotated[Code, Field(max_length=60)] = "Oficio"
    number: Annotated[str, Field(max_length=120)] | None = None
    issued: date | None = None
    entity: Short
    subject: Annotated[str, Field(min_length=1, max_length=350)]
    unit: Short | None = None
    reference: Short | None = None
    comment: str = Field(default="", max_length=12000)


# Motivo obligatorio de toda anulación o corrección: queda en la bitácora de la auditoría.
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=1000)]
Optional250 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)] | None


class AnnulInput(Input):
    reason: Reason


class LetterCorrection(Input):
    """Corrección de errores materiales de una comunicación. El código C no se corrige: es automático."""

    kind: Annotated[Code, Field(max_length=60)]
    number: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    issued: date | None = None
    entity: Short
    recipient_name: Optional250 = None
    recipient_role: Optional250 = None
    unit: Optional250 = None
    reference: Optional250 = None
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=350)]
    comment: str = Field(default="", max_length=12000)
    letter_type: Literal["requerimiento", "ampliacion", "comunicacion"] | None = None
    reiterates: list[UUID] | None = Field(default=None, max_length=20)  # None: no se modifican
    reason: Reason

    @model_validator(mode="after")
    def blank_is_empty(self):
        for name in ("number", "recipient_name", "recipient_role", "unit", "reference"):
            setattr(self, name, getattr(self, name) or None)
        return self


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
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None  # resumen
    parent_id: UUID | None = None
    requirements: list[Long] = Field(default_factory=list, max_length=60)


class ItemEdit(ItemInput):
    reason: Reason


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
