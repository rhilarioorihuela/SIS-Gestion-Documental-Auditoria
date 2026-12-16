from datetime import date, timedelta
from io import BytesIO
import json
import os
import shutil
import time
import zipfile
from uuid import uuid4

import httpx
from openpyxl import load_workbook
import pytest

from generate import generate
from sigeda.workflow import business_due


def test_business_days():
    friday = date(2026, 10, 9)
    assert business_due(friday, 1, ["2026-10-12"]) == date(2026, 10, 13)
    assert business_due(friday, 5, ["2026-10-12"]) == date(2026, 10, 19)
    assert business_due(None, 5, []) is None


class API:
    def __repr__(self):
        return "<cliente SIGEDA de prueba>"

    def __init__(self, client, email):
        self.client = client
        login = self.call("POST", "/auth/login", json={"email": email, "password": "SigedaDemo2026!"})
        self.token = login["token"]

    def call(self, method, path, status=200, raw=False, **options):
        headers = {"Authorization": f"Bearer {self.token}"} if hasattr(self, "token") else {}
        response = self.client.request(method, path, headers=headers, **options)
        if response.status_code != status:
            pytest.fail(f"{method} {path}: HTTP {response.status_code} (esperado {status})", pytrace=False)
        return response.content if raw else response.json()


@pytest.fixture(scope="module")
def context(tmp_path_factory):
    url = os.environ.get("SIGEDA_TEST_URL")
    if not url:
        pytest.skip("Defina SIGEDA_TEST_URL para ejecutar contra Docker Compose.")
    files = tmp_path_factory.mktemp("sinteticos")
    generate(files)
    with httpx.Client(base_url=f"{url.rstrip('/')}/api/v1", timeout=25, trust_env=False) as client:
        chief = API(client, "jefe@sigeda.demo")
        other = API(client, "integrante@sigeda.demo")
        assert chief.call("GET", "/health")["status"] == "ok"
        audit = chief.call("POST", "/audits", 201, json={
            "name": "Prueba automatizada", "entity": "Entidad ficticia", "period": "2026", "commission": commission(chief),
        })
        yield chief, other, f"/audits/{audit['id']}", files


def person(chief, name="Integrante de Prueba"):
    code = f"QA-{uuid4().hex[:8]}"
    created = chief.call("POST", "/admin/users", 201, json={
        "email": f"{code.lower()}@entidad.test", "name": name, "cgr_code": code, "career": "Ingeniería",
        "phone": "999 888 777",
    })
    return created["user"]["id"]


def commission(chief, members=None):
    people = {entry["email"]: entry["id"] for entry in chief.call("GET", "/people")}
    return {"supervisor_id": people["supervisor@sigeda.demo"], "chief_id": people["jefe@sigeda.demo"],
            "member_ids": members or [person(chief)]}


def test_isolation(context):
    user, other, base, _ = context
    assert any(base.endswith(item["id"]) for item in user.call("GET", "/audits"))
    assert not any(base.endswith(item["id"]) for item in other.call("GET", "/audits"))
    for path in ("/dashboard", "/documents", "/matrix", "/jobs", "/exports/matriz", "/imports"):
        other.call("GET", f"{base}{path}", 404)
    other.call("POST", f"{base}/search", 404, json={"query": "prueba"})


def test_imports(context):
    user, _, base, files = context
    for kind, name in (("correspondencia", "correspondencia-sintetica.xlsx"), ("indice", "indice-sintetico.xlsx")):
        def upload():
            with (files / name).open("rb") as source:
                return user.call("POST", f"{base}/imports/{kind}", 201, files={"file": (name, source)})
        first, repeat = upload(), upload()
        assert first["id"] == repeat["id"] and repeat["reused"]
        preview = user.call("GET", f"{base}/imports/{first['id']}")
        if kind == "indice":
            assert preview["counts"]["incidencias"] == 1
            relation = next(row for row in preview["rows"] if row["values"].get("ID_RELACION") == "REL-DEMO-001")
            assert relation["proposed"]["alcance"] == "oficio"
        else:
            assert preview["counts"]["incidencias"] == 0 and preview["counts"]["advertencias"] >= 1
            assert preview["rows"][0]["proposed"]["recepcion"] == "2026-10-14"
            assert preview["rows"][1]["values"]["B"] is None
            assert preview["rows"][1]["proposed"]["contexto"]["oficio_enviado"] == "015-2026-DEMO"
            amended = user.call("PUT", f"{base}/imports/{first['id']}/rows/{preview['rows'][0]['id']}", json={
                "received": "2026-10-15", "channel": "SGD virtual", "sgd_codes": ["SGD-REVISADO-2026"],
            })
            assert amended["values"] == preview["rows"][0]["values"]
            assert amended["proposed"]["recepcion"] == "2026-10-15"
        confirmed = user.call("POST", f"{base}/imports/{first['id']}/confirm")
        assert confirmed["counts"]["confirmado"]
        assert user.call("POST", f"{base}/imports/{first['id']}/confirm")["counts"] == confirmed["counts"]
        counts = confirmed["counts"]
        if kind == "correspondencia":
            assert counts["comunicaciones_creadas"] == 4 and counts["vinculos_creados"] == 2
            assert counts["requerimientos_creados"] == 2
            letters = user.call("GET", f"{base}/correspondence?direction=recibida")
            receipt = next(letter["receipts"][0] for letter in letters if letter["paper_code"] == "C2.1.1")
            assert receipt["received"] == "2026-10-15" and receipt["sgd_codes"] == ["SGD-REVISADO-2026"]
            dues = {r["letter"]["paper_code"]: r["due"] for r in user.call("GET", f"{base}/requests")}
            assert dues == {"C1.1.1": "2026-10-16", "C1.1.2": None}
        else:
            assert counts["oficios_conciliados"] == 1 and counts["numerales"] == 2
            assert counts["documentos"] == 3 and counts["documentos_bytes_compartidos"] == 1
            assert counts["relaciones"] == 2 and counts["relaciones_pendientes_clasificacion"] == 1
            requests = user.call("GET", f"{base}/requests")
            assert [r["legacy_code"] for r in requests if r["letter"]["paper_code"] == "C1.1.1"] == ["REQ-DEMO-001"]
            matrix = user.call("GET", f"{base}/matrix")
            imported = {row["numeral"]: row for row in matrix if row["request_code"] == "REQ-DEMO-001"}
            assert imported["P01"]["imported_count"] == 1 and imported["P02"]["legacy_status"] == "SIN-RESPUESTA"
            book = load_workbook(BytesIO(user.call("GET", f"{base}/exports/indice", raw=True)), read_only=True)
            assert book.sheetnames == ["LEEME", "CORRESPONDENCIA", "PUNTOS", "DOCUMENTOS", "RELACIONES", "REGISTRO_TECNICO"]
    # Una versión modificada del índice solo incorpora códigos nuevos.
    changed = files / "indice-v2.xlsx"
    book = load_workbook(files / "indice-sintetico.xlsx")
    book["PROCESAMIENTOS"].append(["PRC-DEMO-002", "2026-10-20 09:00:00"])
    book.save(changed)
    with changed.open("rb") as source:
        batch = user.call("POST", f"{base}/imports/indice", 201, files={"file": ("indice-v2.xlsx", source)})
    again = user.call("POST", f"{base}/imports/{batch['id']}/confirm")["counts"]
    assert again["procesamientos"] == 1 and "documentos" not in again and again["codigos_existentes"] >= 9


def test_accounts(context):
    chief, other, _, _ = context
    client = chief.client
    other.call("POST", "/audits", 403, json={"name": "No", "entity": "No", "period": "2026", "commission": commission(chief)})
    other.call("GET", "/admin/users", 403)
    email = f"qa-{uuid4().hex[:8]}@entidad.test"
    created = chief.call("POST", "/admin/users", 201, json={"email": email, "name": "Cuenta de Prueba"})
    temporary = created["temporary_password"]
    assert temporary and "password_hash" not in created["user"]
    login = client.post("/auth/login", json={"email": email, "password": temporary}).json()
    headers = {"Authorization": f"Bearer {login['token']}"}
    assert client.get("/audits", headers=headers).status_code == 403
    assert client.get("/auth/me", headers=headers).json()["must_change_password"]
    weak = client.post("/auth/password", headers=headers, json={"current": temporary, "new": "corta"})
    assert weak.status_code == 422
    changed = client.post("/auth/password", headers=headers, json={"current": temporary, "new": "Comision-Control#2026"})
    assert changed.status_code == 200
    assert client.get("/audits", headers=headers).status_code == 401  # token anterior revocado
    fresh = {"Authorization": f"Bearer {changed.json()['token']}"}
    assert client.get("/audits", headers=fresh).json() == []
    for _ in range(5):
        assert client.post("/auth/login", json={"email": email, "password": "Incorrecta-123!"}).status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": "Comision-Control#2026"}).status_code == 423
    user_id = created["user"]["id"]
    chief.call("PUT", f"/admin/users/{user_id}", json={"name": "Cuenta de Prueba", "is_admin": False, "active": False})
    assert client.get("/audits", headers=fresh).status_code == 401
    reset = chief.call("POST", f"/admin/users/{user_id}/reset-password")
    assert reset["temporary_password"] and reset["user"]["must_change_password"]
    events = chief.call("GET", "/admin/security-events")
    assert any(event["event"] == "cuenta_bloqueada" and event["email"] == email for event in events)


def test_vertical_documentary_workflow(context):
    user, other, base, files = context
    user.call("PUT", f"{base}/settings/calendar", json={"holidays": ["2026-10-12"]})
    def request(number):
        record = user.call("POST", f"{base}/requests", 201, json={
            "letter": {"number": number, "issued": "2026-10-08", "entity": "Entidad ficticia", "subject": "Evidencia sintética"},
        })
        assert record["due"] is None
        return f"{base}/requests/{record['id']}", record["id"]
    request_path, request_id = request("OF-SYN-01")
    _, second_request = request("OF-SYN-02")
    letter_id = user.call("GET", request_path)["letter"]["id"]
    extra = user.call("POST", f"{base}/correspondence/{letter_id}/requests", 201, json={
        "business_days": 7, "explicit_due": "2026-11-10",
    })
    assert extra["id"] != request_id and extra["due"] is None
    parent = None
    ids = []
    for index in range(1, 32):
        record = user.call("POST", f"{request_path}/items", 201, json={
            "numeral": "1.1" if index == 2 else str(index), "text": f"Informe de supervisión {index}",
            "parent_id": parent if index == 2 else None, "requirements": ["Informe", "Anexo"],
        })
        ids.append(record["id"])
        parent = parent or record["id"]
    notified = user.call("PUT", f"{request_path}/notification", json={
        "effective": "2026-10-09", "channel": "SGD virtual", "reference": "CARGO-001",
    })
    assert notified["due"] == "2026-10-19"
    user.call("POST", f"{request_path}/extensions", 201, json={"reference": "SOL-1", "decision": "solicitada"})
    assert user.call("GET", request_path)["due"] == "2026-10-19"
    user.call("POST", f"{request_path}/extensions", 201, json={
        "reference": "AMP-1", "decision": "concedida", "effective": "2026-10-15", "granted_due": "2026-10-27",
    })
    assert user.call("GET", request_path)["due"] == "2026-10-27"
    response = user.call("POST", f"{base}/responses", 201, json={
        "letter": {"kind": "Correo", "entity": "Entidad ficticia", "subject": "Entrega parcial"},
        "receipt": {"received": "2026-10-20", "channel": "SGD virtual", "sgd_codes": ["SGD-VALIDACION-91"]},
        "request_ids": [request_id, second_request],
    })
    assert response["letter"]["number"] is None and response["letter"]["issued"] is None
    extra_receipt = user.call("POST", f"{base}/correspondence/{response['letter']['id']}/receipts", 201, json={
        "received": "2026-10-21", "channel": "Correo electrónico",
    })
    def upload(name, receipt):
        with (files / name).open("rb") as source:
            return user.call("POST", f"{base}/documents", 201, files={"file": (name, source)},
                             data={"receipt_id": receipt, "group": "03_RESPUESTAS_ENTIDAD"})
    package = upload("respuesta.zip", response["receipt"]["id"])
    def wait(job_id):
        for _ in range(40):
            job = next(job for job in user.call("GET", f"{base}/jobs") if job["id"] == job_id)
            if job["status"] not in ("pendiente", "procesando"):
                return job
            time.sleep(0.5)
        pytest.fail("El procesamiento no alcanzó un estado final.")
    job = wait(package["job"]["id"])
    assert job["status"] == "completo" or (os.environ.get("SIGEDA_SKIP_OCR") and job["status"] == "parcial"), job
    duplicate = upload("acta-digital.pdf", extra_receipt["id"])
    assert wait(duplicate["job"]["id"])["status"] == "completo"
    source_id = duplicate["document"]["id"]
    document = user.call("GET", f"{base}/documents/{source_id}")
    assert len(document["occurrences"]) == 2
    assert document["fragments"][0]["anchor"] == "Página 1"
    search = user.call("POST", f"{base}/search", json={"query": "2745678"})
    if shutil.which("tesseract") or not os.environ.get("SIGEDA_SKIP_OCR"):
        assert any(entry["fragment"] and entry["fragment"]["method"] == "ocr" for entry in search["results"])
    assert any(entry["document"]["id"] == source_id for entry in search["results"])
    for literal, anchor in (("SUPERVISIONFICTICIA", "Párrafo"), ("PLANILLASINTETICA", "Inversiones")):
        matches = user.call("POST", f"{base}/search", json={"query": literal})["results"]
        assert any(entry["fragment"] and anchor in entry["fragment"]["anchor"] for entry in matches)
    assert user.call("POST", f"{base}/search", json={"query": "SGD-VALIDACION-91"})["results"]
    for item_id in ids[:2]:
        relation = user.call("POST", f"{base}/request-items/{item_id}/evidence", 201, json={
            "document_id": source_id, "chunk_id": document["fragments"][0]["id"], "state": "confirmada",
        })
        assert relation["chunk"]["anchor"] == "Página 1"
    user.call("POST", f"{base}/request-items/{ids[0]}/assessments", 201, json={"coverage": "parcial"})
    user.call("POST", f"{base}/responses", 201, json={
        "letter": {"kind": "Correo", "entity": "Entidad ficticia", "subject": "Entrega posterior"},
        "receipt": {"channel": "Correo electrónico"}, "request_ids": [request_id],
    })
    matrix = user.call("GET", f"{base}/matrix")
    monitored = next(row for row in matrix if row["id"] == ids[0])
    assert monitored["assessment"]["stale"] and monitored["evidence_count"] == 1
    assert user.call("GET", f"{base}/dashboard")["items"] == 31 + 2
    assert user.call("GET", f"{base}/documents/{source_id}/source", raw=True).startswith(b"%PDF")
    other.call("GET", f"{base}/documents/{source_id}/source", 404)
    matrix_file = user.call("GET", f"{base}/exports/matriz", raw=True)
    assert load_workbook(BytesIO(matrix_file), read_only=True).active.max_row == 34


def test_lifecycle(context):
    chief, other, _, _ = context
    client = chief.client
    member = person(chief)
    audit = chief.call("POST", "/audits", 201, json={
        "name": "Materia tentativa", "entity": "Entidad ficticia", "period": "2024-2025",
        "commission": commission(chief, [member]),
    })
    year = str(date.today().year)
    assert audit["code"].startswith(f"ADE-{year}-") and audit["stage"] == "por_iniciar" and audit["role"] == "jefe"
    following = chief.call("POST", "/audits", 201, json={
        "name": "Otra materia", "entity": "Entidad ficticia", "period": "2025", "commission": commission(chief, [member]),
    })
    assert int(following["code"].rsplit("-", 1)[1]) == int(audit["code"].rsplit("-", 1)[1]) + 1
    base = f"/audits/{audit['id']}"
    roster = chief.call("GET", f"{base}/members")
    assert [entry["role"] for entry in roster] == ["supervisor", "jefe", "integrante"]
    assert any(entry.get("phone") == "999 888 777" for entry in roster)
    # Comisión inválida: persona repetida o sin integrantes.
    invalid = commission(chief, [member])
    chief.call("PUT", f"{base}/commission", 422, json={**invalid, "member_ids": [invalid["chief_id"]]})
    chief.call("PUT", f"{base}/commission", 422, json={**invalid, "member_ids": []})
    # Supervisión: mismas facultades que la jefatura (la reemplaza en vacaciones o licencias).
    supervisor = API(client, "supervisor@sigeda.demo")
    assert supervisor.call("GET", f"{base}/overview")["audit"]["stage"] == "por_iniciar"
    assert supervisor.call("PUT", f"{base}/settings/calendar", json={"holidays": [], "region": None})["region"] is None
    assert supervisor.call("GET", "/holidays")["can_edit"]
    other.call("GET", f"{base}/overview", 404)
    # Etapas en orden y solo hacia adelante.
    chief.call("POST", f"{base}/stage/close", 409, json={"number": "X", "approved_on": "2026-03-01"})
    chief.call("PUT", base, 422, json={"entity": "Entidad ficticia", "name": "Materia definida", "period": "2024-2025",
                                       "os_part1": "OS-1", "os_part2": "OS-2"})
    chief.call("PUT", base, json={"entity": "Entidad ficticia", "name": "Materia definida", "period": "2024-2025", "os_part1": "OS-1"})
    assert chief.call("POST", f"{base}/stage/start")["audit"]["stage"] == "planeamiento"
    chief.call("POST", f"{base}/stage/start", 409)
    chief.call("POST", f"{base}/stage/close", 422, json={"approved_on": "2026-03-01"})
    chief.call("POST", f"{base}/stage/close", 422, json={"number": "EP-01", "approved_on": "2026-03-01"})
    second = person(chief, "Integrante Parte Dos")
    view = chief.call("POST", f"{base}/stage/close", json={
        "number": "EP-01", "approved_on": "2026-03-01", "commission": commission(chief, [member, second]),
    })
    assert view["audit"]["stage"] == "planificacion" and view["audit"]["part"] == 2
    assert {entry["part"] for entry in view["commission"]} == {1, 2}
    assert len([entry for entry in view["commission"] if entry["part"] == 2]) == 4
    estudio = next(stage for stage in view["stages"] if stage["id"] == "planeamiento")
    assert estudio["status"] == "completada" and estudio["milestone"]["number"] == "EP-01"
    chief.call("PUT", f"{base}/milestones/planeamiento", 422, json={"notified_on": "2026-02-01"})
    chief.call("PUT", f"{base}/milestones/planeamiento", json={"notified_on": "2026-03-03"})
    for stage, number in (("planificacion", "PLAN-01"), ("ejecucion", None), ("elaboracion_informe", "INF-01")):
        payload = {"approved_on": "2026-06-01"} | ({"number": number} if number else {})
        view = chief.call("POST", f"{base}/stage/close", json=payload)
    assert view["audit"]["stage"] == "concluida"
    chief.call("POST", f"{base}/stage/close", 409, json={"number": "X", "approved_on": "2026-07-01"})
    chief.call("POST", f"{base}/correspondence", 201, json={
        "kind": "Oficio", "entity": "Entidad ficticia", "subject": "Absolución de consulta posterior al informe",
    })


