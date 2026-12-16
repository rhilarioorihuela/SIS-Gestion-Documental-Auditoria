"""Pruebas sin servicios externos: importadores, normalización y política de contraseñas."""

from datetime import date

from openpyxl import load_workbook
import pytest

from generate import generate
from sigeda.imports import (
    channel, date_value, inspect_correspondence, inspect_index, number_core, reception_date, sgd_codes,
)
from sigeda.security import password_hash, password_problems, temporary_password, verify_password
from sigeda.workflow import business_due, deadline


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sinteticos")
    generate(folder)
    return folder


def test_dates_in_real_formats():
    assert date_value("31.07.2026") == "2026-07-31"
    assert date_value("2026-08-13 14:49:00") == "2026-08-13"
    assert date_value("14/10/2026") == "2026-10-14"
    assert date_value("") is None and date_value("sin fecha") is None


def test_free_text_reception():
    assert channel("Mesa de partes virtual (SGD)") == "Mesa de partes virtual"
    assert channel("Mesa de partes presencial") == "Mesa de partes presencial"
    assert channel("correo del 04.11.2026") == "Correo electrónico"
    assert channel("Casilla electrónica de la CGR") == "Casilla Electrónica - CGR"
    assert channel("") == ""
    assert reception_date("correo del 04.11.2026") == "2026-11-04"
    assert reception_date("Mesa de partes presencial") is None  # nunca se usa la fecha de emisión
    assert sgd_codes("SGD\nProveído 00044-2026") == ["Proveído 00044-2026"]
    assert number_core("Oficio N° 001-2026-CG/OCE-AD-SCI") == "1-2026" == number_core("001-2026-CG/OCE-AD")
    assert number_core("Memorando sin número") is None


def test_business_days_and_extensions():
    friday = date(2026, 10, 9)
    assert business_due(friday, 1, ["2026-10-12"]) == date(2026, 10, 13)
    assert business_due(friday, 5, ["2026-10-12"]) == date(2026, 10, 19)
    request = {"original_due": date(2026, 10, 19)}
    requested = [{"decision": "solicitada", "effective": None, "created": 1, "granted_due": None}]
    # Pedido sin respuesta de la comisión: se muestra «ampliación pedida» (no vigente ni vencido)
    assert deadline(request, requested, date(2026, 10, 15)) == (date(2026, 10, 19), "ampliacion_pedida")
    granted = requested + [{"decision": "concedida", "effective": date(2026, 10, 16), "created": 2,
                            "granted_due": date(2026, 10, 27)}]
    assert deadline(request, granted, date(2026, 10, 15))[0] == date(2026, 10, 19)
    assert deadline(request, granted, date(2026, 10, 20)) == (date(2026, 10, 27), "vigente")
    assert deadline({"original_due": None}, [], date(2026, 10, 20)) == (None, "sin_notificar")


def test_index_preview(files):
    rows = inspect_index(load_workbook(files / "indice-sintetico.xlsx"))
    by_id = {next(iter(row["values"].values())): row for row in rows}
    assert [row["values"]["ID_RELACION"] for row in rows if row["issues"]] == ["REL-DEMO-002"]
    assert by_id["REL-DEMO-001"]["proposed"]["alcance"] == "oficio"
    assert by_id["REL-DEMO-003"]["proposed"]["tipo_relacion"] == "NO_DETERMINADA"
    assert any("mapea explícitamente" in warning for warning in by_id["REL-DEMO-003"]["warnings"])
    assert by_id["REL-DEMO-004"]["proposed"]["alcance"] == "pendiente_clasificacion"
    assert by_id["D-DEMO-002"]["proposed"]["bytes_compartidos"] == 2
    assert any("SHA-256" in warning for warning in by_id["D-DEMO-003"]["warnings"])
    # Las fechas con hora del índice real no generan incidencias.
    assert not any("fecha" in warning.lower() for row in rows for warning in row["warnings"])


