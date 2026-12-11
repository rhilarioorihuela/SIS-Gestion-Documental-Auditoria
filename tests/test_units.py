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
    assert deadline(request, requested, date(2026, 10, 15)) == (date(2026, 10, 19), "vigente")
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