def test_paper_codes(context):
    chief, _, _, _ = context
    audit = chief.call("POST", "/audits", 201, json={
        "name": "Códigos C", "entity": "Entidad ficticia", "period": "2025", "commission": commission(chief),
    })
    base = f"/audits/{audit['id']}"
    letter = {"kind": "Oficio", "entity": "Entidad ficticia", "subject": "Solicitud de información"}

    def emitted(number):
        return chief.call("POST", f"{base}/correspondence", 201, json={**letter, "number": number})

    first, second = emitted("001-2026-EP"), emitted("002-2026-EP")
    assert (first["paper_code"], second["paper_code"]) == ("C1.1.1", "C1.1.2")
    # Un registro anulado libera su código y el siguiente documento lo ocupa.
    chief.call("POST", f"{base}/correspondence/{first['id']}/annul", 422, json={"reason": "x"})
    annulled = chief.call("POST", f"{base}/correspondence/{first['id']}/annul", json={"reason": "Registrado por error"})
    assert annulled["paper_code"] is None and annulled["annulled_code"] == "C1.1.1"
    assert emitted("003-2026-EP")["paper_code"] == "C1.1.1"
    assert emitted("004-2026-EP")["paper_code"] == "C1.1.3"
    request = chief.call("POST", f"{base}/requests", 201, json={"letter": {**letter, "number": "005-2026-EP"}, "business_days": 5})
    assert request["letter"]["paper_code"] == "C1.1.4"
    # Archivos de la comunicación: cuarto nivel.
    for expected in ("C1.1.2.1", "C1.1.2.2"):
        upload = chief.call("POST", f"{base}/documents", 201, data={"group": "02_REQUERIMIENTOS_INFORMACION", "letter_id": second["id"]},
                            files={"file": (f"{expected}.txt", f"cargo {expected} {uuid4()}".encode(), "text/plain")})
        occurrence = next(entry for entry in chief.call("GET", f"{base}/documents/{upload['document']['id']}")["occurrences"])
        assert occurrence["paper_code"] == expected
    listed = chief.call("GET", f"{base}/correspondence?direction=emitida&order=codigo")
    assert [entry["paper_code"] for entry in listed] == ["C1.1.1", "C1.1.2", "C1.1.3", "C1.1.4"]
    assert [entry["paper_code"] for entry in listed[1]["files"]] == ["C1.1.2.1", "C1.1.2.2"]
    assert [entry["annulled_code"] for entry in chief.call("GET", f"{base}/correspondence?annulled=true")] == ["C1.1.1"]
    # Pasar a la Parte 2: lo emitido es C1.2.n y la respuesta tardía a un oficio de la Parte 1 sigue en C2.1.n.
    chief.call("POST", f"{base}/stage/start")
    chief.call("POST", f"{base}/stage/close", json={"number": "EP-9", "approved_on": "2026-04-01", "commission": commission(chief)})
    assert emitted("001-2026-ADE")["paper_code"] == "C1.2.1"
    late = chief.call("POST", f"{base}/responses", 201, json={
        "letter": {**letter, "subject": "Respuesta tardía"}, "receipt": {"channel": "Mesa de partes"}, "request_ids": [request["id"]],
    })
    fresh = chief.call("POST", f"{base}/responses", 201, json={
        "letter": {**letter, "subject": "Información espontánea"}, "receipt": {"channel": "Correo electrónico"},
    })
    assert (late["letter"]["paper_code"], fresh["letter"]["paper_code"]) == ("C2.1.1", "C2.2.1")
    summary = API(chief.client, "supervisor@sigeda.demo").call("GET", f"{base}/overview")["summary"]
    assert summary["parts"]["1"] == {"emitida": 4, "recibida": 1, "anulada": 1}
    assert summary["parts"]["2"] == {"emitida": 1, "recibida": 1, "anulada": 0}
    assert [(entry["paper_code"], entry["response"]) for entry in summary["requests"]] == [("C1.1.4", "parcial")]
    # Expediente organizado por código C con su índice para consulta asistida.
    archive = zipfile.ZipFile(BytesIO(chief.call("GET", f"{base}/exports/expediente", raw=True)))
    names = archive.namelist()
    folder = "C1_EMITIDOS/PARTE_1_ESTUDIO_PREVIO/C1.1.2 - Oficio 002-2026-EP"
    assert {"INDICE_DOCUMENTAL.xlsx", "LEEME.txt", f"{folder}/C1.1.2.1 - C1.1.2.1.txt", f"{folder}/C1.1.2.2 - C1.1.2.2.txt"} <= set(names)
    index = load_workbook(BytesIO(archive.read("INDICE_DOCUMENTAL.xlsx")), read_only=True)
    rows = list(index["REGISTRO_TECNICO"].iter_rows(min_row=2, values_only=True))
    assert any(row[0] == "C1.1.2.1" and row[1] == f"{folder}/C1.1.2.1 - C1.1.2.1.txt" for row in rows)
    codes = [row[0] for row in index["CORRESPONDENCIA"].iter_rows(min_row=2, values_only=True)]
    assert codes == ["C1.1.1", "C1.1.2", "C1.1.3", "C1.1.4", "C1.2.1", "C2.1.1", "C2.2.1"]
    points = list(index["PUNTOS"].iter_rows(min_row=2, values_only=True))
    assert [(row[0], row[1]) for row in points] == [("C1.1.4", "C1.1.4")]  # oficio sin puntos registrados


def test_document_index(context):
    """Índice documental: cada archivo con sus propios datos, los puntos que atiende y si conviene considerarlo."""
    user, _, base, _ = context

    def incoming(number, names, related, received):
        draft = user.call("POST", f"{base}/incoming-drafts", 201, files={
            "file": (f"{number}.pdf", synthetic_pdf(f"{number} {uuid4().hex}"), "application/pdf")})
        annexes = [user.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 201,
                             files={"file": (name, content, "text/plain")}, data={"path": f"Carpeta A/{name}"})
                   for name, content in names]
        return user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 201, json={
            "entity": "Entidad ficticia", "subject": "Remite información", "issued": "2026-11-04", "received": received,
            "channel": "Correo electrónico", "related": [{"letter_id": letter, "kind": "responde"} for letter in related],
            "attachments": [entry["document_id"] for entry in annexes]})["letter"]

    def outgoing(points, related=()):
        draft = user.call("POST", f"{base}/letter-drafts", 201, files={
            "file": ("pedido.pdf", synthetic_pdf(f"pedido {uuid4().hex}"), "application/pdf")})
        return user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json={
            "entity": "Entidad ficticia", "subject": "Pedido", "number": f"{uuid4().hex[:8]}-2026", "issued": "2026-11-02",
            "letter_type": "requerimiento", "requests_info": True, "business_days": 5, "notified": "2026-11-02",
            "channel": "SGD virtual", "related": list(related), "points": points})

    asked = outgoing([{"numeral": "1", "text": "Remitir el POI 2026."}, {"numeral": "2", "text": "Remitir el PEI vigente."}])
    oficio, pedido = asked["letter"]["paper_code"], asked["letter"]["id"]
    shared = uuid4().bytes
    first = incoming("carta-1", [("poi.txt", shared), ("suelto.txt", uuid4().bytes), ("rechazado.txt", uuid4().bytes)],
                     [pedido], "2026-11-12")
    second = incoming("carta-2", [("poi otra vez.txt", shared)], [pedido], "2026-11-05")
    relations = f"{base}/correspondence/{first['id']}/annexes"
    items = [item["id"] for item in user.call("GET", f"{base}/requests/{asked['request_id']}")["items"]]
    files = {entry["paper_code"]: entry["document_id"] for entry in user.call("GET", relations)["files"]}
    one, two = first["paper_code"], second["paper_code"]
    user.call("POST", f"{relations}/{files[f'{one}.1']}/relations", 201, json={
        "request_id": asked["request_id"], "item_id": items[0], "relation_type": "PARCIAL", "justification": "Trae el POI."})
    bad = user.call("POST", f"{relations}/{files[f'{one}.3']}/relations", 201, json={
        "request_id": asked["request_id"], "item_id": items[1], "relation_type": "DIRECTA"})
    user.call("POST", f"{relations}/review", json={"ids": [bad["id"]], "state": "rechazada"})

    book = load_workbook(BytesIO(user.call("GET", f"{base}/exports/indice", raw=True)), read_only=True)
    table = lambda name: [dict(zip(rows[0], row)) for rows in [list(book[name].iter_rows(values_only=True))] for row in rows[1:]]
    documents = {row["ID_DOCUMENTO"]: row for row in table("DOCUMENTOS")}
    poi = documents[f"{one}.1"]
    # El anexo no hereda la fecha, el tipo, el emisor ni el asunto del oficio de remisión; el principal sí los tiene
    assert [poi[key] for key in ("TIPO_DOCUMENTO", "FECHA_DOCUMENTO", "EMISOR")] == [None] * 3
    assert poi["DESCRIPCION"] == "FALTA DESCRIPCIÓN" and poi["CARPETA_ORIGINAL"] == "Carpeta A" and poi["OFICIO_DE_REMISION"] == one
    assert documents[one]["FECHA_DOCUMENTO"] == "2026-11-04" and documents[one]["DESCRIPCION"] == "Remite información"
    assert poi["ATIENDE_PUNTOS"] == f"{oficio}#1 (PARCIAL, CONFIRMADA)" and poi["CONSIDERAR_EN_ANALISIS"].startswith("SÍ")
    # La copia idéntica muestra los mismos puntos y remite a su original; la relación rechazada no cuenta
    copy = documents[f"{two}.1"]
    assert copy["COPIA_DE"] == f"{one}.1" and copy["ATIENDE_PUNTOS"] == poi["ATIENDE_PUNTOS"]
    assert copy["CONSIDERAR_EN_ANALISIS"] == f"NO: copia idéntica de {one}.1"
    assert documents[f"{one}.3"]["ATIENDE_PUNTOS"] is None and documents[f"{one}.2"]["CONSIDERAR_EN_ANALISIS"].startswith("REVISAR")
    linked = [row for row in table("RELACIONES") if row["ID_PUNTO"].startswith(f"{oficio}#")]
    assert [(row["ID_PUNTO"], row["ID_DOCUMENTO"], row["COMENTARIO"], row["PROPUESTA_POR"]) for row in linked] == [
        (f"{oficio}#1", f"{one}.1", "Trae el POI.", "Auditor")]
    points = {row["ID_PUNTO"]: row for row in table("PUNTOS")}
    assert points[f"{oficio}#1"]["ARCHIVOS_RELACIONADOS"] == f"{one}.1 (PARCIAL, CONFIRMADA)"
    assert points[f"{oficio}#1"]["ESTADO_DE_LO_RECIBIDO"] == "CON DOCUMENTOS CONFIRMADOS"
    assert points[f"{oficio}#2"]["ESTADO_DE_LO_RECIBIDO"] == "SIN DOCUMENTOS"
    assert points[f"{oficio}#1"]["ARCHIVOS_DEL_PEDIDO_SIN_RELACIONAR"] == 4  # dos cartas y dos anexos; la copia no cuenta
    letters = {row["CODIGO"]: row for row in table("CORRESPONDENCIA")}
    assert letters[oficio]["VENCE"] == "2026-11-09" and letters[oficio]["FECHA_NOTIFICACION"] == "2026-11-02"
    assert letters[one]["DIAS_HABILES_FUERA_DE_PLAZO"] == f"3 (respecto de {oficio})"
    assert letters[two]["DIAS_HABILES_FUERA_DE_PLAZO"] is None and letters[two]["FECHA_RECEPCION"] == "2026-11-05"
    technical = {row["ID_DOCUMENTO"]: row for row in table("REGISTRO_TECNICO")}
    assert set(technical) == set(documents) and len(technical[f"{one}.1"]["HUELLA_SHA256"]) == 64


def test_holidays(context):
    """Feriados compartidos: nacionales, días no laborables y regionales recalculan los vencimientos."""
    user, other, base, _ = context
    listing_ = user.call("GET", "/holidays?year=2026")
    assert listing_["can_edit"] and "Ica" in listing_["regions"]
    assert any(entry["day"] == "2026-07-28" and entry["region"] is None for entry in listing_["items"])
    for entry in listing_["items"]:  # Restos de una ejecución anterior.
        if entry["name"].startswith("QA "):
            user.call("DELETE", f"/holidays/{entry['id']}")
    if not other.call("GET", "/holidays")["can_edit"]:
        other.call("POST", "/holidays", 403, json={"day": "2026-11-04", "name": "QA sin permiso"})

    record = user.call("POST", f"{base}/requests", 201, json={
        "letter": {"number": "OF-FERIADOS-01", "issued": "2026-10-30", "entity": "Entidad ficticia", "subject": "Plazos"},
    })
    path = f"{base}/requests/{record['id']}"
    user.call("PUT", f"{base}/settings/calendar", json={"holidays": ["2026-10-12"], "region": None})
    notified = user.call("PUT", f"{path}/notification", json={"effective": "2026-11-02", "channel": "SGD virtual"})
    assert notified["due"] == "2026-11-09"  # Del martes 3 al lunes 9: cinco días hábiles.

    national = user.call("POST", "/holidays", 201, json={
        "day": "2026-11-04", "name": "QA día no laborable", "kind": "no_laborable"})
    user.call("POST", "/holidays", 409, json={"day": "2026-11-04", "name": "QA duplicado"})
    assert user.call("GET", path)["due"] == "2026-11-10"

    regional = user.call("POST", "/holidays", 201, json={"day": "2026-11-05", "name": "QA feriado de Ica", "region": "Ica"})
    other_region = user.call("POST", "/holidays", 201, json={"day": "2026-11-06", "name": "QA feriado de Cusco", "region": "Cusco"})
    assert user.call("GET", path)["due"] == "2026-11-10"  # La auditoría aún no tiene región.
    user.call("PUT", f"{base}/settings/calendar", json={"holidays": ["2026-10-12"], "region": "Ica"})
    assert user.call("GET", path)["due"] == "2026-11-11"
    user.call("PUT", f"{base}/settings/calendar", json={"holidays": ["2026-10-12"], "region": "Mordor"}, status=422)

    edited = user.call("PUT", f"/holidays/{national['id']}", json={
        "day": "2026-11-03", "name": "QA día no laborable", "kind": "no_laborable"})
    assert edited["day"] == "2026-11-03" and user.call("GET", path)["due"] == "2026-11-11"
    for entry in (national, regional, other_region):
        user.call("DELETE", f"/holidays/{entry['id']}")
    assert user.call("GET", path)["due"] == "2026-11-09"
    user.call("PUT", f"{base}/settings/calendar", json={"holidays": ["2026-10-12"], "region": None})

    loaded = user.call("POST", "/holidays/national", json={"year": 2031})
    assert user.call("POST", "/holidays/national", json={"year": 2031})["added"] == 0
    year_2031 = user.call("GET", "/holidays?year=2031")["items"]
    assert any(entry["day"] == "2031-04-11" and entry["name"] == "Viernes Santo" for entry in year_2031)
    if loaded["added"]:
        for entry in year_2031:
            user.call("DELETE", f"/holidays/{entry['id']}")


def synthetic_pdf(text):
    import pymupdf

    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=10)
        return pdf.tobytes()