def test_correspondence_preview(files):
    rows = inspect_correspondence(load_workbook(files / "correspondencia-sintetica.xlsx"))
    first, continuation, typo = rows
    assert not any(row["issues"] for row in rows)
    assert first["proposed"]["emitido"] and first["proposed"]["requerimiento"]
    assert first["proposed"]["recepcion"] == "2026-10-14" and first["proposed"]["vinculo"] == "responde"
    assert continuation["values"]["B"] is None and not continuation["proposed"]["emitido"]
    assert continuation["proposed"]["fila_oficio"] == first["row"]
    assert continuation["proposed"]["recepcion"] == "2026-10-15"
    assert continuation["proposed"]["medio"] == "Correo electrónico"
    assert any("posterior a la notificación" in warning for warning in typo["warnings"])
    assert typo["proposed"]["emision_emitido"] == "2027-10-05"  # se conserva, no se corrige


def test_password_policy():
    assert password_problems("corta")
    assert password_problems("solominusculasmuylarga")
    assert password_problems("Ana.Perez-2026!", email="ana.perez@entidad.gob.pe", name="Ana Pérez")
    assert not password_problems("Comision-Control#2026")
    generated = temporary_password()
    assert not password_problems(generated)
    stored = password_hash(generated)
    assert stored.startswith("scrypt$") and verify_password(generated, stored) and not verify_password("x", stored)


def test_legacy_password_hashes_remain_valid():
    import hashlib
    salt = "00" * 16
    legacy = f"{salt}:{hashlib.scrypt(b'SigedaDemo2026!', salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()}"
    assert verify_password("SigedaDemo2026!", legacy)


def test_national_holidays():
    from sigeda.feriados import easter, national_holidays

    assert easter(2025) == date(2025, 4, 20) and easter(2026) == date(2026, 4, 5) and easter(2027) == date(2027, 3, 28)
    days = dict(national_holidays(2026))
    assert len(days) == 16
    assert days[date(2026, 4, 3)] == "Viernes Santo" and days[date(2026, 12, 9)] == "Batalla de Ayacucho"


def test_outgoing_proposal_normalization():
    from types import SimpleNamespace
    from sigeda.oficios import normalize, summary_of

    assert summary_of("Remitir el POI 2026.") == "Remitir el POI 2026."
    long_text = "Remitir copia de los informes de supervisión de las obras ejecutadas durante los años 2024 y 2025"
    assert summary_of(long_text, "Informes de supervisión de obras 2024-2025") == "Informes de supervisión de obras 2024-2025"
    assert len(summary_of(long_text, long_text)) == 50
    letters = [SimpleNamespace(id="a1", paper_code="C1.1.1", number="001-2026-CG/ADE", direction="emitida"),
               SimpleNamespace(id="a2", paper_code="C1.1.2", number="002-2026-CG/ADE", direction="emitida"),
               SimpleNamespace(id="b1", paper_code="C2.1.1", number="368-2026-GRL/GGR", direction="recibida")]
    data = {
        "tipo_documento": "Oficio", "numero": "005-2026-CG/ADE", "fecha": "2026-11-20", "asunto": "Reitera pedido",
        "entidad_destinataria": "Gobierno Regional de Lima", "destinatario_nombre": "ING. JUAN PÉREZ ROJAS",
        "destinatario_cargo": "Gerente General Regional", "tipo_oficio": "requerimiento", "ampliacion": None,
        "documentos_citados": [{"codigo": None, "numero": "Oficio N.° 002-2026-CG/ADE", "relacion": "reitera"},
                               {"codigo": "C1.1.1", "numero": "001", "relacion": "reitera"},
                               {"codigo": None, "numero": "099-2025-XYZ", "relacion": "reitera"}],
        "solicita_informacion": True, "plazo_dias_habiles": 5, "referencias": ["Oficio N.° 002-2026-CG/ADE"],
        "observaciones": "", "puntos": [{"numeral": "1", "texto": f"Punto {n} " + "x" * n, "resumen": "R" * 60} for n in range(1, 56)],
    }
    result = normalize(data, letters)
    assert [(r["letter_id"], r["kind"]) for r in result["related"]] == [("a2", "reitera"), ("a1", "reitera"), (None, "reitera")]
    assert "099-2025-XYZ" in result["notes"] and result["extension"] is None
    assert len(result["points"]) == 50 and len({p["numeral"] for p in result["points"]}) == 50
    assert all(len(p["summary"]) <= 50 for p in result["points"])
    assert result["business_days"] == 5 and result["issued"] == "2026-11-20" and result["requests_info"]
    assert (result["entity"], result["recipient_name"], result["recipient_role"]) == (
        "Gobierno Regional de Lima", "ING. JUAN PÉREZ ROJAS", "Gerente General Regional")


