"""Self-contained full-stack E2E harness: local SMTP capture + Uvicorn + built SPA + Playwright."""
from __future__ import annotations

import asyncio
import email as email_lib
import functools
import http.server
import json
import os
import re
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from pathlib import Path

from pymongo import MongoClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
FRONTEND_DIR = REPO_ROOT / "frontend"
BUILD_DIR = FRONTEND_DIR / "build"

API_PORT = 8010
WEB_PORT = 3010
SMTP_PORT = 11025
E2E_MONGODB_URL = os.getenv("E2E_MONGODB_URL", "mongodb://127.0.0.1:27017")
E2E_DB_NAME = os.getenv("E2E_DB_NAME", f"plannex_e2e_test_{uuid.uuid4().hex[:12]}")


def start_smtp_capture(capture_file: Path):
    captured: list[dict[str, str]] = []

    async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.write(b"220 plannex-e2e ESMTP\r\n")
        await writer.drain()
        rcpt = ""
        in_data = False
        lines: list[str] = []

        while True:
            raw = await reader.readline()
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace")
            if in_data:
                if line.rstrip("\r\n") == ".":
                    raw_msg = "\n".join(lines)
                    parsed = email_lib.message_from_string(raw_msg)
                    decoded_text = ""
                    if parsed.is_multipart():
                        for part in parsed.walk():
                            if part.get_content_type() == "text/plain":
                                payload = part.get_payload(decode=True)
                                if payload:
                                    decoded_text += payload.decode("utf-8", errors="replace")
                    else:
                        payload = parsed.get_payload(decode=True)
                        decoded_text = payload.decode("utf-8", errors="replace") if payload else raw_msg
                    m = re.search(r"token=([A-Za-z0-9_-]+)", decoded_text)
                    captured.append({"to": rcpt, "token": m.group(1) if m else "", "body": decoded_text})
                    capture_file.write_text(json.dumps(captured), encoding="utf-8")
                    in_data = False
                    lines = []
                    writer.write(b"250 OK\r\n")
                    await writer.drain()
                else:
                    lines.append(line.rstrip("\r\n"))
                continue

            upper = line.strip().upper()
            if upper.startswith(("EHLO", "HELO")):
                writer.write(b"250-plannex-e2e\r\n250 OK\r\n")
            elif upper.startswith("MAIL FROM:"):
                writer.write(b"250 OK\r\n")
            elif upper.startswith("RCPT TO:"):
                rcpt = line.split(":", 1)[1].strip().strip("<>")
                writer.write(b"250 OK\r\n")
            elif upper == "DATA":
                in_data = True
                writer.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
            elif upper == "QUIT":
                writer.write(b"221 Bye\r\n")
                await writer.drain()
                break
            else:
                writer.write(b"250 OK\r\n")
            await writer.drain()
        writer.close()

    def runner() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def serve() -> None:
            server = await asyncio.start_server(
                handle_client, "127.0.0.1", SMTP_PORT, reuse_address=True
            )
            print(f"[E2E SMTP] Listening on 127.0.0.1:{SMTP_PORT}", flush=True)
            async with server:
                await server.serve_forever()

        loop.run_until_complete(serve())

    t = threading.Thread(target=runner, daemon=True)
    t.start()


class SpaHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        req_path = self.path.split("?", 1)[0].lstrip("/")
        candidate = BUILD_DIR / req_path
        if req_path and candidate.is_file():
            return super().do_GET()
        self.path = "/index.html"
        return super().do_GET()

    def log_message(self, format: str, *args) -> None:
        return


def start_spa_server():
    handler = functools.partial(SpaHandler, directory=str(BUILD_DIR))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", WEB_PORT), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd


def wait_http_ready(url: str, timeout: float = 25.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"Service at {url} did not become ready in time")


def main() -> int:
    mongo = MongoClient(E2E_MONGODB_URL, serverSelectionTimeoutMS=3000)
    if not mongo.admin.command("hello").get("setName"):
        mongo.close()
        raise RuntimeError("Full-stack E2E requires a MongoDB replica set for transaction tests.")
    mongo.drop_database(E2E_DB_NAME)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        capture_file = tmp_path / "emails.json"
        capture_file.write_text("[]", encoding="utf-8")
        upload_dir = tmp_path / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)

        start_smtp_capture(capture_file)

        # Build frontend pointing at E2E backend API port
        build_env = {
            **os.environ,
            "CI": "true",
            "VITE_API_URL": f"http://127.0.0.1:{API_PORT}",
            "REACT_APP_API_URL": f"http://127.0.0.1:{API_PORT}",
        }
        subprocess.run(["npm", "run", "build"], cwd=FRONTEND_DIR, env=build_env, check=True)

        spa_server = start_spa_server()

        backend_env = {
            **os.environ,
            "APP_ENV": "testing",
            "DATABASE_URL": E2E_MONGODB_URL,
            "DATABASE_NAME": E2E_DB_NAME,
            "JWT_SECRET_KEY": "e2e-test-secret-key-at-least-32-chars-long-1234",
            "PUBLIC_BASE_URL": f"http://127.0.0.1:{API_PORT}",
            "FRONTEND_URL": f"http://127.0.0.1:{WEB_PORT}",
            "CORS_ALLOWED_ORIGINS": f"http://127.0.0.1:{WEB_PORT}",
            "ALLOWED_AUTH_CALLBACK_URLS": f"http://127.0.0.1:{WEB_PORT}/auth/callback",
            "EMAIL_ENABLED": "true",
            "SMTP_HOST": "127.0.0.1",
            "SMTP_PORT": str(SMTP_PORT),
            "SMTP_USE_TLS": "false",
            "SMTP_STARTTLS": "false",
            "SMTP_USERNAME": "",
            "SMTP_PASSWORD": "",
            "SMTP_TIMEOUT_SECONDS": "4.0",
            "GOOGLE_OAUTH_ENABLED": "false",
            "UPLOAD_DIR": str(upload_dir),
            "RATE_LIMIT_ENABLED": "false",
            "ALERT_SCHEDULER_ENABLED": "false",
        }
        uvicorn_bin = BACKEND_DIR / "venv" / "bin" / "uvicorn"
        uvicorn_exe = str(uvicorn_bin) if uvicorn_bin.exists() else str(Path(sys.executable).with_name("uvicorn"))
        uvicorn_proc = subprocess.Popen(
            [
                uvicorn_exe,
                "main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(API_PORT),
            ],
            cwd=BACKEND_DIR,
            env=backend_env,
        )

        try:
            wait_http_ready(f"http://127.0.0.1:{API_PORT}/readyz")
            wait_http_ready(f"http://127.0.0.1:{WEB_PORT}/")

            e2e_env = {
                **os.environ,
                "E2E_BASE_URL": f"http://127.0.0.1:{WEB_PORT}",
                "E2E_EMAIL_CAPTURE": str(capture_file),
            }
            result = subprocess.run(
                ["npx", "playwright", "test"],
                cwd=FRONTEND_DIR,
                env=e2e_env,
            )
            return result.returncode
        finally:
            uvicorn_proc.terminate()
            try:
                uvicorn_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                uvicorn_proc.kill()
            spa_server.shutdown()
            mongo.drop_database(E2E_DB_NAME)
            mongo.close()


if __name__ == "__main__":
    sys.exit(main())