def test_outgoing_letter_manual(context):
    """Oficio emitido sin IA: subir el PDF, completar a mano, aceptar; reiterativo, puntos y plazo."""
    user, _, base, _ = context
    user.call("POST", f"{base}/letter-drafts", 422, files={"file": ("nota.txt", b"texto", "text/plain")})
    pdf = synthetic_pdf(f"OFICIO N.° 900-2026-QA\nAsunto: Reitera pedido de información {uuid4().hex}\n1. Remitir el POI.\n2. Remitir el PEI.")
    draft = user.call("POST", f"{base}/letter-drafts", 201, files={"file": ("oficio-qa.pdf", pdf, "application/pdf")})
    assert draft["status"] == "lista" and draft["source"] == "manual" and draft["proposal"]["entity"]
    again = user.call("POST", f"{base}/letter-drafts", 201, files={"file": ("oficio-qa.pdf", pdf, "application/pdf")})
    assert again["id"] == draft["id"]
    listing_ = user.call("GET", f"{base}/letter-drafts")
    assert listing_["ai"] is False and any(entry["id"] == draft["id"] for entry in listing_["items"])

    original = user.call("POST", f"{base}/correspondence", 201, json={
        "number": f"QA-{uuid4().hex[:6]}", "entity": "Entidad ficticia", "subject": "Oficio original"})
    body = {"kind": "Oficio", "number": f"900-{uuid4().hex[:6]}", "issued": "2026-11-02", "entity": "Entidad ficticia",
            "recipient_name": "ING. PERSONA FICTICIA", "recipient_role": "Gerente General",
            "subject": "Reitera pedido de información", "letter_type": "requerimiento",
            "related": [{"letter_id": original["id"], "kind": "reitera"}], "requests_info": True, "business_days": 5, "notified": "2026-11-02", "channel": "SGD virtual",
            "points": [{"numeral": "1", "text": "Remitir el POI.", "summary": ""},
                       {"numeral": "1", "text": "Remitir el PEI.", "summary": "PEI"}]}
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 422, json=body)
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 422, json={**body, "number": None, "points": body["points"][:1]})
    body["points"][1]["numeral"] = "2"
    result = user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json=body)
    code = result["letter"]["paper_code"]
    assert code.startswith("C1.") and result["file_code"] == code  # el PDF del oficio lleva el código del oficio
    letter_id = result["letter"]["id"]
    cargo = user.call("POST", f"{base}/documents", 201, data={"letter_id": letter_id, "group": "02_REQUERIMIENTOS_INFORMACION"},
                      files={"file": ("cargo.txt", f"Cargo {uuid4().hex}".encode(), "text/plain")})
    user.call("POST", f"{base}/documents", 409, data={"letter_id": letter_id, "group": "02_REQUERIMIENTOS_INFORMACION", "main": "true"},
              files={"file": ("otro-principal.txt", f"Principal {uuid4().hex}".encode(), "text/plain")})
    listed = next(entry for entry in user.call("GET", f"{base}/correspondence?direction=emitida") if entry["id"] == letter_id)
    files = [entry["paper_code"] for entry in listed["files"]]
    assert files == [code, f"{code}.1"] and cargo["document"]["id"]
    assert result["letter"]["letter_type"] == "requerimiento"
    assert (result["letter"]["recipient_name"], result["letter"]["recipient_role"]) == ("ING. PERSONA FICTICIA", "Gerente General")
    detail = user.call("GET", f"{base}/requests/{result['request_id']}")
    assert [item["description"] for item in detail["items"]] == ["Remitir el POI.", "PEI"]
    assert detail["due"] and detail["due"] >= "2026-11-09"
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 409, json=body)
    user.call("POST", f"{base}/letter-drafts", 409, files={"file": ("oficio-qa.pdf", pdf, "application/pdf")})

    other = user.call("POST", f"{base}/letter-drafts", 201, files={
        "file": ("comunicacion.pdf", synthetic_pdf(f"Coordinación {uuid4().hex}"), "application/pdf")})
    plain = user.call("POST", f"{base}/letter-drafts/{other['id']}/accept", 201, json={
        "kind": "Correo", "entity": "Entidad ficticia", "subject": "Coordinación de reunión", "letter_type": "comunicacion"})
    assert plain["request_id"] is None
    third = user.call("POST", f"{base}/letter-drafts", 201, files={
        "file": ("descartar.pdf", synthetic_pdf(f"Descartar {uuid4().hex}"), "application/pdf")})
    assert user.call("POST", f"{base}/letter-drafts/{third['id']}/analyze?advanced=true")["source"] == "manual"  # sin clave: manual
    assert user.call("POST", f"{base}/letter-drafts/{third['id']}/discard")["status"] == "descartada"
    assert all(entry["id"] != third["id"] for entry in user.call("GET", f"{base}/letter-drafts")["items"])


def test_letter_sheet_and_corrections(context):
    """Ficha del oficio: datos, puntos, archivos e historial; corrección con motivo sin cambiar el código C."""
    user, _, base, _ = context
    draft = user.call("POST", f"{base}/letter-drafts", 201, files={
        "file": ("ficha.pdf", synthetic_pdf(f"OFICIO ficha {uuid4().hex}"), "application/pdf")})
    original = user.call("POST", f"{base}/correspondence", 201, json={
        "number": f"QA-{uuid4().hex[:6]}", "entity": "Entidad ficticia", "subject": "Oficio original"})
    accepted = user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json={
        "number": f"910-{uuid4().hex[:6]}", "issued": "2026-11-03", "entity": "Entidad ficticia", "subject": "Pedido",
        "letter_type": "requerimiento", "requests_info": True, "notified": "2026-11-04", "channel": "SGD virtual",
        "points": [{"numeral": "1", "text": "Remitir el POI."}, {"numeral": "2", "text": "Remitir el PEI."}]})
    letter_id, code = accepted["letter"]["id"], accepted["letter"]["paper_code"]

    sheet = user.call("GET", f"{base}/correspondence/{letter_id}")
    assert sheet["paper_code"] == code and sheet["files"][0]["main"] and sheet["files"][0]["paper_code"] == code
    assert [item["numeral"] for item in sheet["request"]["items"]] == ["1", "2"]
    assert sheet["history"][0]["action"] == "oficio_emitido_aceptado"

    correction = {"kind": "Oficio", "number": sheet["number"], "issued": "2026-11-02", "entity": "Entidad ficticia corregida",
                  "recipient_name": "ING. PERSONA FICTICIA", "subject": "Pedido", "comment": "",
                  "letter_type": "requerimiento", "related": [{"letter_id": original["id"], "kind": "reitera"}],
                  "reason": "Error material en la fecha"}
    user.call("PUT", f"{base}/correspondence/{letter_id}", 422, json={**correction, "reason": "no"})  # motivo muy corto
    user.call("PUT", f"{base}/correspondence/{letter_id}", 422, json={**correction, "issued": "2026-11-05"})  # tras la notificación
    user.call("PUT", f"{base}/correspondence/{letter_id}", 422, json={**correction, "number": ""})  # pedido sin número
    user.call("PUT", f"{base}/correspondence/{letter_id}", 422, json={**correction, "related": [{"letter_id": letter_id, "kind": "reitera"}]})
    corrected = user.call("PUT", f"{base}/correspondence/{letter_id}", json=correction)
    assert corrected["paper_code"] == code and corrected["issued"] == "2026-11-02"
    assert corrected["entity"] == "Entidad ficticia corregida" and corrected["recipient_name"] == "ING. PERSONA FICTICIA"
    assert [(entry["id"], entry["relation"]) for entry in corrected["related"]] == [(original["id"], "reitera")]
    entry = corrected["history"][0]
    assert entry["action"] == "comunicacion_corregida" and entry["details"]["reason"] == "Error material en la fecha"
    assert entry["details"]["changes"]["issued"] == {"antes": "2026-11-03", "ahora": "2026-11-02"}
    assert set(entry["details"]["changes"]) == {"issued", "entity", "recipient_name", "related"}
    user.call("PUT", f"{base}/correspondence/{letter_id}", 422, json=correction)  # sin cambios
    reiterated = user.call("GET", f"{base}/correspondence/{original['id']}")
    assert [(entry["id"], entry["relation"]) for entry in reiterated["related_by"]] == [(letter_id, "reitera")]

    first, second = corrected["request"]["items"]
    point = {"numeral": "1", "text": "Remitir el POI vigente.", "description": "POI vigente", "requirements": []}
    user.call("PUT", f"{base}/request-items/{first['id']}", 422, json=point)  # falta el motivo
    edited = user.call("PUT", f"{base}/request-items/{first['id']}", json={**point, "reason": "Texto incompleto"})
    assert edited["description"] == "POI vigente" and edited["revisions"][-1]["text"] == "Remitir el POI."
    user.call("POST", f"{base}/request-items/{second['id']}/remove", 422, json={"reason": "no"})
    user.call("POST", f"{base}/request-items/{second['id']}/remove", json={"reason": "Numeral registrado por error"})
    sheet = user.call("GET", f"{base}/correspondence/{letter_id}")
    assert [item["numeral"] for item in sheet["request"]["items"]] == ["1"]
    assert {"numeral_editado", "numeral_retirado"} <= {entry["action"] for entry in sheet["history"]}

    document_id = sheet["files"][0]["document_id"]
    assert user.call("GET", f"{base}/documents/{document_id}/source?inline=true", raw=True).startswith(b"%PDF")
    page = user.call("POST", f"{base}/documents", 201, data={"letter_id": letter_id, "group": "02_REQUERIMIENTOS_INFORMACION"},
                     files={"file": ("pagina.html", f"<script>{uuid4().hex}</script>".encode(), "text/html")})
    user.call("GET", f"{base}/documents/{page['document']['id']}/source?inline=true", 415)  # HTML: solo se descarga

    user.call("POST", f"{base}/correspondence/{letter_id}/annul", json={"reason": "Prueba de anulación"})
    user.call("PUT", f"{base}/correspondence/{letter_id}", 422, json={**correction, "issued": "2026-11-01"})


def test_extension_letter(context):
    """Oficio de ampliación: los días se cuentan desde el vencimiento vigente del oficio ampliado."""
    user, _, base, _ = context

    def accept(name, **body):
        draft = user.call("POST", f"{base}/letter-drafts", 201, files={
            "file": (name, synthetic_pdf(f"{name} {uuid4().hex}"), "application/pdf")})
        return draft, {"entity": "Entidad ficticia", "subject": name, "number": f"{uuid4().hex[:8]}-2026", **body}

    draft, body = accept("requerimiento.pdf", issued="2026-11-02", letter_type="requerimiento", requests_info=True,
                         business_days=5, notified="2026-11-02", channel="SGD virtual",
                         points=[{"numeral": "1", "text": "Remitir el POI."}])
    original = user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json=body)
    request_id = original["request_id"]
    first_due = user.call("GET", f"{base}/requests/{request_id}")["original_due"]
    assert first_due == "2026-11-09"  # 5 días hábiles desde el 3 de noviembre
    plain = user.call("POST", f"{base}/correspondence", 201, json={"entity": "Entidad", "subject": "Sin plazo", "number": f"X-{uuid4().hex[:6]}"})

    draft, body = accept("ampliacion.pdf", issued="2026-11-05", letter_type="ampliacion")
    target = [{"letter_id": original["letter"]["id"], "kind": "concede_ampliacion"}]
    grant = {"decision": "parcial", "days": 5, "requested_days": 10, "effective": "2026-11-06"}
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 422, json=body)  # falta el oficio ampliado
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 422, json={**body, "related": target})  # faltan los días
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 422, json={  # parcial con más días que los pedidos
        **body, "related": target, "extension": {**grant, "days": 12}})
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 422, json={  # sin plazo que ampliar
        **body, "related": [{"letter_id": plain["id"], "kind": "concede_ampliacion"}], "extension": grant})
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 422, json={  # solo los de ampliación amplían
        **body, "letter_type": "comunicacion", "related": target, "extension": grant})
    extension = user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json={
        **body, "related": target, "extension": grant})
    letter_id = extension["letter"]["id"]

    detail = user.call("GET", f"{base}/requests/{request_id}")
    assert detail["due"] == "2026-11-16"  # 5 días hábiles desde el día siguiente al 9 de noviembre
    assert detail["responses"] == []  # una ampliación de la comisión no es una respuesta de la entidad
    sheet = user.call("GET", f"{base}/correspondence/{letter_id}")
    assert sheet["extension"]["targets"][0]["base_due"] == "2026-11-09"
    assert sheet["extension"]["targets"][0]["granted_due"] == "2026-11-16"
    extended = user.call("GET", f"{base}/correspondence/{original['letter']['id']}")
    assert [(entry["id"], entry["relation"]) for entry in extended["related_by"]] == [(letter_id, "concede_ampliacion")]
    assert "plazo_ampliado" in {entry["action"] for entry in extended["history"]}
    summary = user.call("GET", f"{base}/overview")["summary"]
    assert next(entry for entry in summary["requests"] if entry["id"] == request_id)["response"] == "sin_respuesta"

    # Corrección: requiere motivo; 8 días concedidos
    registration = {"targets": [original["letter"]["id"]], "decision": "concedida", "days": 8, "effective": "2026-11-06"}
    user.call("PUT", f"{base}/correspondence/{letter_id}/extension", 422, json=registration)
    corrected = user.call("PUT", f"{base}/correspondence/{letter_id}/extension", json={**registration, "reason": "Eran ocho días"})
    assert corrected["extension"]["targets"][0]["granted_due"] == "2026-11-19"
    assert corrected["history"][0]["details"]["changes"]["days"] == {"antes": 5, "ahora": 8}
    user.call("PUT", f"{base}/correspondence/{letter_id}", 422, json={  # no deja de ser ampliación mientras amplíe plazos
        "kind": "Oficio", "number": body["number"], "entity": "Entidad ficticia", "subject": "x", "letter_type": "comunicacion",
        "reason": "Cambio de tipo"})

    # Una segunda ampliación se cuenta desde el vencimiento que dejó la primera
    draft, body2 = accept("ampliacion-2.pdf", issued="2026-11-18", letter_type="ampliacion")
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json={
        **body2, "related": target, "extension": {"decision": "concedida", "days": 2, "effective": "2026-11-18"}})
    assert user.call("GET", f"{base}/requests/{request_id}")["due"] == "2026-11-23"  # 20 (vie) y 23 (lun)
    # Anular la primera ampliación recalcula la cadena: la segunda cuenta desde el plazo original
    user.call("POST", f"{base}/correspondence/{letter_id}/annul", json={"reason": "Registrado por error"})
    assert user.call("GET", f"{base}/requests/{request_id}")["due"] == "2026-11-11"


def test_annulment_cleans_and_blocks(context):
    """Anular un oficio lo retira de toda la operación; lo que lo reitera, amplía o responde impide anularlo."""
    user, _, base, _ = context
    marker = f"marcador{uuid4().hex[:10]}"

    def accept(name, text, content=None, **body):
        draft = user.call("POST", f"{base}/letter-drafts", 201, files={
            "file": (name, content or synthetic_pdf(f"{text} {uuid4().hex}"), "application/pdf")})
        return user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json={
            "entity": "Entidad ficticia", "subject": name, "number": f"{uuid4().hex[:8]}-2026", "issued": "2026-11-02", **body})

    original_pdf = synthetic_pdf(f"{marker} {uuid4().hex}")
    original = accept("original.pdf", marker, content=original_pdf, letter_type="requerimiento", requests_info=True, business_days=5,
                      points=[{"numeral": "1", "text": "Remitir el POI."}, {"numeral": "2", "text": "Remitir el PEI."}])
    letter_id, request_id = original["letter"]["id"], original["request_id"]
    reiteration = accept("reiterativo.pdf", "reitera", letter_type="requerimiento",
                         related=[{"letter_id": letter_id, "kind": "reitera"}])
    citing = accept("cita.pdf", "cita", letter_type="comunicacion", related=[{"letter_id": letter_id, "kind": "referencia"}])
    document_id = user.call("GET", f"{base}/correspondence/{letter_id}")["files"][0]["document_id"]
    before = user.call("GET", f"{base}/dashboard")

    # El reiterativo (posterior) ancla al original: el original no se anula; el reiterativo sí
    blocked = user.call("POST", f"{base}/correspondence/{letter_id}/annul", 409, json={"reason": "Leído con error"})
    assert reiteration["letter"]["paper_code"] in blocked["detail"] and "lo reitera" in blocked["detail"]
    user.call("POST", f"{base}/correspondence/{reiteration['letter']['id']}/annul", json={"reason": "Leído con error"})
    duplicate = user.call("POST", f"{base}/letter-drafts", 409, files={"file": ("copia.pdf", original_pdf, "application/pdf")})
    assert "sigue vigente" in duplicate["detail"]  # el mismo PDF no se registra dos veces mientras esté vigente
    user.call("POST", f"{base}/correspondence/{letter_id}/annul", json={"reason": "Leído con error"})

    # Desaparece de requerimientos, matriz, repositorio, buscador y tablero
    assert request_id not in {entry["id"] for entry in user.call("GET", f"{base}/requests")}
    assert request_id not in {entry["request_id"] for entry in user.call("GET", f"{base}/matrix")}
    assert document_id not in {entry["id"] for entry in user.call("GET", f"{base}/documents")}
    found = user.call("POST", f"{base}/search", json={"query": marker})["results"]
    assert document_id not in {entry["document"]["id"] for entry in found}
    after = user.call("GET", f"{base}/dashboard")
    assert after["issued"] == before["issued"] - 2 and after["items"] == before["items"] - 2
    assert after["requests"] == before["requests"] - 1  # solo el original pedía información
    # Ya no admite cambios, pero su ficha conserva puntos y archivo
    user.call("POST", f"{base}/requests/{request_id}/items", 409, json={"numeral": "3", "text": "Otro"})
    sheet = user.call("GET", f"{base}/correspondence/{letter_id}")
    assert sheet["annulled"] and len(sheet["request"]["items"]) == 2 and sheet["files"]
    # La mención como antecedente se quitó sola y quedó en el historial de quien la citaba
    cited = user.call("GET", f"{base}/correspondence/{citing['letter']['id']}")
    assert cited["related"] == [] and cited["history"][0]["action"] == "antecedente_retirado"
    # Anulado por error: el mismo PDF se vuelve a subir y se registra con un código nuevo
    again = accept("original.pdf", marker, content=original_pdf, letter_type="comunicacion")
    assert again["letter"]["paper_code"] and document_id in {entry["id"] for entry in user.call("GET", f"{base}/documents")}

    # Una respuesta de la entidad también ancla al oficio
    answered = accept("respondido.pdf", "respondido", letter_type="requerimiento", requests_info=True, business_days=5,
                      points=[{"numeral": "1", "text": "Remitir el MOF."}])
    response = user.call("POST", f"{base}/responses", 201, json={
        "letter": {"entity": "Entidad ficticia", "subject": "Respuesta", "number": f"R-{uuid4().hex[:6]}"},
        "receipt": {"channel": "SGD virtual"}, "request_ids": [answered["request_id"]]})
    blocked = user.call("POST", f"{base}/correspondence/{answered['letter']['id']}/annul", 409, json={"reason": "Error"})
    assert "es su respuesta" in blocked["detail"]
    user.call("POST", f"{base}/correspondence/{response['letter']['id']}/annul", json={"reason": "Error"})
    assert user.call("GET", f"{base}/requests/{answered['request_id']}")["responses"] == []
    user.call("POST", f"{base}/correspondence/{answered['letter']['id']}/annul", json={"reason": "Error"})
    user.call("POST", f"{base}/responses", 409, json={  # no se responde a un oficio anulado
        "letter": {"entity": "Entidad ficticia", "subject": "Tardía", "number": f"R-{uuid4().hex[:6]}"},
        "receipt": {"channel": "SGD virtual"}, "request_ids": [answered["request_id"]]})