def test_outgoing_extension_proposal():
    """Oficio de ampliación: citas agrupadas separadas, relación según el origen y días concedidos."""
    from types import SimpleNamespace
    from sigeda.oficios import normalize, split_cited

    assert split_cited("Oficio N° 001 y 002-2026-CG/OCE de 14 de agosto") == [
        "Oficio N° 001-2026-CG/OCE de 14 de agosto", "Oficio N° 002-2026-CG/OCE de 14 de agosto"]
    assert split_cited("Oficios 003, 004 y 005-2026-X") == ["Oficios 003-2026-X", "Oficios 004-2026-X", "Oficios 005-2026-X"]
    assert split_cited("Oficio N° 368-2026-GRL/GGR") == ["Oficio N° 368-2026-GRL/GGR"]
    letters = [SimpleNamespace(id="r1", paper_code="C1.1.2", number="001-2026-CG/OCE", direction="emitida"),
               SimpleNamespace(id="r2", paper_code="C1.1.3", number="002-2026-CG/OCE", direction="emitida"),
               SimpleNamespace(id="e1", paper_code="C2.1.1", number="368-2026-GRL/GGR", direction="recibida")]
    data = {"tipo_documento": "Oficio", "numero": "003-2026-CG/OCE", "fecha": "2026-08-20", "asunto": "Ampliación",
            "entidad_destinataria": "GRL", "destinatario_nombre": None, "destinatario_cargo": None,
            "tipo_oficio": "ampliacion", "solicita_informacion": False, "plazo_dias_habiles": None, "puntos": [],
            "documentos_citados": [{"numero": "Oficio N° 001 y 002-2026-CG/OCE", "codigo": None, "relacion": "amplia_plazo"},
                                   {"numero": "Oficio N° 368-2026-GRL/GGR", "codigo": None, "relacion": "amplia_plazo"}],
            "ampliacion": {"decision": "parcial", "dias_concedidos": 5, "dias_solicitados": 10},
            "referencias": ["Oficio N° 368-2026-GRL/GGR", "Ley N° 27785"], "observaciones": ""}
    result = normalize(data, letters)
    assert [(r["letter_id"], r["kind"]) for r in result["related"]] == [
        ("r1", "concede_ampliacion"), ("r2", "concede_ampliacion"), ("e1", "responde")]  # lo de la entidad se responde
    assert result["extension"] == {"decision": "parcial", "days": 5, "requested_days": 10}
    assert result["reference"] == "Oficio N° 368-2026-GRL/GGR\nLey N° 27785"  # una referencia por línea
    assert result["letter_type_other"] is None
    denied = normalize({**data, "ampliacion": {"decision": "denegada", "dias_concedidos": 3, "dias_solicitados": None}}, letters)
    assert denied["extension"]["days"] is None


