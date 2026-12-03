"""Comprueba persistencia reiniciando solo el proyecto de Compose elegido."""

import os
import subprocess
import time
from uuid import uuid4

import httpx


def verify():
    url = os.environ.get("SIGEDA_TEST_URL", "http://127.0.0.1:3000").rstrip("/")
    project = os.environ.get("SIGEDA_COMPOSE_PROJECT", "sigeda")
    payload = b"Original sintetico para comprobar persistencia de SIGEDA.\n"
    with httpx.Client(base_url=f"{url}/api/v1", timeout=10, trust_env=False) as client:
        def send(method, route, **options):
            response = client.request(method, route, **options)
            response.raise_for_status()
            return response

        login = send("POST", "/auth/login", json={
            "email": "jefe@sigeda.demo", "password": "SigedaDemo2026!",
        }).json()
        client.headers["Authorization"] = f"Bearer {login['token']}"
        audit = send("POST", "/audits", json={
            "code": f"RESTART-{uuid4().hex[:8]}", "name": "Persistencia de auditoría",
            "entity": "Entidad ficticia", "period": "2026",
        }).json()
        base = f"/audits/{audit['id']}"
        office = send("POST", f"{base}/requests", json={"letter": {
            "number": "PERSIST-001", "entity": "Entidad ficticia", "subject": "Prueba de reinicio",
        }}).json()
        document = send("POST", f"{base}/documents", files={"file": ("persistencia.txt", payload)}).json()["document"]
        subprocess.run(["docker", "compose", "-p", project, "restart", "db", "redis", "backend", "worker", "frontend"],
                       check=True)
        for _ in range(50):
            try:
                send("GET", "/health")
                break
            except httpx.HTTPError:
                time.sleep(1)
        else:
            raise RuntimeError("El servicio no recuperó la salud después del reinicio.")
        found = send("GET", f"{base}/requests/{office['id']}").json()
        source = send("GET", f"{base}/documents/{document['id']}/source").content
        if found["letter"]["number"] != "PERSIST-001" or source != payload:
            raise RuntimeError("El oficio o el original no coincidieron después del reinicio.")
        print("Persistencia verificada: oficio y bytes del original después del reinicio.")


if __name__ == "__main__":
    verify()