def test_incoming_shipment(context):
    """Envío de la entidad: documento principal C2.p.n, anexos .1/.2, recepción, vínculos y ampliación pedida."""
    user, _, base, _ = context
    oficio = user.call("POST", f"{base}/letter-drafts", 201, files={
        "file": ("pedido.pdf", synthetic_pdf(f"pedido {uuid4().hex}"), "application/pdf")})
    requested = user.call("POST", f"{base}/letter-drafts/{oficio['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Pedido", "number": f"{uuid4().hex[:8]}-2026", "issued": "2026-11-02",
        "letter_type": "requerimiento", "requests_info": True, "business_days": 5, "notified": "2026-11-02",
        "channel": "Casilla Electrónica - CGR", "points": [{"numeral": "1", "text": "Remitir el POI."}]})
    target, request_id = requested["letter"], requested["request_id"]
    part = target["paper_code"].split(".")[1]

    user.call("POST", f"{base}/incoming-drafts", 422, files={"file": ("correo.txt", b"texto", "text/plain")})
    main_pdf = synthetic_pdf(f"respuesta {uuid4().hex}")
    draft = user.call("POST", f"{base}/incoming-drafts", 201, files={"file": ("respuesta.pdf", main_pdf, "application/pdf")})
    assert draft["direction"] == "recibida" and draft["source"] == "manual" and draft["attachments"] == []
    assert draft["id"] in {entry["id"] for entry in user.call("GET", f"{base}/incoming-drafts")["items"]}
    assert draft["id"] not in {entry["id"] for entry in user.call("GET", f"{base}/letter-drafts")["items"]}
    # Anexos: uno por pedido; el principal o un repetido no se agregan; un archivo ya registrado se marca
    annex_a = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 201, files={
        "file": ("anexo-a.pdf", synthetic_pdf(f"anexo a {uuid4().hex}"), "application/pdf")})
    annex_b = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 201, files={"file": ("matriz.xlsx", uuid4().bytes, "application/octet-stream")})
    user.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 409, files={"file": ("respuesta.pdf", main_pdf, "application/pdf")})
    extra = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 201, files={"file": ("sobra.txt", uuid4().bytes, "text/plain")})
    assert annex_a["duplicate_of"] is None
    assert len(user.call("DELETE", f"{base}/incoming-drafts/{draft['id']}/attachments/{extra['document_id']}")["attachments"]) == 2
    assert annex_a["document_id"] not in {entry["id"] for entry in user.call("GET", f"{base}/documents")}  # aún en revisión

    body = {"kind": "Oficio", "number": f"R-{uuid4().hex[:6]}", "issued": "2026-11-05", "entity": "Entidad ficticia",
            "subject": "Remite información y pide ampliación", "received": "2026-11-06", "channel": "Casilla Electrónica - CGR",
            "sgd_codes": ["4476435"], "completeness": "parcial", "requested_days": 10,
            "related": [{"letter_id": target["id"], "kind": "responde"}, {"letter_id": target["id"], "kind": "solicita_ampliacion"}],
            "attachments": [annex_b["document_id"], annex_a["document_id"]]}
    user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 422, json={**body, "received": "2026-11-01"})  # antes de emitirse
    user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 422, json={**body, "related": body["related"][:1]})  # días sin oficio
    user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 422, json={  # un C1 no se "complementa"
        **body, "requested_days": None, "related": [{"letter_id": target["id"], "kind": "complementa"}]})
    user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 422, json={**body, "attachments": [extra["document_id"]]})
    result = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 201, json=body)
    code = result["letter"]["paper_code"]
    assert code.startswith(f"C2.{part}.") and result["files"] == 3 and result["receipt"]["channel"] == "Casilla Electrónica - CGR"
    user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 409, json=body)  # ya aceptado

    sheet = user.call("GET", f"{base}/correspondence/{result['letter']['id']}")
    assert [(entry["paper_code"], entry["name"]) for entry in sheet["files"]] == [
        (code, "respuesta.pdf"), (f"{code}.1", "matriz.xlsx"), (f"{code}.2", "anexo-a.pdf")]
    assert {(entry["relation"], entry["id"]) for entry in sheet["related"]} == {
        ("responde", target["id"]), ("solicita_ampliacion", target["id"])}
    request = user.call("GET", f"{base}/requests/{request_id}")
    assert [entry["id"] for entry in request["responses"]] == [result["letter"]["id"]]  # una sola vez, como respuesta
    pending = [entry for entry in request["extensions"] if entry["decision"] == "solicitada"]
    assert len(pending) == 1 and pending[0]["requested_days"] == 10 and pending[0]["letter_id"] == result["letter"]["id"]
    assert annex_a["document_id"] in {entry["id"] for entry in user.call("GET", f"{base}/documents")}
    # El mismo PDF principal ya no se registra dos veces; reenviado como anexo, se marca
    duplicate = user.call("POST", f"{base}/incoming-drafts", 409, files={"file": ("copia.pdf", main_pdf, "application/pdf")})
    assert code in duplicate["detail"]
    second = user.call("POST", f"{base}/incoming-drafts", 201, files={
        "file": ("complemento.pdf", synthetic_pdf(f"complemento {uuid4().hex}"), "application/pdf")})
    again = user.call("POST", f"{base}/incoming-drafts/{second['id']}/attachments", 201, files={"file": ("respuesta.pdf", main_pdf, "application/pdf")})
    assert again["duplicate_of"] == code
    # Un complemento (correo sin número) de la entidad toma su propio correlativo
    mail = user.call("POST", f"{base}/incoming-drafts/{second['id']}/accept", 201, json={
        "kind": "Correo", "entity": "Entidad ficticia", "subject": "Complementa", "received": "2026-11-07", "channel": "Correo electrónico",
        "related": [{"letter_id": result["letter"]["id"], "kind": "complementa"}], "attachments": [again["document_id"]]})
    assert mail["letter"]["paper_code"] != code and mail["files"] == 2
    # La respuesta ancla al oficio: no se anula el oficio mientras lo recibido siga vigente
    blocked = user.call("POST", f"{base}/correspondence/{target['id']}/annul", 409, json={"reason": "Error"})
    assert "es su respuesta" in blocked["detail"]
    # Descartar un borrador lo saca de la lista
    third = user.call("POST", f"{base}/incoming-drafts", 201, files={
        "file": ("descartar.pdf", synthetic_pdf(f"descartar {uuid4().hex}"), "application/pdf")})
    assert user.call("POST", f"{base}/incoming-drafts/{third['id']}/discard")["status"] == "descartada"
    assert third["id"] not in {entry["id"] for entry in user.call("GET", f"{base}/incoming-drafts")["items"]}


def test_annex_points(context):
    """Fase 2: carpetas conservadas, panel de anexos, relación manual con puntos y revisión en bloque."""
    user, _, base, _ = context
    oficio = user.call("POST", f"{base}/letter-drafts", 201, files={
        "file": ("pedido-anexos.pdf", synthetic_pdf(f"pedido {uuid4().hex}"), "application/pdf")})
    requested = user.call("POST", f"{base}/letter-drafts/{oficio['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Pedido", "number": f"{uuid4().hex[:8]}-2026", "issued": "2026-11-02",
        "letter_type": "requerimiento", "requests_info": True, "business_days": 5,
        "points": [{"numeral": "1", "text": "Remitir el POI 2026."}, {"numeral": "2", "text": "Remitir el PEI vigente."}]})
    request = user.call("GET", f"{base}/requests/{requested['request_id']}")
    item_1, item_2 = (item["id"] for item in request["items"])

    draft = user.call("POST", f"{base}/incoming-drafts", 201, files={
        "file": ("respuesta-anexos.pdf", synthetic_pdf(f"respuesta {uuid4().hex}"), "application/pdf")})
    annexes = []
    for path in ["Respuesta GORE/P1 - POI/poi-2026.txt", "Respuesta GORE/P2 - PEI/pei.txt", "../../malicioso/otro.txt"]:
        name = path.rsplit("/", 1)[-1]
        annexes.append(user.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 201,
                                 files={"file": (name, uuid4().bytes, "text/plain")}, data={"path": path}))
    assert [entry["path"] for entry in annexes] == [
        "Respuesta GORE/P1 - POI/poi-2026.txt", "Respuesta GORE/P2 - PEI/pei.txt", "malicioso/otro.txt"]
    accepted = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Remite", "received": "2026-11-06", "channel": "Correo electrónico",
        "related": [{"letter_id": requested["letter"]["id"], "kind": "responde"}],
        "attachments": [entry["document_id"] for entry in annexes]})
    letter_id, code = accepted["letter"]["id"], accepted["letter"]["paper_code"]

    panel = user.call("GET", f"{base}/correspondence/{letter_id}/annexes")
    assert [request_["id"] for request_ in panel["requests"]] == [requested["request_id"]]
    assert [item["numeral"] for item in panel["requests"][0]["items"]] == ["1", "2"]
    files = {file["paper_code"]: file for file in panel["files"]}
    assert files[code]["main"] and files[f"{code}.1"]["path"] == "Respuesta GORE/P1 - POI/poi-2026.txt"
    assert panel["estimate"]["files"] == 3 and not panel["ai"]
    poi, pei, other = (files[f"{code}.{n}"]["document_id"] for n in (1, 2, 3))
    user.call("POST", f"{base}/correspondence/{letter_id}/annexes/{poi}/classify", 409)  # sin clave de IA en pruebas

    relations = f"{base}/correspondence/{letter_id}/annexes"
    user.call("POST", f"{relations}/{poi}/relations", 422, json={  # punto sin tipo válido
        "request_id": requested["request_id"], "item_id": item_1, "relation_type": "NO_DETERMINADA"})
    user.call("POST", f"{relations}/{poi}/relations", 422, json={  # requerimiento ajeno
        "request_id": str(uuid4()), "item_id": item_1, "relation_type": "DIRECTA"})
    first = user.call("POST", f"{relations}/{poi}/relations", 201, json={
        "request_id": requested["request_id"], "item_id": item_1, "relation_type": "DIRECTA"})
    assert first["state"] == "confirmada" and first["source"] == "manual"
    user.call("POST", f"{relations}/{pei}/relations", 201, json={
        "request_id": requested["request_id"], "item_id": item_2, "relation_type": "PARCIAL"})
    undetermined = user.call("POST", f"{relations}/{other}/relations", 201, json={
        "request_id": requested["request_id"], "item_id": None, "relation_type": "NO_DETERMINADA"})
    # Asignarle luego un punto retira el "No determinada" solo si era propuesta; el confirmado se conserva
    user.call("POST", f"{relations}/{other}/relations", 201, json={
        "request_id": requested["request_id"], "item_id": item_2, "relation_type": "COMPLEMENTARIA"})
    panel = user.call("GET", relations)
    by_code = {file["paper_code"]: file for file in panel["files"]}
    assert {r["item_id"] for r in by_code[f"{code}.3"]["relations"]} == {None, item_2}
    assert panel["estimate"]["files"] == 0
    # Revisión en bloque y evidencia visible en el punto
    user.call("POST", f"{relations}/review", json={"ids": [undetermined["id"]], "state": "rechazada"})
    user.call("POST", f"{relations}/review", 422, json={"ids": [str(uuid4())], "state": "confirmada"})
    evidence = user.call("GET", f"{base}/request-items/{item_1}/evidence")
    assert [entry["document_id"] for entry in evidence] == [poi] and evidence[0]["relation_type"] == "DIRECTA"
    # Un emitido no tiene panel de anexos
    user.call("GET", f"{base}/correspondence/{requested['letter']['id']}/annexes", 422)
    # La evidencia confirmada impide anular la respuesta
    blocked = user.call("POST", f"{base}/correspondence/{letter_id}/annul", 409, json={"reason": "Error"})
    assert "evidencia" in blocked["detail"].lower() and "Quitar todas las relaciones" in blocked["detail"]
    check = user.call("GET", f"{base}/correspondence/{letter_id}/annul-check")
    assert check["relations"] == {"confirmadas": 3, "propuestas": 0, "rechazadas": 1} and len(check["blockers"]) == 1

    # Corregir el punto y el tipo de una relación: queda confirmada con lo que eligió el auditor
    pei_relation = next(r for r in by_code[f"{code}.2"]["relations"])
    edited = user.call("PUT", f"{relations}/relations/{pei_relation['id']}", json={
        "request_id": requested["request_id"], "item_id": item_1, "relation_type": "COMPLEMENTARIA"})
    assert edited["item_id"] == item_1 and edited["relation_type"] == "COMPLEMENTARIA" and edited["state"] == "confirmada"
    user.call("PUT", f"{relations}/relations/{pei_relation['id']}", 422, json={  # punto sin tipo válido
        "request_id": requested["request_id"], "item_id": item_1, "relation_type": "NO_DETERMINADA"})
    # Llevar la relación rechazada al punto que el archivo ya tenía: queda una sola relación con ese punto
    merged = user.call("PUT", f"{relations}/relations/{undetermined['id']}", json={
        "request_id": requested["request_id"], "item_id": item_2, "relation_type": "DIRECTA"})
    assert merged["relation_type"] == "DIRECTA"
    panel = user.call("GET", relations)
    other_relations = next(file for file in panel["files"] if file["paper_code"] == f"{code}.3")["relations"]
    assert [(r["item_id"], r["relation_type"], r["state"]) for r in other_relations] == [(item_2, "DIRECTA", "confirmada")]

    # Quitar todas las relaciones de una vez y entonces sí anular
    cleared = user.call("POST", f"{relations}/relations/clear")
    assert cleared == {"removed": 3, "confirmed": 3}
    assert user.call("GET", f"{base}/correspondence/{letter_id}/annul-check") == {
        "blockers": [], "relations": {"confirmadas": 0, "propuestas": 0, "rechazadas": 0}}
    assert user.call("GET", f"{base}/request-items/{item_1}/evidence") == []
    user.call("POST", f"{base}/correspondence/{letter_id}/annul", json={"reason": "Registrado por error"})
    user.call("POST", f"{relations}/relations/clear", 409)  # anulado: ya no admite cambios


def test_extension_pending_denied_and_late(context):
    """Pedido de ampliación sin respuesta (no figura vencido), ampliación denegada y respuesta fuera de plazo."""
    user, _, base, _ = context

    def outgoing(name, **body):
        draft = user.call("POST", f"{base}/letter-drafts", 201, files={
            "file": (name, synthetic_pdf(f"{name} {uuid4().hex}"), "application/pdf")})
        return user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json={
            "entity": "Entidad ficticia", "subject": name, "number": f"{uuid4().hex[:8]}-2026", **body})

    def incoming(received, related, **extra):
        draft = user.call("POST", f"{base}/incoming-drafts", 201, files={
            "file": ("carta.pdf", synthetic_pdf(f"carta {uuid4().hex}"), "application/pdf")})
        return user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 201, json={
            "entity": "Entidad ficticia", "subject": "Carta", "received": received, "channel": "Correo electrónico",
            "related": related, **extra})

    original = outgoing("pedido.pdf", issued="2026-11-02", letter_type="requerimiento", requests_info=True, business_days=5,
                        notified="2026-11-02", channel="SGD virtual", points=[{"numeral": "1", "text": "Remitir el POI."}])
    request_id, letter = original["request_id"], original["letter"]["id"]
    # La entidad pide ampliación el último día: mientras la comisión no responde, no figura como vencido
    asked = incoming("2026-11-09", [{"letter_id": letter, "kind": "solicita_ampliacion"}], requested_days=5)
    detail = user.call("GET", f"{base}/requests/{request_id}")
    assert detail["due"] == "2026-11-09" and detail["deadline"] == "ampliacion_pedida"
    assert detail["extension_pending"]["letter_id"] == asked["letter"]["id"] and detail["extension_pending"]["requested_days"] == 5
    summary = user.call("GET", f"{base}/overview")["summary"]
    entry = next(entry for entry in summary["requests"] if entry["id"] == request_id)
    assert entry["extension_pending"] and not entry["overdue"] and summary["request_counts"]["ampliaciones_por_responder"] >= 1

    # La comisión la deniega: rige el plazo anterior y vuelve a figurar vencido
    outgoing("deniega.pdf", issued="2026-11-10", letter_type="ampliacion",
             related=[{"letter_id": letter, "kind": "concede_ampliacion"}],
             extension={"decision": "denegada", "days": None, "requested_days": 5, "effective": "2026-11-10"})
    detail = user.call("GET", f"{base}/requests/{request_id}")
    assert detail["due"] == "2026-11-09" and detail["deadline"] == "vencido" and detail["extension_pending"] is None

    # La respuesta llega el jueves 12: 3 días hábiles fuera de plazo, con constancia en su ficha y en el requerimiento
    answer = incoming("2026-11-12", [{"letter_id": letter, "kind": "responde"}])
    sheet = user.call("GET", f"{base}/correspondence/{answer['letter']['id']}")
    assert [(entry["id"], entry["due"], entry["late_days"]) for entry in sheet["timeliness"]] == [(letter, "2026-11-09", 3)]
    detail = user.call("GET", f"{base}/requests/{request_id}")
    receipt = next(response for response in detail["responses"] if response["id"] == answer["letter"]["id"])["receipts"][0]
    assert receipt["late"] and receipt["late_days"] == 3