def test_outgoing_full_reference_and_other_types():
    """Referencia completa (literales a), b), c) y muchas citas) y tipos «acreditación» y «otro»."""
    import pytest
    from pydantic import ValidationError
    from sigeda import schemas as s
    from sigeda.oficios import normalize

    literals = [f"{chr(97 + n)}) Oficio N.° {n + 1:03d}-2026-CG/ADE de fecha {n + 1} de octubre de 2026, mediante el cual "
                "se solicitó información sobre el sistema de control interno" for n in range(12)]
    base = {"tipo_documento": "Oficio", "numero": "010-2026-CG/ADE", "fecha": "2026-11-02", "asunto": "Remite informe",
            "entidad_destinataria": "GRL", "destinatario_nombre": None, "destinatario_cargo": None,
            "documentos_citados": [], "ampliacion": None, "solicita_informacion": False, "plazo_dias_habiles": None,
            "puntos": [], "referencias": literals, "observaciones": ""}
    result = normalize({**base, "tipo_oficio": "otro", "tipo_oficio_otro": "Remisión de informe"}, [])
    assert result["reference"].split("\n") == literals and len(result["reference"]) > 250
    assert (result["letter_type"], result["letter_type_other"]) == ("otro", "Remisión de informe")
    assert normalize({**base, "tipo_oficio": "otro", "tipo_oficio_otro": None}, [])["letter_type_other"] == "Por precisar"
    accredit = normalize({**base, "tipo_oficio": "acreditacion", "tipo_oficio_otro": "x"}, [])
    assert (accredit["letter_type"], accredit["letter_type_other"]) == ("acreditacion", None)

    form = {"entity": "GRL", "subject": "Remite informe", "reference": result["reference"]}
    with pytest.raises(ValidationError, match="qué tipo de oficio"):
        s.OutgoingAccept(**form, letter_type="otro")
    accepted = s.OutgoingAccept(**form, letter_type="otro", letter_type_other="Remisión de informe")
    assert accepted.reference == result["reference"]
    assert s.OutgoingAccept(**form, letter_type="acreditacion", letter_type_other="x").letter_type_other is None


def test_outgoing_pdf_source(tmp_path, monkeypatch):
    """PDF con texto: "texto". Escaneado sin Tesseract: "imagen" (se envía a la IA como PDF)."""
    import pymupdf
    from sigeda import extraction, oficios

    digital = tmp_path / "digital.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 80), "OFICIO N.° 001-2026-CG/ADE Solicito remitir la información siguiente")
        pdf.save(digital)
    scanned = tmp_path / "escaneado.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().draw_rect(pymupdf.Rect(50, 50, 300, 300), fill=(0.2, 0.2, 0.2))
        pdf.save(scanned)
    monkeypatch.setattr(oficios, "ocr_page", lambda page: None)
    assert oficios.read_pdf(digital)[1] == "texto"
    assert oficios.read_pdf(scanned)[1] == "imagen"
    monkeypatch.setattr(oficios, "ocr_page", lambda page: "OFICIO N.° 002-2026-CG/ADE reconocido por Tesseract en el servidor")
    pages, source = oficios.read_pdf(scanned)
    assert source == "ocr" and "Tesseract" in pages[0]
    # Escaneo con sello de firma digital (mesa de partes): el poco texto digital no evita el OCR y se conserva
    stamped = tmp_path / "sellado.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
        image.clear_with(200)
        page.insert_image(page.rect, pixmap=image)
        page.insert_text((60, 780), "Firmado digitalmente por MESA DE PARTES VIRTUAL Motivo: Documento Recibido Fecha: 18-08-2026")
        pdf.save(stamped)
    pages, source = oficios.read_pdf(stamped)
    assert source == "ocr" and pages[0].startswith("OFICIO N.° 002") and "MESA DE PARTES" in pages[0]
    assert not extraction.scanned_page(pymupdf.open(digital)[0], "texto")  # sin imagen: es digital
    monkeypatch.setenv("TESSERACT_CMD", "C:/no/existe/tesseract.exe")
    assert extraction.tesseract_command() == "C:/no/existe/tesseract.exe"


