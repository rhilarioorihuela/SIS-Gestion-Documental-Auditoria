from datetime import date, timedelta
from io import BytesIO
import os
import time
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
            "code": f"QA-{uuid4().hex[:8]}", "name": "Prueba automatizada", "entity": "Entidad ficticia", "period": "2026",
        })
        yield chief, other, f"/audits/{audit['id']}", files


def test_isolation(context):
    user, other, base, _ = context
    assert any(base.endswith(item["id"]) for item in user.call("GET", "/audits"))
    assert not any(base.endswith(item["id"]) for item in other.call("GET", "/audits"))
    for path in ("/dashboard", "/documents", "/matrix", "/jobs", "/exports/matriz", "/imports"):
        other.call("GET", f"{base}{path}", 404)
    other.call("POST", f"{base}/search", 404, json={"query": "prueba"})


def test_imports(context):
    user, _, base, files = context
    for kind, name in (("indice", "indice-sintetico.xlsx"), ("correspondencia", "correspondencia-sintetica.xlsx")):
        def upload():
            with (files / name).open("rb") as source:
                return user.call("POST", f"{base}/imports/{kind}", 201, files={"file": (name, source)})
        first, repeat = upload(), upload()
        assert first["id"] == repeat["id"] and repeat["reused"]
        preview = user.call("GET", f"{base}/imports/{first['id']}")
        if kind == "indice":
            assert preview["counts"]["incidencias"] == 1
            relation = next(row for row in preview["rows"] if row["values"].get("ID_RELACION") == "REL-DEMO-001")
            assert relation["proposed"]["alcance"] == "oficio_o_pendiente"
        else:
            assert preview["rows"][0]["proposed"]["recepcion"] == "2026-10-14"
            assert preview["rows"][1]["values"]["B"] is None
            assert preview["rows"][1]["proposed"]["contexto"]["oficio_enviado"] == "015-DEMO"
            amended = user.call("PUT", f"{base}/imports/{first['id']}/rows/{preview['rows'][0]['id']}", json={
                "received": "2026-10-15", "channel": "SGD virtual", "sgd_codes": ["SGD-REVISADO-2026"],
            })
            assert amended["values"] == preview["rows"][0]["values"]
            assert amended["proposed"]["recepcion"] == "2026-10-15"
        confirmed = user.call("POST", f"{base}/imports/{first['id']}/confirm")
        assert confirmed["counts"]["confirmado"]
        assert user.call("POST", f"{base}/imports/{first['id']}/confirm")["counts"] == confirmed["counts"]
        if kind == "correspondencia":
            assert confirmed["counts"]["comunicaciones_creadas"] == 3
            letters = user.call("GET", f"{base}/correspondence?direction=recibida")
            receipt = next(letter["receipts"][0] for letter in letters if letter["paper_code"] == "C2-SINT-01")
            assert receipt["received"] == "2026-10-15" and receipt["sgd_codes"] == ["SGD-REVISADO-2026"]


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
    assert job["status"] == "completo", job
    duplicate = upload("acta-digital.pdf", extra_receipt["id"])
    assert wait(duplicate["job"]["id"])["status"] == "completo"
    source_id = duplicate["document"]["id"]
    document = user.call("GET", f"{base}/documents/{source_id}")
    assert len(document["occurrences"]) == 2
    assert document["fragments"][0]["anchor"] == "Página 1"
    search = user.call("POST", f"{base}/search", json={"query": "2745678"})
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
    assert user.call("GET", f"{base}/dashboard")["items"] == 31
    assert user.call("GET", f"{base}/documents/{source_id}/source", raw=True).startswith(b"%PDF")
    other.call("GET", f"{base}/documents/{source_id}/source", 404)
    matrix_file = user.call("GET", f"{base}/exports/matriz", raw=True)
    assert load_workbook(BytesIO(matrix_file), read_only=True).active.max_row == 32