def test_reiteration_chain(context):
    """Oficio original y reiterativo: emparejamiento de puntos, corrección con motivo y estado por punto en la cadena."""
    user, _, base, _ = context

    def emitted(points, related=(), number=None):
        draft = user.call("POST", f"{base}/letter-drafts", 201, files={
            "file": ("oficio.pdf", synthetic_pdf(f"oficio {uuid4().hex}"), "application/pdf")})
        return user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json={
            "entity": "Entidad ficticia", "subject": "Pedido", "number": number or f"{uuid4().hex[:8]}-2026",
            "issued": "2026-11-02", "letter_type": "requerimiento", "requests_info": True, "business_days": 5,
            "related": list(related), "points": points})

    original = emitted([{"numeral": str(n), "text": f"Remitir el documento {n}."} for n in (1, 2, 3)])
    items = {item["numeral"]: item["id"] for item in user.call("GET", f"{base}/requests/{original['request_id']}")["items"]}
    other = emitted([{"numeral": "1", "text": "Otro pedido."}])
    foreign = user.call("GET", f"{base}/requests/{other['request_id']}")["items"][0]["id"]
    reitera = [{"letter_id": original["letter"]["id"], "kind": "reitera"}]
    points = [{"numeral": "1", "text": "En el punto 3 no se consideró el año 2025."},
              {"numeral": "2", "text": "Se reitera el numeral 2 del oficio de la referencia."}]

    # La revisión del oficio nuevo propone el emparejamiento sin guardarlo
    proposal = user.call("POST", f"{base}/pairing-proposal", json={
        "letter_ids": [original["letter"]["id"]], "points": [{**point, "reiterates": None} for point in points]})
    assert proposal["proposals"] == [items["3"], items["2"]] and len(proposal["candidates"]) == 3
    # Solo se empareja con puntos de un oficio que reitera
    draft = user.call("POST", f"{base}/letter-drafts", 201, files={
        "file": ("mal.pdf", synthetic_pdf(f"oficio {uuid4().hex}"), "application/pdf")})
    user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 422, json={
        "entity": "Entidad ficticia", "subject": "Reitera", "number": f"{uuid4().hex[:8]}-2026", "issued": "2026-11-12",
        "letter_type": "requerimiento", "requests_info": True, "business_days": 3, "related": reitera,
        "points": [{**points[0], "reiterates_item_id": foreign}]})
    reiteration = emitted([{**points[0], "reiterates_item_id": items["3"]}, points[1]], related=reitera)
    letter_id = reiteration["letter"]["id"]

    pairing = user.call("GET", f"{base}/correspondence/{letter_id}/pairing")
    by_numeral = {entry["numeral"]: entry for entry in pairing["points"]}
    assert by_numeral["1"]["reiterates_item_id"] == items["3"] and by_numeral["1"]["proposed_item_id"] is None
    assert by_numeral["2"]["reiterates_item_id"] is None and by_numeral["2"]["proposed_item_id"] == items["2"]
    chain = user.call("GET", f"{base}/correspondence/{original['letter']['id']}/chain")
    assert [entry["numeral"] for entry in chain["unpaired"]] == ["2"]

    # Primer emparejamiento sin motivo; cambiar uno ya guardado exige motivo
    user.call("PUT", f"{base}/correspondence/{letter_id}/pairing", json={
        "pairs": [{"item_id": by_numeral["2"]["id"], "reiterates_item_id": items["2"]}]})
    user.call("PUT", f"{base}/correspondence/{letter_id}/pairing", 422, json={
        "pairs": [{"item_id": by_numeral["1"]["id"], "reiterates_item_id": items["1"]}]})
    user.call("PUT", f"{base}/correspondence/{letter_id}/pairing", 422, json={
        "pairs": [{"item_id": by_numeral["2"]["id"], "reiterates_item_id": foreign}], "reason": "Error de lectura"})
    saved = user.call("PUT", f"{base}/correspondence/{letter_id}/pairing", json={
        "pairs": [{"item_id": by_numeral["1"]["id"], "reiterates_item_id": items["1"]}], "reason": "Era el punto 1"})
    assert {entry["numeral"]: entry["reiterates_item_id"] for entry in saved["points"]} == {"1": items["1"], "2": items["2"]}
    sheet = user.call("GET", f"{base}/correspondence/{letter_id}")
    assert "puntos_emparejados" in {entry["action"] for entry in sheet["history"]}

    # La entidad responde al reiterativo: su anexo cuenta para el punto 2 del original
    draft = user.call("POST", f"{base}/incoming-drafts", 201, files={
        "file": ("respuesta.pdf", synthetic_pdf(f"respuesta {uuid4().hex}"), "application/pdf")})
    annex = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 201,
                      files={"file": ("doc2.txt", uuid4().bytes, "text/plain")}, data={"path": "doc2.txt"})
    answer = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Remite", "received": "2026-11-16", "channel": "Correo electrónico",
        "related": [{"letter_id": letter_id, "kind": "responde"}], "attachments": [annex["document_id"]]})
    user.call("POST", f"{base}/correspondence/{answer['letter']['id']}/annexes/{annex['document_id']}/relations", 201, json={
        "request_id": reiteration["request_id"], "item_id": by_numeral["2"]["id"], "relation_type": "PARCIAL"})

    chain = user.call("GET", f"{base}/correspondence/{letter_id}/chain")  # se puede pedir desde cualquier oficio
    assert [entry["paper_code"] for entry in chain["letters"]] == [original["letter"]["paper_code"], reiteration["letter"]["paper_code"]]
    assert chain["letters"][0]["root"] and chain["unpaired"] == []
    rows = {entry["numeral"]: entry for entry in chain["points"]}
    assert [step["paper_code"] for step in rows["2"]["requested_in"]] == [original["letter"]["paper_code"], reiteration["letter"]["paper_code"]]
    assert rows["2"]["status"] == "con_documentos" and rows["2"]["counts"]["PARCIAL"] == 1
    assert rows["2"]["received"][0]["letter_code"] == answer["letter"]["paper_code"]
    assert rows["2"]["due_letter"] == reiteration["letter"]["paper_code"]  # rige el plazo del reiterativo
    assert rows["3"]["status"] == "sin_documentos" and rows["3"]["due_letter"] == original["letter"]["paper_code"]
    # La respuesta al reiterativo también cuenta para el original en la supervisión
    summary = user.call("GET", f"{base}/overview")["summary"]
    assert next(entry for entry in summary["requests"] if entry["id"] == original["request_id"])["response"] == "parcial"
    # No se quita un punto que un reiterativo repite
    user.call("POST", f"{base}/request-items/{items['2']}/remove", 409, json={"reason": "Registrado por error"})


def test_annex_files_later(context):
    """Archivos que llegan o se corrigen después: agregar, recuperar carpetas sin duplicar, reemplazar y retirar."""
    user, _, base, _ = context
    oficio = user.call("POST", f"{base}/letter-drafts", 201, files={
        "file": ("pedido-tarde.pdf", synthetic_pdf(f"pedido {uuid4().hex}"), "application/pdf")})
    requested = user.call("POST", f"{base}/letter-drafts/{oficio['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Pedido", "number": f"{uuid4().hex[:8]}-2026", "issued": "2026-11-02",
        "letter_type": "requerimiento", "requests_info": True, "business_days": 5, "points": [{"numeral": "1", "text": "Remitir el POI."}]})
    item = user.call("GET", f"{base}/requests/{requested['request_id']}")["items"][0]["id"]
    first = uuid4().bytes
    draft = user.call("POST", f"{base}/incoming-drafts", 201, files={
        "file": ("respuesta-tarde.pdf", synthetic_pdf(f"respuesta {uuid4().hex}"), "application/pdf")})
    annex = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 201, files={"file": ("poi.txt", first, "text/plain")})
    accepted = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Remite", "received": "2026-11-06", "channel": "Correo electrónico",
        "related": [{"letter_id": requested["letter"]["id"], "kind": "responde"}], "attachments": [annex["document_id"]]})
    letter_id, code = accepted["letter"]["id"], accepted["letter"]["paper_code"]
    files = f"{base}/correspondence/{letter_id}/annexes"

    # La carpeta que faltaba: lo nuevo toma el código siguiente; lo que ya estaba solo recupera su ruta
    added = user.call("POST", f"{files}/files", 201, files={"file": ("pei.txt", uuid4().bytes, "text/plain")},
                      data={"path": "Carpeta faltante/P1/pei.txt"})
    assert added["status"] == "agregado" and added["paper_code"] == f"{code}.2"
    again = user.call("POST", f"{files}/files", 201, files={"file": ("poi.txt", first, "text/plain")}, data={"path": "Respuesta/P1/poi.txt"})
    assert again == {"status": "ruta_actualizada", "paper_code": f"{code}.1", "path": "Respuesta/P1/poi.txt"}
    same = user.call("POST", f"{files}/files", 201, files={"file": ("poi.txt", first, "text/plain")}, data={"path": "Respuesta/P1/poi.txt"})
    assert same["status"] == "ya_estaba"
    panel = user.call("GET", files)
    assert [(f["paper_code"], f["path"]) for f in panel["files"] if not f["main"]] == [
        (f"{code}.1", "Respuesta/P1/poi.txt"), (f"{code}.2", "Carpeta faltante/P1/pei.txt")]
    by_code = {f["paper_code"]: f for f in panel["files"]}

    # Reemplazar conserva el código y la carpeta
    replaced = user.call("POST", f"{files}/{by_code[f'{code}.2']['occurrence_id']}/replace", 201,
                         files={"file": ("pei-correcto.txt", uuid4().bytes, "text/plain")})
    assert replaced["paper_code"] == f"{code}.2" and replaced["path"] == "Carpeta faltante/P1/pei-correcto.txt"
    main = by_code[code]["occurrence_id"]

    # Un anexo amplía al principal u otro archivo del mismo documento; sin ciclos y sin que el principal amplíe a otro
    by_code = {f["paper_code"]: f for f in user.call("GET", files)["files"]}
    pei, poi = by_code[f"{code}.2"]["occurrence_id"], by_code[f"{code}.1"]["occurrence_id"]
    user.call("PUT", f"{files}/{poi}/complements", json={"target_id": main})
    user.call("PUT", f"{files}/{pei}/complements", json={"target_id": poi})
    assert "mutuamente" in user.call("PUT", f"{files}/{poi}/complements", 422, json={"target_id": pei})["detail"]
    user.call("PUT", f"{files}/{main}/complements", 422, json={"target_id": poi})
    user.call("PUT", f"{files}/{poi}/complements", 422, json={"target_id": poi})
    links = {f["paper_code"]: f["complements"] for f in user.call("GET", files)["files"]}
    assert links[f"{code}.1"]["paper_code"] == code and links[f"{code}.2"]["paper_code"] == f"{code}.1"
    replaced_poi = user.call("POST", f"{files}/{poi}/replace", 201, files={"file": ("poi-v2.txt", uuid4().bytes, "text/plain")})
    links = {f["paper_code"]: f for f in user.call("GET", files)["files"]}
    assert links[f"{code}.1"]["complements"]["paper_code"] == code  # el reemplazo conserva su vínculo
    assert links[f"{code}.2"]["complements"]["occurrence_id"] == replaced_poi["occurrence_id"]  # y quien lo ampliaba lo sigue
    user.call("PUT", f"{files}/{pei}/complements", json={"target_id": None})
    assert links[f"{code}.1"]["document_id"] != by_code[f"{code}.1"]["document_id"]
    by_code = {f["paper_code"]: f for f in user.call("GET", files)["files"]}
    assert by_code[f"{code}.2"]["complements"] is None
    user.call("POST", f"{files}/{main}/retire", 422)  # el principal no se retira aquí
    user.call("POST", f"{files}/{main}/replace", 422, files={"file": ("x.txt", uuid4().bytes, "text/plain")})

    # Con una relación confirmada no se retira; al devolverla a revisión, sí
    relation = user.call("POST", f"{files}/{by_code[f'{code}.1']['document_id']}/relations", 201, json={
        "request_id": requested["request_id"], "item_id": item, "relation_type": "DIRECTA"})
    poi = by_code[f"{code}.1"]["occurrence_id"]
    assert "confirmadas" in user.call("POST", f"{files}/{poi}/retire", 409)["detail"]
    user.call("POST", f"{files}/review", json={"ids": [relation["id"]], "state": "propuesta"})
    assert user.call("POST", f"{files}/{poi}/retire")["paper_code"] == f"{code}.1"
    assert user.call("GET", f"{base}/request-items/{item}/evidence") == []
    reused = user.call("POST", f"{files}/files", 201, files={"file": ("nuevo.txt", uuid4().bytes, "text/plain")})
    assert reused["paper_code"] == f"{code}.1"  # el código liberado lo toma el siguiente archivo


def test_reading_parts_api(context):
    """PDF que supera READ_PART_MB: partes para lectura en el panel, descarga y expediente ZIP; el original no cambia.
    Requiere la API de pruebas con READ_PART_MB=1; con el límite normal (200 MB) solo verifica que no se dividen."""
    import os
    import time
    import zipfile
    import pymupdf

    user, _, base, _ = context
    with pymupdf.open() as pdf:
        for number in range(10):
            page = pdf.new_page()
            page.insert_text((60, 60), f"Valorización {number + 1} {uuid4().hex}")
            page.insert_image(pymupdf.Rect(60, 80, 500, 520),
                              pixmap=pymupdf.Pixmap(pymupdf.csRGB, 420, 420, os.urandom(420 * 420 * 3), False))
        big = pdf.tobytes()
    draft = user.call("POST", f"{base}/incoming-drafts", 201, files={
        "file": ("carta-expediente.pdf", synthetic_pdf(f"carta {uuid4().hex}"), "application/pdf")})
    accepted = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Remite expediente de obra", "received": "2026-11-06",
        "channel": "Correo electrónico", "related": [], "attachments": []})
    letter_id, code = accepted["letter"]["id"], accepted["letter"]["paper_code"]
    files = f"{base}/correspondence/{letter_id}/annexes"
    added = user.call("POST", f"{files}/files", 201, files={"file": ("expediente-obra.pdf", big, "application/pdf")})
    document = next(f for f in user.call("GET", files)["files"] if f["paper_code"] == added["paper_code"])
    state = user.call("GET", f"{base}/documents/{document['document_id']}/reading-parts")
    if state["state"] == "no_requiere":
        assert document["reading_parts"] is None and len(big) < state["limit_mb"] * 1024 * 1024
        return
    for _ in range(60):
        if state["state"] == "listo":
            break
        time.sleep(1)
        state = user.call("GET", f"{base}/documents/{document['document_id']}/reading-parts")
    assert state["state"] == "listo" and state["pages"] == 10 and len(state["parts"]) >= 2
    assert state["parts"][0]["first"] == 1 and state["parts"][-1]["last"] == 10
    part = user.call("GET", f"{base}/documents/{document['document_id']}/reading-parts/1", raw=True)
    with pymupdf.open(stream=part, filetype="pdf") as piece:
        assert len(piece) == state["parts"][0]["last"]
    assert user.call("GET", f"{base}/documents/{document['document_id']}/source", raw=True) == big  # original intacto
    archive = zipfile.ZipFile(BytesIO(user.call("GET", f"{base}/exports/expediente", raw=True)))
    names = archive.namelist()
    mine = [name for name in names if f"{added['paper_code']} - expediente-obra" in name]
    assert mine and all("_parte-" in name for name in mine) and len(mine) == len(state["parts"])
    assert added["paper_code"] in archive.read("PARTES_PARA_LECTURA.txt").decode("utf-8")