def test_incoming_proposal_normalization():
    """Lo recibido: relaciones coherentes con el origen, ampliación pedida, recepción y anexos mencionados."""
    from types import SimpleNamespace
    from sigeda.respuestas import normalize

    letters = [SimpleNamespace(id="a1", paper_code="C1.1.1", number="001-2026-CG/OCE-AD-SCI-GRL", direction="emitida"),
               SimpleNamespace(id="a2", paper_code="C1.1.2", number="004-2026-CG/OCE-AD-SCI-GRL", direction="emitida"),
               SimpleNamespace(id="b1", paper_code="C2.1.1", number="368-2026-GRL/GGR", direction="recibida")]
    data = {
        "tipo_documento": "Oficio", "numero": "783-2026-GRL/GRI/DRTC-D", "fecha": "2026-11-20", "asunto": "Remite información",
        "entidad_remitente": "Gobierno Regional de Lima", "dependencia_remitente": "Dirección Regional de Transportes",
        "documentos_citados": [
            {"codigo": None, "numero": "Oficio N.° 001-2026-CG/OCE-AD-SCI-GRL", "relacion": "responde"},
            {"codigo": "C1.1.2", "numero": "004-2026-CG/OCE-AD-SCI-GRL", "relacion": "solicita_ampliacion"},
            {"codigo": None, "numero": "368-2026-GRL/GGR", "relacion": "responde"},  # es de la entidad: complementa
            {"codigo": None, "numero": "Informe N.° 12-2026-GRL/SGA", "relacion": "antecedente"}],
        "ampliacion_solicitada": {"dias_solicitados": 10}, "fecha_recepcion": "2026-11-21",
        "medio_recepcion": "Casilla Electrónica - CGR", "codigos_sgd": ["4476435", ""], "puntos_atendidos": ["1", "3"],
        "responde_todo": False, "anexos_mencionados": ["Plan operativo 2026", "Actas"], "referencias": ["Oficio N.° 001"],
        "observaciones": "",
    }
    result = normalize(data, letters)
    assert [(r["letter_id"], r["kind"]) for r in result["related"]] == [
        ("a1", "responde"), ("a2", "solicita_ampliacion"), ("b1", "complementa"), (None, "referencia")]
    assert result["extension_request"] == {"days": 10} and "Informe N.° 12-2026-GRL/SGA" in result["notes"]
    assert (result["received"], result["channel"], result["sgd_codes"]) == ("2026-11-21", "Casilla Electrónica - CGR", ["4476435"])
    assert result["completeness"] == "parcial" and result["listed_attachments"] == ["Plan operativo 2026", "Actas"]
    assert result["unit"] == "Dirección Regional de Transportes" and result["answered_points"] == ["1", "3"]
    # Correo impreso sin número, medio desconocido y ampliación sin oficio identificado
    mail = normalize({**data, "tipo_documento": "Correo", "numero": None, "medio_recepcion": "Fax", "fecha_recepcion": "21/11/2026",
                      "documentos_citados": [], "ampliacion_solicitada": {"dias_solicitados": None}, "responde_todo": True}, letters)
    assert (mail["kind"], mail["number"], mail["channel"], mail["received"]) == ("Correo", None, None, None)
    assert mail["extension_request"] == {"days": None} and "Pide ampliación" in mail["notes"] and mail["completeness"] == "completa"


