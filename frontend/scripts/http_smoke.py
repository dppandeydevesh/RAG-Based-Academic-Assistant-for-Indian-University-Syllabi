"""Exercise the local frontend proxy with temporary synthetic accounts and fake providers."""

import os
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
from app.auth.hasher import hash_password
from app.auth.models import UserRole
from app.auth.store import UserStore

root = Path.cwd()


def port() -> int:
    """Select an unused loopback port for this short-lived integration check."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


with tempfile.TemporaryDirectory(prefix="g62-frontend-smoke-") as tmp:
    backend_port, frontend_port = port(), port()
    env = os.environ | {
        "EMBEDDING_PROVIDER": "fake",
        "GENERATION_PROVIDER": "fake",
        # Isolated synthetic smoke data uses one temporary subject; it is not the
        # project's approved production subject configuration.
        "SUBJECTS": '["Database Management Systems", "Cryptography", "Soft Computing"]',
        "JWT_SECRET": secrets.token_hex(32),
        "SQLITE_PATH": f"{tmp}/meta.sqlite3",
        "QDRANT_PATH": f"{tmp}/qdrant",
        "CACHE_DIR": f"{tmp}/ingestion",
        "EMBEDDING_CACHE_DIR": f"{tmp}/embeddings",
    }
    password = secrets.token_urlsafe(24)
    store = UserStore(Path(env["SQLITE_PATH"]))
    try:
        store.create_user("smoke_admin", hash_password(password), UserRole.ADMIN)
        store.create_user("smoke_student", hash_password(password), UserRole.STUDENT)
    finally:
        store.close()
    processes = []
    try:
        processes.append(
            subprocess.Popen(
                [
                    str(root / ".venv/bin/python"),
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(backend_port),
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        )
        processes.append(
            subprocess.Popen(
                [
                    "node",
                    "node_modules/vite/bin/vite.js",
                    "--port",
                    str(frontend_port),
                    "--strictPort",
                ],
                cwd=root / "frontend",
                env=env | {"BACKEND_URL": f"http://127.0.0.1:{backend_port}"},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        )
        base = f"http://127.0.0.1:{frontend_port}"
        with httpx.Client(base_url=base, timeout=30) as client:
            for _ in range(100):
                try:
                    if client.get("/subjects").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Local backend/proxy did not become ready")
            assert client.get("/").status_code == 200
            tokens = {}
            for role in ("admin", "student"):
                r = client.post(
                    "/auth/login", json={"username": f"smoke_{role}", "password": password}
                )
                assert r.status_code == 200, (role, r.status_code)
                assert r.json()["role"] == role
                tokens[role] = r.json()["access_token"]
            pdf = root / "data/sample/generated/synthetic_dbms.pdf"
            with pdf.open("rb") as f:
                r = client.post(
                    "/ingest",
                    headers={"Authorization": f"Bearer {tokens['admin']}"},
                    files={"file": (pdf.name, f, "application/pdf")},
                    data={"subject": "Database Management Systems", "doc_type": "notes"},
                )
            assert r.status_code == 200, (r.status_code, r.text)
            assert r.json()["chunks_total"] > 0
            with pdf.open("rb") as f:
                r = client.post(
                    "/ingest",
                    headers={"Authorization": f"Bearer {tokens['student']}"},
                    files={"file": (pdf.name, f, "application/pdf")},
                    data={"subject": "Database Management Systems", "doc_type": "notes"},
                )
            assert r.status_code == 403
            r = client.post(
                "/ask",
                headers={"Authorization": f"Bearer {tokens['student']}"},
                json={
                    "query": "What is the primary key of Student in CampusLab?",
                    "subject": "Database Management Systems",
                    "unit": 1,
                },
            )
            assert r.status_code == 200
            answer = r.json()
            assert not answer["refused"] and answer["citations"]
            c = answer["citations"][0]
            assert (
                c["source_file"] == pdf.name
                and c["page"] == 1
                and c["page_kind"] == "pdf_page"
                and c["unit"] == 1
            )
            r = client.post(
                "/ask",
                headers={"Authorization": f"Bearer {tokens['student']}"},
                json={"query": "unsupported: What is the primary key of Student?"},
            )
            assert (
                r.status_code == 200
                and r.json()["answer"] == "Not found in the provided sources"
                and not r.json()["citations"]
            )
            assert (
                client.post(
                    "/ask", headers={"Authorization": "Bearer invalid"}, json={"query": "test"}
                ).status_code
                == 401
            )
            print(
                "PASS: proxy HTML/subjects, role login, admin upload, student 403, "
                "synthetic answer/citation, forced fake refusal, invalid-token 401."
            )
            print(
                "Synthetic HTTP integration only; "
                "no browser interaction or semantic evaluation claimed."
            )
    finally:
        for p in reversed(processes):
            p.terminate()
        for p in reversed(processes):
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