def test_point_evaluation_with_external_ai(context):
    """Evaluación por punto: una conexión MCP fija por auditoría (solo lectura + propuestas; pausar y cambiar clave),
    paquete ZIP, pegar resultado y revisión."""
    from fastapi.testclient import TestClient
    from sigeda.mcp_server import app as mcp_app

    user, _, base, _ = context
    draft = user.call("POST", f"{base}/letter-drafts", 201, files={
        "file": ("oficio.pdf", synthetic_pdf(f"oficio {uuid4().hex}"), "application/pdf")})
    original = user.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Pedido presupuestal", "number": f"{uuid4().hex[:8]}-2026",
        "issued": "2026-11-02", "letter_type": "requerimiento", "requests_info": True, "business_days": 5,
        "points": [{"numeral": "1", "text": "Remitir el PIA y el PIM 2025."}, {"numeral": "2", "text": "Remitir el POI 2025."}]})
    letter_id = original["letter"]["id"]
    items = {item["numeral"]: item["id"] for item in user.call("GET", f"{base}/requests/{original['request_id']}")["items"]}
    # Sin ninguna respuesta no hay qué evaluar: se reitera todo el oficio
    silent = user.call("GET", f"{base}/correspondence/{letter_id}/reiterative")
    assert silent["ready"] and silent["nothing_received"] and all(point["selected"] for point in silent["points"])
    whole = user.call("POST", f"{base}/correspondence/{letter_id}/reiterative", json={"points": [{"id": value} for value in items.values()]})
    assert "Se reitera TODO el oficio" in whole["prompt"] and "3 días hábiles" in whole["prompt"]
    draft = user.call("POST", f"{base}/incoming-drafts", 201, files={
        "file": ("respuesta.pdf", synthetic_pdf(f"respuesta {uuid4().hex}"), "application/pdf")})
    annex = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 201, files={
        "file": ("pia.pdf", synthetic_pdf(f"Presupuesto institucional de apertura PIA 2025 {uuid4().hex}"), "application/pdf")},
        data={"path": "Presupuesto/pia.pdf"})
    answer = user.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Remite", "received": "2026-11-06", "channel": "Correo electrónico",
        "related": [{"letter_id": letter_id, "kind": "responde"}], "attachments": [annex["document_id"]]})
    annex_code = next(entry["paper_code"] for entry in user.call("GET", f"{base}/correspondence/{answer['letter']['id']}/annexes")["files"]
                      if entry["document_id"] == annex["document_id"])

    # Con respuestas y puntos sin evaluar, el reiterativo no se permite
    waiting = user.call("GET", f"{base}/correspondence/{letter_id}/reiterative")
    assert not waiting["ready"] and waiting["unevaluated"] == ["1", "2"] and waiting["evaluated"] == 0
    user.call("POST", f"{base}/correspondence/{letter_id}/reiterative", 409, json={"points": [{"id": items["1"]}]})

    # Sin archivos confirmados no se registra «parcial»; «sin evidencia» sí
    user.call("POST", f"{base}/request-items/{items['1']}/evaluation", 422, json={"coverage": "parcial"})
    user.call("POST", f"{base}/request-items/{items['2']}/evaluation", 201, json={"coverage": "sin_evidencia", "missing": "Todo"})

    # Una sola conexión por auditoría, con dirección fija: crearla otra vez devuelve la misma
    session = user.call("POST", f"{base}/ai-access", 201)
    if not session["active"]:
        session = user.call("POST", f"{base}/ai-access/pause", json={"paused": False})
    assert session["active"] and session["path"].startswith("/mcp/") and session["can_manage"]
    assert user.call("POST", f"{base}/ai-access", 201)["path"] == session["path"]
    assert user.call("GET", f"{base}/ai-access")["path"] == session["path"]
    mcp = TestClient(mcp_app)
    rpc = lambda method, params=None, ident=1: mcp.post(session["path"], json={"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}})
    hello = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "prueba"}}).json()
    assert hello["result"]["serverInfo"]["name"] == "sade-evaluacion"
    assert mcp.post(session["path"], json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    assert {tool["name"] for tool in rpc("tools/list").json()["result"]["tools"]} >= {
        "listar_pedidos", "listar_puntos", "leer_documento", "proponer_evaluacion"}
    tool = lambda name, args=None: rpc("tools/call", {"name": name, "arguments": args or {}}).json()["result"]
    code = original["letter"]["paper_code"]
    assert code in tool("listar_pedidos")["content"][0]["text"]
    assert tool("listar_puntos")["isError"]  # sin indicar el pedido
    assert tool("listar_puntos", {"pedido": "C1.9.999"})["isError"]
    points = tool("listar_puntos", {"pedido": code})
    assert not points["isError"] and "Remitir el PIA" in points["content"][0]["text"]
    assert "Remitir el PIA" in tool("listar_puntos", {"pedido": original["letter"]["number"]})["content"][0]["text"]
    pedido = {"pedido": code}
    listed = tool("listar_documentos", pedido)["content"][0]["text"]
    assert annex_code in listed and "Presupuesto/pia.pdf" in listed and json.loads(listed)["siguiente"] is None
    read = tool("leer_documento", {**pedido, "codigo": annex_code})["content"][0]["text"]
    assert "apertura PIA 2025" in read
    assert "apertura" in tool("buscar_texto", {**pedido, "consulta": "apertura"})["content"][0]["text"]
    assert tool("leer_documento", {**pedido, "codigo": "C9.9.9"})["isError"]
    proposed = tool("proponer_evaluacion", {**pedido, "punto": "1", "completitud": "parcial", "que_falta": "Falta el PIM 2025.",
                                            "limitaciones": "La página 3 es ilegible.",
                                            "sustento": [{"codigo": annex_code, "paginas": "1"}], "razonamiento": "Solo trae el PIA."})
    assert not proposed["isError"]
    # El sustento solo admite códigos del inventario del pedido (aunque no estén vinculados al numeral)
    wrong = tool("proponer_evaluacion", {**pedido, "punto": "2", "completitud": "parcial", "que_falta": "x", "razonamiento": "",
                                         "sustento": [{"codigo": annex_code, "paginas": "1"}, {"codigo": "C2.9.9.9", "paginas": "2"}]})
    assert wrong["isError"] and "C2.9.9.9" in wrong["content"][0]["text"] and "no se guardó" in wrong["content"][0]["text"]
    assert not any(point["proposals"] for point in user.call("GET", f"{base}/correspondence/{letter_id}/evaluation")["points"]
                   if point["numeral"] == "2")
    assert tool("proponer_evaluacion", {**pedido, "punto": "9", "completitud": "parcial", "que_falta": "", "sustento": [],
                                        "razonamiento": ""})["isError"]
    # Otra dirección o una clave alterada no entra
    assert mcp.post(session["path"][:-3] + "xyz", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 404

    view = user.call("GET", f"{base}/correspondence/{letter_id}/evaluation")
    rows = {point["numeral"]: point for point in view["points"]}
    assert rows["1"]["proposals"][0]["coverage"] == "parcial" and rows["1"]["proposals"][0]["origin"] == "mcp"
    assert rows["1"]["proposals"][0]["limitations"] == "La página 3 es ilegible."
    assert rows["2"]["assessment"]["coverage"] == "sin_evidencia"
    assert view["access"]["calls"] >= 6 and view["access"]["path"] == session["path"]

    # Aceptar la propuesta exige un archivo confirmado para el punto
    proposal_id = rows["1"]["proposals"][0]["id"]
    user.call("POST", f"{base}/request-items/{items['1']}/evaluation", 422, json={"coverage": "parcial", "proposal_id": proposal_id})
    user.call("POST", f"{base}/correspondence/{answer['letter']['id']}/annexes/{annex['document_id']}/relations", 201, json={
        "request_id": original["request_id"], "item_id": items["1"], "relation_type": "PARCIAL"})
    accepted = user.call("POST", f"{base}/request-items/{items['1']}/evaluation", 201, json={
        "coverage": "parcial", "missing": "Falta el PIM 2025 (corregido por el auditor).", "proposal_id": proposal_id,
        "citations": [{"codigo": annex_code, "paginas": "1"}]})
    assert accepted["origin"] == "ia_externa_revisada" and accepted["number"] == 1
    user.call("POST", f"{base}/request-items/{items['1']}/evaluation", 409, json={"coverage": "parcial", "proposal_id": proposal_id})

    # Reiterativo: con los dos puntos evaluados e incompletos se prepara un solo oficio con ambos
    path = f"{base}/correspondence/{letter_id}/reiterative"
    ready = user.call("GET", path)
    assert ready["ready"] and not ready["nothing_received"] and [point["numeral"] for point in ready["points"]] == ["1", "2"]
    assert [entry["paper_code"] for entry in ready["answers"]] == [answer["letter"]["paper_code"]]
    both = user.call("POST", path, json={"days": 4, "points": [
        {"id": items["2"], "missing": "Todo"},
        {"id": items["1"], "missing": "Falta el PIM 2025.", "office": "Subgerencia de Presupuesto", "extension": "Incluir el PIM 2026."}]})
    text = both["prompt"]
    assert both["points"] == 2 and text.index("NUMERAL 1") < text.index("NUMERAL 2") and "4 días hábiles" in text
    assert "Subgerencia de Presupuesto" in text and "por sugerir" in text and "Incluir el PIM 2026." in text and annex_code in text
    only = user.call("POST", path, json={"points": [{"id": items["1"], "missing": "Falta el PIM 2025."}]})["prompt"]
    assert "NUMERAL 2" not in only and "AMPLIACIÓN" not in only
    user.call("POST", path, 422, json={"points": [{"id": annex["document_id"]}]})
    # Un punto completo ya no se puede reiterar
    user.call("POST", f"{base}/request-items/{items['1']}/evaluation", 201, json={"coverage": "completa"})
    assert [point["numeral"] for point in user.call("GET", path)["points"]] == ["2"]
    user.call("POST", path, 422, json={"points": [{"id": items["1"]}]})

    # Pausada, la IA no entra; reanudada, entra con la misma dirección; con la clave cambiada, la anterior ya no sirve
    assert not user.call("POST", f"{base}/ai-access/pause", json={"paused": True})["active"]
    assert rpc("ping").status_code == 404
    assert user.call("POST", f"{base}/ai-access/pause", json={"paused": False})["path"] == session["path"]
    assert rpc("ping").status_code == 200
    rotated = user.call("POST", f"{base}/ai-access/rotate")
    assert rotated["path"] != session["path"] and rotated["key_version"] == session["key_version"] + 1
    assert rpc("ping").status_code == 404
    assert mcp.post(rotated["path"], json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 200

    # Paquete ZIP de respaldo y «Pegar resultado de la IA»
    package = user.call("GET", f"{base}/correspondence/{letter_id}/evaluation/package", raw=True)
    with zipfile.ZipFile(BytesIO(package)) as archive:
        names = archive.namelist()
        assert "INSTRUCCIONES.txt" in names and "MATRIZ.csv" in names
        assert any(name.startswith(f"DOCUMENTOS/{annex_code}") and name.endswith(".texto.txt") for name in names)
        assert "Remitir el POI 2025." in archive.read("MATRIZ.csv").decode("utf-8-sig")
    pasted = "Resultado:\n```json\n" + '[{"punto": "2", "completitud": "sin_evidencia", "que_falta": "No remitió el POI.", "sustento": []},' \
             ' {"punto": "7", "completitud": "completa"},' \
             ' {"punto": "1", "completitud": "parcial", "sustento": [{"codigo": "C2.9.9.9", "paginas": "1"}]}]\n```'
    imported = user.call("POST", f"{base}/correspondence/{letter_id}/evaluation/import", json={"text": pasted})
    assert imported["created"] == 1 and "7" in imported["problems"][0] and "C2.9.9.9" in imported["problems"][1]
    user.call("POST", f"{base}/correspondence/{letter_id}/evaluation/import", 422, json={"text": "sin tabla"})
    pending = user.call("GET", f"{base}/correspondence/{letter_id}/evaluation")
    pasted_proposal = next(point for point in pending["points"] if point["numeral"] == "2")["proposals"][0]
    assert pasted_proposal["origin"] == "paquete"
    user.call("POST", f"{base}/assessment-proposals/{pasted_proposal['id']}/discard")
    user.call("POST", f"{base}/assessment-proposals/{pasted_proposal['id']}/discard", 409)


def test_ai_costs_dashboard(context):
    """Costos de IA: cada consulta queda anotada (también las fallidas), solo la administración la ve y se expresa en soles
    con el tipo de cambio del día o el último publicado antes."""
    from datetime import datetime
    from sigeda.costos import LIMA
    from sqlalchemy import create_engine, func, select, text
    from sigeda import models as m
    from sigeda.config import Session
    from sigeda.costos import Meter, record

    admin, other, base, _ = context
    audit_id = base.split("/")[-1]
    today = datetime.now(LIMA).date()
    with create_engine(os.environ["ADMIN_DATABASE_URL"]).begin() as db:  # tipos de cambio sintéticos (sin consultar al BCRP)
        for days in range(1, 12):
            db.execute(text("INSERT INTO exchange_rates (day, rate, source) VALUES (:day, 3.5, 'prueba') "
                            "ON CONFLICT (day) DO UPDATE SET rate = 3.5, source = 'prueba'"), {"day": today - timedelta(days=days)})
        db.execute(text("DELETE FROM exchange_rates WHERE day >= :day"), {"day": today})  # hoy aún no publicado
    cost = record(Meter(audit_id, None, "oficio_emitido", None, "oficio.pdf", 3), "claude-haiku-5-5-20261001",
                  1_000_000, 100_000, "req_prueba")
    assert cost == 0.15  # 1 M de entrada a US$ 0,10 + 100 mil de salida a US$ 0,50 (modelo con sufijo de versión)
    assert record(Meter(audit_id, None, "anexo_puntos", None, "C2.1.1.1 anexo.pdf"), "claude-opus-5-5", error="Sin conexión") == 0
    with Session.begin() as db:  # sin contexto de administración, la base no deja leer los costos (RLS)
        assert db.scalar(select(func.count()).select_from(m.AIUsage)) == 0

    other.call("GET", "/admin/ai-costs", 403)
    data = admin.call("GET", f"/admin/ai-costs?desde={today}&auditoria={audit_id}")
    assert data["totals"]["calls"] == 2 and data["totals"]["failed"] == 1 and data["totals"]["pages"] == 3
    assert data["totals"]["cost_usd"] == pytest.approx(0.15) and data["totals"]["cost_pen"] == pytest.approx(0.525)
    assert {entry["label"] for entry in data["by_action"]} == {"Leer oficio emitido", "Relacionar anexo con los puntos"}
    assert {entry["label"] for entry in data["by_model"]} == {"Haiku 5.5", "Opus 5.5"}
    assert data["by_user"][0]["label"] == "Proceso automático" and data["exchange"]["rate"] == 3.5
    read = next(item for item in data["items"] if item["ok"])
    assert (read["rate"], read["cost_pen"], read["request_id"]) == (3.5, pytest.approx(0.525), "req_prueba")
    assert next(item for item in data["items"] if not item["ok"])["error"] == "Sin conexión"
    admin.call("GET", f"/admin/ai-costs?desde={today}&hasta={today - timedelta(days=1)}", 422)

    sheet = load_workbook(BytesIO(admin.call("GET", f"/admin/ai-costs.xlsx?desde={today}&auditoria={audit_id}", raw=True)))["COSTOS_IA"]
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0][9:12] == ("Costo US$", "Tipo de cambio SBS venta (BCRP)", "Costo S/") and len(rows) == 3


class SessionAPI(API):
    """Cliente con una sesión ya abierta (cuenta nueva que cambió su contraseña temporal)."""

    def __init__(self, client, token):
        self.client, self.token = client, token


def new_account(chief, name):
    code = f"QA-{uuid4().hex[:8]}"
    email = f"{code.lower()}@entidad.test"
    created = chief.call("POST", "/admin/users", 201, json={"email": email, "name": name, "cgr_code": code, "career": "Economía"})
    client = chief.client
    token = client.post("/auth/login", json={"email": email, "password": created["temporary_password"]}).json()["token"]
    changed = client.post("/auth/password", headers={"Authorization": f"Bearer {token}"},
                          json={"current": created["temporary_password"], "new": "Comision-Control#2026"})
    assert changed.status_code == 200
    return created["user"]["id"], SessionAPI(client, changed.json()["token"])


def test_corrections_by_chief_and_incoming_links(context):
    """Los integrantes registran y solicitan; jefatura, supervisión o administración corrigen (15/12/2026). Un recibido
    registrado sin vínculo se vincula después en «Corregir datos», con su pedido de ampliación."""
    admin, _, _, _ = context  # jefe@sigeda.demo es administrador; aquí NO integra la comisión
    chief_id, _ = new_account(admin, "JEFE DE PRUEBA")
    member_id, member = new_account(admin, "INTEGRANTE DE PRUEBA")
    people = {entry["email"]: entry["id"] for entry in admin.call("GET", "/people")}
    audit = admin.call("POST", "/audits", 201, json={"name": "Correcciones", "entity": "Entidad ficticia", "period": "2026",
                                                     "commission": {"supervisor_id": people["supervisor@sigeda.demo"],
                                                                    "chief_id": chief_id, "member_ids": [member_id]}})
    base = f"/audits/{audit['id']}"
    mine = next(entry for entry in admin.call("GET", "/audits") if entry["id"] == audit["id"])
    assert mine["role"] == "admin" and mine["can_correct"]
    theirs = next(entry for entry in member.call("GET", "/audits") if entry["id"] == audit["id"])
    assert theirs["role"] == "integrante" and not theirs["can_correct"]

    # El integrante registra el oficio con su punto y la respuesta de la entidad, que quedó sin vincular
    draft = member.call("POST", f"{base}/letter-drafts", 201, files={
        "file": ("pedido.pdf", synthetic_pdf(f"pedido {uuid4().hex}"), "application/pdf")})
    requested = member.call("POST", f"{base}/letter-drafts/{draft['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Pedido", "number": f"{uuid4().hex[:8]}-2026", "issued": "2026-11-02",
        "letter_type": "requerimiento", "requests_info": True, "business_days": 5, "notified": "2026-11-02",
        "channel": "SGD virtual", "points": [{"numeral": "1", "text": "Remitir el POI."}]})
    oficio, request_id = requested["letter"]["id"], requested["request_id"]
    item = member.call("GET", f"{base}/requests/{request_id}")["items"][0]["id"]
    draft = member.call("POST", f"{base}/incoming-drafts", 201, files={
        "file": ("carta.pdf", synthetic_pdf(f"carta {uuid4().hex}"), "application/pdf")})
    annex = member.call("POST", f"{base}/incoming-drafts/{draft['id']}/attachments", 201,
                        files={"file": ("poi.txt", uuid4().bytes, "text/plain")})
    received = member.call("POST", f"{base}/incoming-drafts/{draft['id']}/accept", 201, json={
        "entity": "Entidad ficticia", "subject": "Remite información", "received": "2026-11-09", "channel": "Correo electrónico",
        "related": [], "attachments": [annex["document_id"]]})
    letter, code = received["letter"]["id"], received["letter"]["paper_code"]
    files = f"{base}/correspondence/{letter}/annexes"
    assert member.call("GET", files)["requests"] == []

    sheet = member.call("GET", f"{base}/correspondence/{letter}")
    correction = {key: sheet[key] for key in ("kind", "number", "issued", "entity", "unit", "reference", "subject", "comment")}
    # El integrante no corrige: lo solicita; tampoco atiende solicitudes
    assert "Solicitar corrección" in member.call("PUT", f"{base}/correspondence/{letter}", 403, json={
        **correction, "links": [{"letter_id": oficio, "kind": "responde"}], "reason": "Faltó el vínculo"})["detail"]
    asked = member.call("POST", f"{base}/correspondence/{letter}/correction-requests", 201,
                        json={"text": f"No quedó vinculado como respuesta del {requested['letter']['paper_code']}."})
    member.call("POST", f"{base}/correction-requests/{asked['id']}/resolve", 403, json={})
    pending = admin.call("GET", f"{base}/correction-requests")
    assert [(entry["id"], entry["requester"], entry["letter"]["paper_code"]) for entry in pending] == [
        (asked["id"], "INTEGRANTE DE PRUEBA", code)]

    # La administración (sin integrar la comisión) vincula la respuesta y el pedido de ampliación; el código no cambia
    admin.call("PUT", f"{base}/correspondence/{letter}", 422, json={
        **correction, "links": [{"letter_id": oficio, "kind": "responde"}], "requested_days": 5, "reason": "Faltó el vínculo"})
    fixed = admin.call("PUT", f"{base}/correspondence/{letter}", json={
        **correction, "links": [{"letter_id": oficio, "kind": "responde"}, {"letter_id": oficio, "kind": "solicita_ampliacion"}],
        "requested_days": 5, "reason": "Faltó el vínculo al registrar"})
    assert fixed["paper_code"] == code and fixed["requested_days"] == 5
    assert sorted(entry["relation"] for entry in fixed["related"]) == ["responde", "solicita_ampliacion"]
    change = next(entry for entry in fixed["history"] if entry["action"] == "comunicacion_corregida")["details"]["changes"]
    assert change["related"]["antes"] == [] and change["requested_days"] == {"antes": None, "ahora": 5}
    detail = admin.call("GET", f"{base}/requests/{request_id}")
    assert detail["deadline"] == "ampliacion_pedida" and detail["extension_pending"]["requested_days"] == 5
    asked_at = detail["extension_pending"]["created"]
    fixed = admin.call("PUT", f"{base}/correspondence/{letter}", json={
        **correction, "links": [{"letter_id": oficio, "kind": "responde"}, {"letter_id": oficio, "kind": "solicita_ampliacion"}],
        "requested_days": 7, "reason": "Pidió 7 días"})
    detail = admin.call("GET", f"{base}/requests/{request_id}")
    assert detail["extension_pending"]["requested_days"] == 7 and detail["extension_pending"]["created"] == asked_at
    assert [entry["id"] for entry in member.call("GET", files)["requests"]] == [request_id]

    # Relaciones confirmadas: el integrante las crea, pero no las cambia, ni retira o reemplaza anexos
    document = next(entry for entry in member.call("GET", files)["files"] if not entry["main"])
    relation = member.call("POST", f"{files}/{document['document_id']}/relations", 201, json={
        "request_id": request_id, "item_id": item, "relation_type": "DIRECTA"})
    member.call("PUT", f"{files}/relations/{relation['id']}", 403, json={
        "request_id": request_id, "item_id": item, "relation_type": "PARCIAL"})
    member.call("POST", f"{files}/review", 403, json={"ids": [relation["id"]], "state": "propuesta"})
    member.call("POST", f"{files}/relations/clear", 403)
    member.call("POST", f"{files}/{document['occurrence_id']}/retire", 403)
    member.call("POST", f"{files}/{document['occurrence_id']}/replace", 403, files={"file": ("otro.txt", uuid4().bytes, "text/plain")})

    # Quitar el oficio que responde exige quitar antes las relaciones confirmadas de sus anexos
    unlink = {**correction, "links": [], "reason": "No respondía a ese oficio"}
    assert "Quitar todas las relaciones" in admin.call("PUT", f"{base}/correspondence/{letter}", 409, json=unlink)["detail"]
    assert admin.call("POST", f"{files}/relations/clear")["confirmed"] == 1
    unlinked = admin.call("PUT", f"{base}/correspondence/{letter}", json=unlink)
    assert unlinked["related"] == [] and unlinked["requested_days"] is None
    detail = admin.call("GET", f"{base}/requests/{request_id}")
    assert detail["extension_pending"] is None and detail["deadline"] != "ampliacion_pedida"

    # La solicitud se atiende con una nota y queda en el historial
    done = admin.call("POST", f"{base}/correction-requests/{asked['id']}/resolve", json={"resolution": "Se corrigió el vínculo."})
    assert done["status"] == "atendida" and done["resolver"]
    admin.call("POST", f"{base}/correction-requests/{asked['id']}/resolve", 409, json={})
    assert admin.call("GET", f"{base}/correction-requests") == []
    actions = [entry["action"] for entry in admin.call("GET", f"{base}/correspondence/{letter}")["history"]]
    assert "correccion_solicitada" in actions and "correccion_atendida" in actions


def test_mcp_delivers_originals_without_indexing(context, monkeypatch):
    """La IA externa lee la evidencia desde el original aunque SADE no la haya leído (expediente de demostración):
    índice del pedido, Excel por hoja y rango, PDF escaneado como imagen, original incrustado y enlace temporal."""
    import base64
    import io
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session as DbSession
    from sigeda import demo_evaluacion
    from sigeda.mcp_server import app as mcp_app

    monkeypatch.setenv("SIGEDA_MCP_URL", "https://sade.prueba")
    admin, _, base, _ = context
    template = next(entry for entry in admin.call("GET", "/audits") if base.endswith(entry["id"]))["code"]
    with DbSession(create_engine(os.environ["ADMIN_DATABASE_URL"])) as db, db.begin():
        code = demo_evaluacion.create(db, template, name=f"Demostración MCP {uuid4().hex[:6]}")
    demo = next(entry for entry in admin.call("GET", "/audits") if entry["code"] == code)
    demo_base = f"/audits/{demo['id']}"
    session = admin.call("POST", f"{demo_base}/ai-access", 201)
    mcp = TestClient(mcp_app)
    call = lambda name, **args: mcp.post(session["path"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                                 "params": {"name": name, "arguments": args}}).json()["result"]
    data = lambda result: json.loads(result["content"][0]["text"])
    names = {tool["name"] for tool in mcp.post(session["path"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()["result"]["tools"]}
    assert {"indice_pedido", "obtener_documento", "leer_paginas", "leer_excel"} <= names
    pedido = data(call("listar_pedidos"))[0]["pedido"]

    # Índice: numerales con su texto, respuestas e inventario completo; nada leído aún por SADE
    index = data(call("indice_pedido", pedido=pedido))
    seventh = next(point for point in index["numerales"] if point["PUNTO"] == "7")
    assert "OEI" in seventh["TEXTO_SOLICITADO"] and seventh["ARCHIVOS_RELACIONADOS"][0]["ESTADO_VALIDACION"] == "CONFIRMADA"
    assert index["archivos"]["total"] == 6 and index["archivos"]["inventario_completo"] and index["archivos"]["siguiente"] is None
    files = {entry["NOMBRE_ORIGINAL"]: entry for entry in index["archivos"]["lista"]}
    assert len(index["respuestas"]) == 1
    assert all(entry["TEXTO_EN_SADE"].startswith("0 fragmento") for entry in files.values())
    excel, scan = files["POI_2024_articulacion.xlsx"]["ID_DOCUMENTO"], files["Mapa_de_procesos_escaneado.pdf"]
    assert scan["SIN_VINCULAR_A_PUNTO"] and files["POI_2024_articulacion.xlsx"]["RELACIONES"][0]["PUNTO"] == "7"
    oficio = files[next(name for name in files if name.startswith("Oficio 900"))]["ID_DOCUMENTO"]

    # Un chat por punto: índice del numeral 7 con el oficio, lo pedido y los archivos por grupo (relacionados primero)
    assert "indice_punto" in names
    by_point = data(call("indice_punto", pedido=pedido, punto="7"))
    assert "OEI" in by_point["numeral"]["TEXTO_SOLICITADO"] and by_point["pedido"]["codigo"] == pedido
    groups = {entry["grupo"]: entry["archivos"] for entry in by_point["grupos"]}
    assert groups == {"OFICIO_DEL_PEDIDO": 1, "RELACIONADO_AL_PUNTO": 1, "SIN_RELACIONAR": 3, "RELACIONADO_A_OTRO_PUNTO": 1}
    listed = by_point["archivos"]["lista"]
    assert by_point["archivos"]["siguiente"] is None and len(listed) == 6
    assert [entry["GRUPO"] for entry in listed][:2] == ["OFICIO_DEL_PEDIDO", "RELACIONADO_AL_PUNTO"]
    assert listed[1]["ID_DOCUMENTO"] == excel and listed[1]["RELACION_CON_ESTE_PUNTO"][0]["ESTADO_VALIDACION"] == "CONFIRMADA"
    assert listed[-1]["GRUPO"] == "RELACIONADO_A_OTRO_PUNTO" and listed[-1]["RELACIONADO_CON_PUNTOS"] == ["2"]
    assert scan["ID_DOCUMENTO"] in {entry["ID_DOCUMENTO"] for entry in listed if entry["GRUPO"] == "SIN_RELACIONAR"}
    assert call("indice_punto", pedido=pedido, punto="99")["isError"]

    # Copias en ChatGPT: tarjeta (recurso MCP Apps) con el código SADE en el nombre y descarga permitida desde otro origen
    rpc = lambda method, **params: mcp.post(session["path"], json={"jsonrpc": "2.0", "id": 1, "method": method,
                                                                    "params": params}).json()
    tools = {tool["name"]: tool for tool in rpc("tools/list")["result"]["tools"]}
    widget_uri = tools["guardar_copias"]["_meta"]["ui"]["resourceUri"]
    assert rpc("initialize", protocolVersion="2025-06-18")["result"]["capabilities"]["resources"] is not None
    assert [entry["uri"] for entry in rpc("resources/list")["result"]["resources"]] == [widget_uri]
    widget = rpc("resources/read", uri=widget_uri)["result"]["contents"][0]
    assert widget["mimeType"] == "text/html;profile=mcp-app" and "Guardar seleccionados en Biblioteca" in widget["text"]
    assert all(step in widget["text"] for step in ("'ui/initialize'", "'ui/notifications/initialized'", "'ui/notifications/tool-result'",
                                                   "'2026-01-26'", "openai().uploadFile(new File(", "{ library: true }",
                                                   "openai().selectFiles()", "Reintentar solo los fallidos"))
    assert widget["_meta"]["ui"]["csp"]["connectDomains"] == ["https://sade.prueba"]
    assert "error" in rpc("resources/read", uri="ui://otro")
    copies = call("guardar_copias", pedido=pedido, codigos=[excel.lower(), scan["ID_DOCUMENTO"], "C9.9.9"])
    chosen = copies["structuredContent"]["archivos"]
    assert [entry["codigo"] for entry in chosen] == [excel, scan["ID_DOCUMENTO"]]
    assert chosen[1]["nombre_copia"] == f"{scan['ID_DOCUMENTO']} - Mapa_de_procesos_escaneado.pdf"
    assert chosen[1]["tipo"] == "application/pdf" and "C9.9.9" in copies["structuredContent"]["problemas"][0]
    fetched = mcp.get(chosen[1]["enlace"].removeprefix("https://sade.prueba"), headers={"Origin": "https://x.oaiusercontent.com"})
    assert fetched.status_code == 200 and fetched.headers["access-control-allow-origin"] == "*"
    assert fetched.content[:4] == b"%PDF" and len(fetched.content) == chosen[1]["bytes"]
    assert mcp.options(chosen[1]["enlace"].removeprefix("https://sade.prueba")).status_code == 204
    by_numeral = call("guardar_copias", pedido=pedido, punto="7")["structuredContent"]
    assert [entry["codigo"] for entry in by_numeral["archivos"]] == [excel] and by_numeral["punto"] == "7"
    assert call("guardar_copias", pedido=pedido)["isError"]
    # obtener_documento también entrega sus datos estructurados (la tarjeta pide ahí el enlace vigente)
    assert call("obtener_documento", pedido=pedido, codigo=excel, forma="enlace")["structuredContent"]["enlace"].startswith("https://sade.prueba/mcp/archivo/")
    # La hoja PUNTOS del Excel índice tiene la misma clasificación
    book = load_workbook(BytesIO(admin.call("GET", f"{demo_base}/exports/indice", raw=True)), read_only=True)
    sheet = list(book["PUNTOS"].iter_rows(values_only=True))
    header_at = sheet[0].index("PUNTO")
    header, seventh_row = sheet[0], next(row for row in sheet[1:] if row[header_at] == "7")
    row7 = dict(zip(header, seventh_row, strict=True))
    assert row7["ID_PEDIDO"] == pedido and row7["ARCHIVOS_RELACIONADOS"].startswith(f"{excel} (")
    assert row7["ARCHIVOS_DEL_PEDIDO_SIN_RELACIONAR"] == 3 and row7["ARCHIVOS_DE_OTROS_PUNTOS"] == 1
    assert row7["ID_PUNTO"] == f"{pedido}#7"
    assert row7["CONSULTA_MCP"] == f"indice_punto pedido={pedido} punto=7"

    # Excel pendiente de indexación: hojas, búsqueda en TODAS las columnas (JQ4 está más allá de la 200) y rango
    assert "POI 2024" in [sheet["hoja"] for sheet in data(call("leer_excel", pedido=pedido, codigo=excel))["hojas"]]
    found = data(call("leer_excel", pedido=pedido, codigo=excel, buscar="Código"))
    assert found["busqueda_completa"] and found["siguiente"] is None
    assert {(cell["hoja"], cell["celda"]) for cell in found["encontradas"]} >= {("POI 2024", "A4"), ("POI 2024", "C4"), ("POI 2024", "E4")}
    far = data(call("leer_excel", pedido=pedido, codigo=excel, buscar="Activo AO"))
    assert [cell["celda"] for cell in far["encontradas"]] == ["JQ4"] and far["busqueda_completa"]
    nothing = data(call("leer_excel", pedido=pedido, codigo=excel, buscar="no existe en el libro"))
    assert nothing["encontradas"] == "Sin coincidencias" and nothing["busqueda_completa"]
    window = data(call("leer_excel", pedido=pedido, codigo=excel, hoja="POI 2024", rango="A4:I11"))
    rows = window["celdas_por_fila"]
    assert rows[1]["E5"] == "AOI00012345" and "I7" not in rows[3] and window["rango_completo"]  # una AOI sin presupuesto
    assert call("leer_excel", pedido=pedido, codigo=excel, hoja="POI 2024", rango="E11:A4")["isError"]

    # PDF escaneado: sin texto digital en la p. 3; se entrega como imagen. Rangos invertidos se rechazan.
    pages = data(call("leer_paginas", pedido=pedido, codigo=scan["ID_DOCUMENTO"], desde=3, hasta=3))
    assert pages["escaneadas_sin_texto"] == [3] and pages["siguiente"] == {"herramienta": "leer_paginas",
                                                                            "codigo": scan["ID_DOCUMENTO"], "desde": 4}
    images = call("leer_paginas", pedido=pedido, codigo=scan["ID_DOCUMENTO"], desde=3, hasta=3, modo="imagen")["content"]
    picture = next(part for part in images if part["type"] == "image")
    assert picture["mimeType"] == "image/jpeg" and base64.b64decode(picture["data"])[:2] == b"\xff\xd8"
    assert json.loads(images[0]["text"])["entregado"] == {"desde": 3, "hasta": 3}
    reversed_range = call("leer_paginas", pedido=pedido, codigo=scan["ID_DOCUMENTO"], desde=4, hasta=2)
    assert reversed_range["isError"] and "invertido" in reversed_range["content"][0]["text"]
    letter_text = data(call("leer_paginas", pedido=pedido, codigo=oficio))
    full_letter = letter_text["paginas"][0]["texto"]
    assert "7. Plan Operativo Institucional" in full_letter and letter_text["documento_completo"]

    # Límites aplicados ANTES de serializar: siempre JSON válido, con registros enteros y cómo continuar
    from sigeda import mcp_archivos, mcp_server
    monkeypatch.setattr(mcp_archivos, "TEXT_BUDGET", 400)
    monkeypatch.setattr(mcp_archivos, "RESPONSE_BUDGET", 9000)
    pieces, step = [], {"desde": 1}
    for _ in range(60):  # cada tramo avanza; nunca un bucle sin fin
        if not step:
            break
        part = data(call("leer_paginas", pedido=pedido, codigo=oficio, **{k: v for k, v in step.items() if k in ("desde", "desde_caracter")}))
        pieces.append(part["paginas"][0]["texto"])
        step = part["siguiente"]
    else:
        raise AssertionError(f"La continuación no terminó: {step}")
    assert len(pieces) > 1 and "".join(pieces) == full_letter  # la página que no cabe llega por tramos, sin perder texto
    codes, step = [], {"desde": 1}
    for _ in range(60):  # cada tramo avanza; nunca un bucle sin fin
        if not step:
            break
        part = data(call("indice_pedido", pedido=pedido, desde=step["desde"]))
        codes += [entry["ID_DOCUMENTO"] for entry in part["archivos"]["lista"]]
        step = part["archivos"]["siguiente"]
    else:
        raise AssertionError(f"La continuación no terminó: {step}")
    assert len(codes) == 6 == len(set(codes))
    cells, step = {}, {"rango": "A1:I12"}
    for _ in range(60):  # cada tramo avanza; nunca un bucle sin fin
        if not step:
            break
        part = data(call("leer_excel", pedido=pedido, codigo=excel, hoja="POI 2024", rango=step["rango"]))
        for row in part["celdas_por_fila"] if isinstance(part["celdas_por_fila"], list) else []:
            cells.update(row)
        step = part["siguiente"]
    else:
        raise AssertionError(f"La continuación no terminó: {step}")
    assert cells["E5"] == "AOI00012345" and cells["E11"] == "AOI00012362" and "I7" not in cells
    monkeypatch.setattr(mcp_archivos, "MAX_MATCHES", 2)
    first = data(call("leer_excel", pedido=pedido, codigo=excel, hoja="POI 2024", buscar="AOI"))
    assert not first["busqueda_completa"] and first["siguiente"]["rango"].startswith("A")
    assert isinstance(first["encontradas"], list) and first["encontradas"]
    seen, step = {cell["celda"] for cell in first["encontradas"]}, first["siguiente"]
    for _ in range(60):
        if not step:
            break
        part = data(call("leer_excel", pedido=pedido, codigo=excel, hoja="POI 2024", buscar="AOI", rango=step["rango"]))
        seen |= {cell["celda"] for cell in part["encontradas"]} if isinstance(part["encontradas"], list) else set()
        step = part["siguiente"]
    else:
        raise AssertionError("La búsqueda no terminó")
    assert part["busqueda_completa"] and {"E5", "E11"} <= seen
    huge = mcp_server.text_result({"x": "a" * (mcp_server.MAX_RESPONSE + 10)})
    assert huge["isError"] and "No se entregó nada recortado" in huge["content"][0]["text"]
    monkeypatch.undo()
    monkeypatch.setenv("SIGEDA_MCP_URL", "https://sade.prueba")

    # Original: incrustado y con enlace individual que se anula al pausar la conexión
    original = call("obtener_documento", pedido=pedido, codigo=excel)["content"]
    blob = next(part for part in original if part["type"] == "resource")["resource"]["blob"]
    assert load_workbook(io.BytesIO(base64.b64decode(blob)))["POI 2024"]["E4"].value == "Código AOI"
    link = next(part for part in original if part["type"] == "resource_link")["uri"]
    path = link.removeprefix("https://sade.prueba")
    downloaded = mcp.get(path)
    assert downloaded.status_code == 200 and downloaded.content == base64.b64decode(blob)
    assert mcp.get(path[:-3] + "xyz").status_code == 404
    assert call("leer_excel", pedido=pedido, codigo="C9.9.9")["isError"]

    # Sustento: solo códigos del inventario; un archivo sin vincular al numeral sí vale
    bad = call("proponer_evaluacion", pedido=pedido, punto="7", completitud="parcial", que_falta="x", razonamiento="",
               sustento=[{"codigo": "C2.9.9.99", "paginas": "1"}])
    assert bad["isError"] and "C2.9.9.99" in bad["content"][0]["text"]
    good = call("proponer_evaluacion", pedido=pedido, punto="8", completitud="parcial", que_falta="Falta la resolución.",
                razonamiento="", sustento=[{"codigo": scan["ID_DOCUMENTO"].lower(), "paginas": "3"}])
    assert not good["isError"]
    pending = {point["punto"]: point["propuestas_pendientes"] for point in data(call("listar_puntos", pedido=pedido))["puntos"]}
    assert pending["7"] == 0 and pending["8"] == 1
    admin.call("POST", f"{demo_base}/ai-access/pause", json={"paused": True})
    assert mcp.get(path).status_code == 404


def test_audit_questions(context, monkeypatch):
    """Preguntas de auditoría: Opus (simulado) elige en el índice, el auditor ajusta y ChatGPT lee lo aprobado por el MCP."""
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session as DbSession
    from sigeda import demo_evaluacion, main, mcp_server, preguntas

    monkeypatch.setenv("SIGEDA_MCP_URL", "https://sade.prueba")
    admin, _, base, _ = context
    template = next(entry for entry in admin.call("GET", "/audits") if base.endswith(entry["id"]))["code"]
    with DbSession(create_engine(os.environ["ADMIN_DATABASE_URL"])) as db, db.begin():
        code = demo_evaluacion.create(db, template, name=f"Demostración MCP preguntas {uuid4().hex[:6]}")
    demo = f"/audits/{next(entry for entry in admin.call('GET', '/audits') if entry['code'] == code)['id']}"
    question = admin.call("POST", f"{demo}/questions", 201, json={"text": "¿El POI 2024 se alinea con los objetivos del PEI?"})
    assert question["code"] == "P1" and question["analysis"] is None and question["index"]["estimate"]["advanced"]["first_usd"] > question["index"]["estimate"]["standard"]["first_usd"]
    assert admin.call("POST", f"{demo}/questions", 201, json={"text": "Segunda pregunta de prueba"})["code"] == "P2"

    seen = {}

    def fake(content, system, schema, model, meter, max_tokens):
        text = system[1]["text"]
        seen.update(text=text, cached=system[1]["cache_control"], model=model, question=content[0]["text"], action=meter.action)
        points = [line[1:line.index("]")] for line in text.split("</puntos>")[0].splitlines() if line.startswith("[")]
        codes = [line[1:line.index("]")] for line in text.split("<documentos>")[1].splitlines() if line.startswith("[")]
        return ({"interpretacion": "Alineamiento del POI con el PEI.", "puntos": [{"id_punto": points[0], "motivo": "Pide el POI."},
                                                                                  {"id_punto": "C9.9.9#1", "motivo": "inventado"}],
                 "documentos": [{"codigo": value, "prioridad": "imprescindible", "motivo": "Sustenta."} for value in [*(codes[1:] if model == preguntas.MODELS["advanced"] else codes[:-1]), codes[1], "C9.9.9"]],
                 "vacios": [{"aspecto": "Aprobación", "que_pedir": "La resolución."}],
                 "complejidad": {"nivel": "alta", "motivo": "Cruza dos planes."}},
                {"model": model, "cost_usd": 0.25, "input_tokens": 100, "output_tokens": 10, "cache_read_tokens": 0})

    monkeypatch.setattr(preguntas, "ask", fake)
    monkeypatch.setattr(preguntas, "ai_available", lambda: True)
    api = TestClient(main.app)
    api.headers["Authorization"] = f"Bearer {admin.token}"
    path = f"/api/v1{demo}/questions/{question['id']}"
    result = api.post(f"{path}/analyze", json={}).json()
    analysis = result["analysis"]
    assert seen["cached"] == {"type": "ephemeral"} and seen["model"] == preguntas.MODELS["standard"] == "claude-sonnet-5-5" and "POI 2024" in seen["question"]
    assert "SHA" not in seen["text"] and seen["action"] == "pregunta_auditoria"
    # Los códigos inventados o repetidos se descartan; lo que no tiene descripción llega sin marcar
    assert len(analysis["points"]) == 1 and len({entry["code"] for entry in analysis["documents"]}) == len(analysis["documents"])
    assert all(entry["selected"] == bool(entry["description"]) for entry in analysis["documents"])
    assert {entry["group"] for entry in analysis["documents"]} <= {"B", "C"} and analysis["gaps"][0]["ask"] == "La resolución."
    assert result["usage"]["total_usd"] == 0.25 and not result["stale"]
    again = api.post(f"{path}/analyze", json={}).json()
    assert again["usage"]["total_usd"] == 0.5 and again["usage"]["runs"] == 2
    assert again["index"]["estimate"]["standard"]["warm"] and not again["index"]["estimate"]["advanced"]["warm"]  # memoria por modelo
    # La revisión de Opus no toca la lista: señala lo que agrega y lo que no eligió
    assert again["suggest_advanced"] and again["can_review"]
    second = api.post(f"{path}/analyze", json={"review": True}).json()
    before = [entry["code"] for entry in again["analysis"]["documents"]]
    assert seen["model"] == "claude-opus-5-5" and second["reviewed"] and not second["suggest_advanced"] and second["model"] == "Sonnet 5.5"
    assert second["usage"]["total_usd"] == 0.75 and second["index"]["estimate"]["advanced"]["warm"]
    opinions = {entry["code"]: entry["opinion"] for entry in second["analysis"]["documents"]}
    assert opinions[before[0]] == "no_elegido" and [value for value in opinions if value not in before] == [
        value for value, opinion in opinions.items() if opinion == "agrega"] and "agrega" in opinions.values()
    assert {entry["code"] for entry in second["analysis"]["documents"] if entry["selected"]} == {
        entry["code"] for entry in again["analysis"]["documents"] if entry["selected"]}
    edited = admin.call("PUT", f"{demo}/questions/{question['id']}", json={"text": "¿El POI 2024 se aprobó a tiempo?"})
    assert edited["text_changed"] and not edited["can_review"]
    assert api.post(f"{path}/analyze", json={"review": True}).status_code == 409
    direct = api.post(f"{path}/analyze", json={"advanced": True}).json()
    assert direct["model"] == "Opus 5.5" and not direct["can_review"] and not direct["reviewed"]
    analysis = api.post(f"{path}/analyze", json={}).json()["analysis"]

    chosen = analysis["documents"][:2]
    selected = admin.call("PUT", f"{demo}/questions/{question['id']}/selection", json={
        "documents": [entry["document_id"] for entry in reversed(chosen)]})
    assert [entry["code"] for entry in selected["analysis"]["documents"] if entry["selected"]] == [entry["code"] for entry in chosen]
    assert all(entry["code"] in selected["prompt"] for entry in chosen) and "pedido = P1" in selected["prompt"]
    if len(analysis["documents"]) > 2:
        assert f"- {analysis['documents'][2]['code']} ·" not in selected["prompt"]
    admin.call("PUT", f"{demo}/questions/{question['id']}/selection", 422, json={"documents": [str(uuid4())]})
    assert admin.call("GET", f"{demo}/index-search?q={chosen[0]['code']}")[0]["document_id"] == chosen[0]["document_id"]

    session = admin.call("POST", f"{demo}/ai-access", 201)
    mcp = TestClient(mcp_server.app)
    call = lambda name, **args: mcp.post(session["path"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                                 "params": {"name": name, "arguments": args}}).json()["result"]
    data = lambda answer: json.loads(answer["content"][0]["text"])
    index = data(call("indice_pedido", pedido="P1"))
    assert [entry["ID_DOCUMENTO"] for entry in index["documentos_por_leer"]] == [entry["code"] for entry in chosen]
    assert [entry["codigo"] for entry in call("guardar_copias", pedido="P1")["structuredContent"]["archivos"]] == [entry["code"] for entry in chosen]
    assert not call("obtener_documento", pedido="P1", codigo=analysis["documents"][-1]["code"], forma="enlace")["isError"]
    assert call("proponer_evaluacion", pedido="P1", punto="1")["isError"] and call("indice_pedido", pedido="P99")["isError"]
    version = index["version_del_indice"]
    found = data(call("buscar_indice", consulta="objetivos estratégicos", version=version))
    assert found["cambio_desde_su_version"] is False and (found["puntos"] or found["documentos"])
    assert data(call("buscar_indice", version="VANTIGUA"))["cambio_desde_su_version"] is True
    assert data(call("buscar_indice", consulta="zzzinexistente"))["coincidencias"] == 0

    admin.call("DELETE", f"{demo}/questions/{question['id']}")
    admin.call("GET", f"{demo}/questions/{question['id']}", 404)
    assert call("indice_pedido", pedido="P1")["isError"]
    assert [entry["code"] for entry in admin.call("GET", f"{demo}/questions")["items"]] == ["P2"]


def test_deliverable_board(context):
    """Tablero: pesos, avance solo del responsable, tareas sin impacto, limitaciones, conformidad y apertura desde 90 %."""
    chief, other, _, _ = context
    people = {entry["email"]: entry["id"] for entry in chief.call("GET", "/people")}
    helper, boss = people["integrante@sigeda.demo"], people["jefe@sigeda.demo"]
    audit = chief.call("POST", "/audits", 201, json={"name": "Tablero", "entity": "Entidad ficticia", "period": "2026",
                                                     "commission": commission(chief, [helper, person(chief)])})
    base = f"/audits/{audit['id']}"
    board = f"{base}/board"
    chief.call("POST", f"{base}/stage/start")
    outsider = person(chief, "Persona Ajena")
    other.call("POST", f"{board}/planeamiento/template", 403)
    chief.call("POST", f"{board}/planificacion/template", 409)  # la etapa siguiente aún no se abre
    view = chief.call("POST", f"{board}/planeamiento/template", 201)
    chief.call("POST", f"{board}/planeamiento/template", 409)
    assert view["summary"]["weight"] == 100 and view["summary"]["progress"] == 0 and len(view["parts"]) == 6
    part = view["parts"][3]
    path, dates = f"{board}/parts/{part['id']}", {"start": "2026-01-05", "end": "2026-01-16"}
    chief.call("PUT", path, 422, json={"title": part["title"], "responsible_id": outsider, **dates})
    chief.call("PUT", path, 422, json={"title": part["title"], "responsible_id": helper, "start": "2026-01-05"})
    view = chief.call("PUT", path, json={"title": part["title"], "responsible_id": helper, **dates})
    assert view["parts"][3]["alert"] == "vencida" and not view["parts"][3]["rescheduled"]
    # Reprogramar exige motivo y conserva la fecha inicial.
    chief.call("PUT", path, 422, json={"title": part["title"], "responsible_id": helper, "start": "2026-01-05", "end": "2026-01-23"})
    moved = chief.call("PUT", path, json={"title": part["title"], "responsible_id": helper, "start": "2026-01-05", "end": "2026-01-23",
                                          "reason": "La entidad pidió más plazo"})["parts"][3]
    assert moved["rescheduled"] and moved["first_end"] == "2026-01-16" and moved["end"] == "2026-01-23"
    # El porcentaje lo registra solo el responsable; quien apoya registra actividades y limitaciones.
    entry = {"text": "Redacté la materialidad económica"}
    chief.call("POST", f"{path}/entries", 403, json={**entry, "progress": 10})
    task = chief.call("PUT", f"{board}/tasks/{part['tasks'][0]['id']}", json={"title": "Selección", "assignee_id": boss, "start": None, "end": None})
    chief.call("POST", f"{path}/entries", 403, json={**entry, "progress": 10})
    view = chief.call("POST", f"{path}/entries", 201, json={**entry, "limitation": "Falta el reporte presupuestal"})
    assert view["parts"][3]["progress"] == 0 and view["parts"][3]["status"] == "en_proceso" and view["parts"][3]["limitations"] == 1
    other.call("POST", f"{path}/entries", 422, json=entry)
    other.call("POST", f"{path}/entries", 422, json={**entry, "progress": 10, "day": "2099-01-01"})
    view = other.call("POST", f"{path}/entries", 201, json={**entry, "progress": 60})
    assert view["parts"][3]["progress"] == 60 and view["summary"]["progress"] == 21  # 35 % x 60 %
    view = other.call("POST", f"{path}/entries", 201, json={**entry, "progress": 20, "day": "2026-01-06"})
    assert view["parts"][3]["progress"] == 60  # un registro atrasado no reemplaza al último
    # Las tareas no mueven el avance y muestran el cumplimiento de cada persona.
    mine = task["parts"][3]["tasks"][0]["id"]
    view = chief.call("POST", f"{board}/tasks/{mine}/done", json={"done": True})
    record = next(entry for entry in view["people"] if entry["id"] == boss)
    assert view["summary"]["progress"] == 21 and (record["tasks"], record["tasks_done"]) == (1, 1)
    added = other.call("POST", f"{path}/tasks", 201, json={"title": "Tarea que agrega el responsable", "assignee_id": helper})
    assert len(added["parts"][3]["tasks"]) == len(part["tasks"]) + 1
    other.call("POST", f"{board}/parts/{view['parts'][0]['id']}/tasks", 403, json={"title": "En una parte ajena"})
    # Reunión del día: registros, quién falta y decisión sobre la limitación.
    meeting = other.call("GET", f"{board}/meeting")
    assert [len(one["entries"]) for one in meeting["people"] if one["id"] in (boss, helper)] == [1, 1]
    limitation = meeting["limitations"][0]["id"]
    other.call("POST", f"{board}/entries/{limitation}/resolve", 403, json={"text": "Yo lo resuelvo"})
    chief.call("POST", f"{board}/entries/{limitation}/resolve", json={"text": "Se pedirá por correo"})
    chief.call("POST", f"{board}/entries/{limitation}/resolve", 409, json={"text": "Otra vez"})
    assert chief.call("GET", f"{board}/meeting")["limitations"] == []
    # Revisión de pares, conformidad y observación.
    chief.call("POST", f"{path}/validate", 409)
    chief.call("POST", f"{path}/comments", 201, json={"text": "Precisar la fuente del cuadro"})
    note = next(one for one in chief.call("GET", f"{path}/entries") if one["kind"] == "comentario")
    assert other.call("POST", f"{board}/entries/{note['id']}/resolve", json={"text": "Corregido"})["parts"][3]["comments"] == 0
    assert other.call("POST", f"{path}/entries", 201, json={**entry, "progress": 100})["parts"][3]["status"] == "en_revision"
    other.call("POST", f"{path}/validate", 403)
    assert chief.call("POST", f"{path}/observe", json={"text": "Falta sustento", "progress": 80})["parts"][3]["status"] == "observada"
    other.call("POST", f"{path}/entries", 201, json={**entry, "progress": 100})
    assert chief.call("POST", f"{path}/validate")["parts"][3]["status"] == "terminada"
    other.call("POST", f"{path}/entries", 409, json={**entry, "progress": 100})
    chief.call("POST", f"{path}/remove", 409)
    # Pesos: deben sumar 100. Con menos de 90 % no se cierra la etapa; desde 90 % se abre el tablero siguiente.
    closing = {"number": "EP-1", "approved_on": "2026-03-01", "commission": commission(chief, [helper])}
    chief.call("POST", f"{base}/stage/close", 409, json=closing)
    weights = [{"id": one["id"], "weight": 91 if one["id"] == part["id"] else 0} for one in view["parts"]]
    chief.call("PUT", f"{board}/planeamiento/weights", 422, json={"weights": weights})
    weights[0]["weight"] = 9
    other.call("PUT", f"{board}/planeamiento/weights", 403, json={"weights": weights})
    assert chief.call("PUT", f"{board}/planeamiento/weights", json={"weights": weights})["summary"]["progress"] == 91
    states = {one["stage"]: one["open"] for one in other.call("GET", board)}
    assert states == {"planeamiento": True, "planificacion": True, "ejecucion": False, "elaboracion_informe": False}
    assert len(chief.call("POST", f"{board}/planificacion/template", 201)["parts"]) == 7
    assert chief.call("POST", f"{base}/stage/close", json=closing)["audit"]["stage"] == "planificacion"
    # El tablero de la etapa cerrada se sigue completando.
    first = view["parts"][0]
    chief.call("PUT", f"{board}/parts/{first['id']}", json={"title": first["title"], "responsible_id": helper, **dates})
    assert other.call("POST", f"{board}/parts/{first['id']}/entries", 201, json={**entry, "progress": 100})["summary"]["progress"] == 100