def test_reading_parts_split(tmp_path, monkeypatch):
    """Un PDF que supera el límite se divide en partes por páginas, todas bajo el límite; el original no cambia."""
    import hashlib
    import os
    import pymupdf
    from sigeda import partes

    source = tmp_path / "expediente.pdf"
    with pymupdf.open() as pdf:
        for number in range(12):
            page = pdf.new_page()
            page.insert_text((60, 60), f"Valorización página {number + 1}")
            noise = pymupdf.Pixmap(pymupdf.csRGB, 220, 220, os.urandom(220 * 220 * 3), False)  # aleatoria: no se comprime
            page.insert_image(pymupdf.Rect(60, 80, 500, 520), pixmap=noise)
        pdf.save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    limit = source.stat().st_size // 3
    monkeypatch.setattr(partes, "PART_LIMIT", limit)
    monkeypatch.setattr(partes, "TARGET", int(limit * 0.85))

    data = partes.split(source, tmp_path / "partes")
    assert data["pages"] == 12 and len(data["parts"]) >= 3 and not data["oversized"]
    assert data["parts"][0]["first"] == 1 and data["parts"][-1]["last"] == 12
    for previous, current in zip(data["parts"], data["parts"][1:]):
        assert current["first"] == previous["last"] + 1  # rangos continuos, sin saltos ni repeticiones
    for part in data["parts"]:
        path = tmp_path / "partes" / part["file"]
        assert path.stat().st_size <= limit
        with pymupdf.open(path) as piece:
            assert len(piece) == part["last"] - part["first"] + 1
            assert f"página {part['first']}" in piece[0].get_text()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    assert partes.part_name("C2.3.5 - Informe.pdf", data["parts"][0], 3).startswith("C2.3.5 - Informe_parte-1-de-3_pags-1-")


def test_reiteration_pairing_proposal():
    """Emparejamiento propuesto de un reiterativo: lo que dice la IA, lo que menciona el texto o el mismo numeral."""
    from sigeda.cadena import propose

    original = [{"id": f"p{n}", "numeral": str(n)} for n in range(1, 25)] + [{"id": "pb", "numeral": "b)"}]
    assert propose("1", "En el punto 22 no se consideró la información de 2024.", original) == "p22"
    assert propose("1", "Se reitera el numeral N.° 3 del oficio de la referencia.", original) == "p3"
    assert propose("2", "Remitir lo pedido en el literal b) completo.", original) == "pb"
    assert propose("4", "Remitir el POI 2026 aprobado.", original) == "p4"            # misma numeración
    assert propose("1", "Remitir el POI.", original, hint="7") == "p7"                 # numeral indicado por la IA
    assert propose("99", "Remitir el POI.", original) is None


def test_pending_extension_and_late_days():
    """Pedido de ampliación sin respuesta y días hábiles de atraso (sin fines de semana ni feriados)."""
    from datetime import datetime

    from sigeda.workflow import late_business_days, pending_extension

    t = lambda hour: datetime(2026, 11, 9, hour)  # noqa: E731
    asked = {"decision": "solicitada", "created": t(10)}
    assert pending_extension([asked]) == asked
    assert pending_extension([asked, {"decision": "denegada", "created": t(11)}]) is None
    assert pending_extension([{"decision": "concedida", "created": t(9)}, asked]) == asked  # segunda ampliación pedida
    assert pending_extension([]) is None
    due = date(2026, 11, 6)  # viernes
    assert late_business_days(due, date(2026, 11, 6), set()) == 0
    assert late_business_days(due, date(2026, 11, 9), set()) == 1      # el fin de semana no cuenta
    assert late_business_days(due, date(2026, 11, 11), {"2026-11-10"}) == 2  # lunes 9 y miércoles 11
    assert late_business_days(None, date(2026, 11, 11), set()) == 0


def test_ai_costs_prices_and_bcrp_rates():
    from datetime import date
    from decimal import Decimal
    from sigeda.costos import cost_of, parse_rates, price_of

    assert price_of("claude-opus-5-5") == (4.0, 20.0) and price_of("claude-haiku-5-5-20261001") == (0.10, 0.50)
    assert price_of("claude-haiku-5-50") is None and cost_of("otro-modelo", 10, 10) is None
    assert cost_of("claude-opus-5-5", 1000, 500) == 0.014
    # Memoria temporal: guardar cuesta 1.25 veces la entrada; releer con Opus, el 5 %
    assert cost_of("claude-opus-5-5", 1_000_000, 0, cache_write=1_000_000) == 5.0
    assert cost_of("claude-opus-5-5", 1_000_000, 0, cache_read=1_000_000) == 0.2
    payload = {"periods": [{"name": "11.Dic.26", "values": ["3.471"]}, {"name": "08.Dic.26", "values": ["n.d."]},
                           {"name": "02.Set.26", "values": ["3.512"]}, {"name": "05.Ene.27", "values": ["99"]}]}
    assert parse_rates(payload) == [(date(2026, 12, 11), Decimal("3.471")), (date(2026, 9, 2), Decimal("3.512"))]
    assert parse_rates(None) == [] and parse_rates({"periods": [{"name": "x"}]}) == []


def test_annex_own_data():
    """Datos propios del anexo leídos por la IA: lo desconocido queda vacío y no borra lo registrado."""
    from types import SimpleNamespace
    from sigeda.anexos import UNKNOWN_KIND, apply_reading

    empty = dict(kind=None, doc_number=None, doc_date=None, issuer=None, period=None, description=None)
    plan = SimpleNamespace(origin="carga", **empty)
    apply_reading(plan, {"tipo_documento": "Plan", "numero": "", "fecha": "2016-05-30", "emisor": "Gerencia", "periodo": "2016-2021",
                         "descripcion": "Objetivos y metas"})
    assert (plan.kind, plan.doc_number, plan.doc_date, plan.period) == ("Plan", None, date(2016, 5, 30), "2016-2021")
    apply_reading(plan, {"tipo_documento": "", "fecha": "mayo de 2016", "periodo": "", "descripcion": ""})
    assert plan.kind == "Plan" and plan.doc_date == date(2016, 5, 30) and plan.description == "Objetivos y metas"
    unknown = SimpleNamespace(origin="carga", **empty)
    apply_reading(unknown, {"tipo_documento": ""})
    assert unknown.kind == UNKNOWN_KIND


def test_index_consideration():
    from sigeda.expediente import consideration

    assert consideration("recibida", False, "C2.1.1.1", ["DIRECTA"], True) == "NO: copia idéntica de C2.1.1.1"
    assert consideration("recibida", False, None, ["REFERENCIAL", "PARCIAL"], True).startswith("SÍ")
    assert consideration("recibida", False, None, ["REFERENCIAL"], True).startswith("COMPLEMENTARIO")
    assert consideration("recibida", False, None, [], False) == "REVISAR: sin punto ni descripción"
    assert consideration("recibida", True, None, [], True).startswith("CONTEXTO")
    assert consideration(None, False, None, [], True).startswith("SEGÚN LA PREGUNTA")


def test_question_empty_answer_is_retried(monkeypatch):
    from types import SimpleNamespace

    from sigeda import preguntas

    empty = {"interpretacion": "x", "puntos": [], "documentos": [], "vacios": [], "complejidad": {"nivel": "alta", "motivo": "x"}}
    useful = {**empty, "vacios": [{"aspecto": "Designación", "que_pedir": "La resolución"}]}
    answers = [empty, useful]
    monkeypatch.setattr(preguntas, "ask", lambda *args, **kwargs: (answers.pop(0), {"cost_usd": 0.1}))
    ctx = SimpleNamespace(audit_id="a", user_id="u")
    question = SimpleNamespace(number=1, text="¿Se designó?", hints="")
    index = SimpleNamespace(text="", points={}, documents={})
    result, usage = preguntas.analyze(ctx, question, index, "modelo")
    assert len(result["gaps"]) == 1 and usage["cost_usd"] == 0.2 and not answers
    answers.extend([empty, empty])
    with pytest.raises(preguntas.AnalysisError):
        preguntas.analyze(ctx, question, index, "modelo")
