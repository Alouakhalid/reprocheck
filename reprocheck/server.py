"""A zero-dependency web app: stdlib http.server, SSE progress, saved reports."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .audit import AuditOptions, audit_arxiv, audit_bytes
from .llm import Groq
from .report import ROOT, render_html, render_index, save_report

MAX_UPLOAD = 30 * 1024 * 1024
SAMPLES_FILE = ROOT / "samples" / "samples.json"


def load_samples() -> list:
    if SAMPLES_FILE.exists():
        try:
            return json.loads(SAMPLES_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
    return []


class Handler(BaseHTTPRequestHandler):
    server_version = "ReproCheck/1.0"
    reports_dir = "reports"
    api_key_file = None
    models = None
    jobs: dict = {}
    lock = threading.Lock()

    # ---------------------------------------------------------------- helpers
    def _send(self, code: int, body: bytes, ctype: str = "application/json", extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict):
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def log_message(self, fmt, *args):  # keep the console readable
        if os.environ.get("REPROCHECK_VERBOSE"):
            super().log_message(fmt, *args)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_UPLOAD * 2:
            raise ValueError("empty or oversized request")
        return json.loads(self.rfile.read(length).decode("utf-8"))

    # ------------------------------------------------------------------ routes
    def do_GET(self):
        path = urlparse(self.path).path
        try:
            if path in ("/", "/index.html"):
                page = render_index(load_samples()).encode("utf-8")
                return self._send(200, page, "text/html; charset=utf-8")
            if path.startswith("/assets/"):
                name = os.path.basename(path)
                file_path = ROOT / "assets" / name
                if not file_path.exists():
                    return self._json(404, {"error": "not found"})
                ctype = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
                return self._send(200, file_path.read_bytes(), ctype)
            if path.startswith("/report/"):
                report_id = os.path.basename(path)
                json_path = Path(self.reports_dir) / f"{report_id}.json"
                if not json_path.exists():
                    return self._json(404, {"error": "report not found"})
                result = json.loads(json_path.read_text(encoding="utf-8"))
                return self._send(200, render_html(result, inline=False).encode("utf-8"), "text/html; charset=utf-8")
            if path.startswith("/api/report/"):
                report_id = os.path.basename(path)
                json_path = Path(self.reports_dir) / f"{report_id}.json"
                if not json_path.exists():
                    return self._json(404, {"error": "report not found"})
                return self._send(200, json_path.read_bytes(), "application/json")
            if path == "/api/samples":
                return self._json(200, {"samples": load_samples()})
            if path == "/api/health":
                llm = Groq(api_key_file=self.api_key_file, models=self.models)
                return self._json(200, {"ok": True, "model_pass": bool(llm.available), "models": llm.models})
            return self._json(404, {"error": "not found"})
        except Exception:
            traceback.print_exc()
            return self._json(500, {"error": "server error"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/audit":
                payload = self._read_json()
                result = self._run(payload)
                return self._json(200, result)
            if path == "/api/audit/stream":
                payload = self._read_json()
                return self._stream(payload)
            return self._json(404, {"error": "not found"})
        except ValueError as exc:
            return self._json(400, {"error": str(exc)})
        except Exception as exc:
            traceback.print_exc()
            return self._json(500, {"error": f"audit failed: {exc}"})

    # ------------------------------------------------------------------- audit
    def _run(self, payload: dict, progress=None) -> dict:
        llm = Groq(api_key_file=self.api_key_file, models=self.models)
        options = AuditOptions(use_llm=True, max_excerpt_chars=int(payload.get("excerpt_chars") or 20000))

        arxiv = (payload.get("arxiv") or "").strip()
        sample = (payload.get("sample") or "").strip()
        if arxiv:
            result = audit_arxiv(arxiv, llm=llm, options=options, progress=progress)
        elif sample:
            pdf_path = ROOT / "samples" / os.path.basename(sample)
            if not pdf_path.exists():
                raise ValueError("unknown sample")
            from .audit import run_audit

            result = run_audit(str(pdf_path), source=f"sample:{pdf_path.name}", filename=pdf_path.name,
                               llm=llm, options=options, progress=progress)
        elif payload.get("pdf_b64"):
            raw = base64.b64decode(payload["pdf_b64"], validate=False)
            if len(raw) > MAX_UPLOAD:
                raise ValueError("PDF is larger than 30 MB")
            result = audit_bytes(raw, filename=payload.get("filename") or "paper.pdf",
                                 llm=llm, options=options, progress=progress)
        else:
            raise ValueError("send a PDF, an arXiv id, or a sample name")

        paths = save_report(result, self.reports_dir)
        result["report_url"] = f"/report/{result['id']}"
        result["downloads"] = {"html": paths["html"], "json": paths["json"], "md": paths["md"]}
        return result

    def _stream(self, payload: dict):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        def emit(event: str, data: dict):
            chunk = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")
            self.wfile.write(chunk)
            self.wfile.flush()

        def progress(stage, message, pct):
            emit("progress", {"stage": stage, "message": message, "pct": pct})

        try:
            emit("progress", {"stage": "start", "message": "Opening the paper", "pct": 3})
            result = self._run(payload, progress=progress)
            emit("result", result)
        except Exception as exc:
            emit("error", {"error": str(exc)})
        finally:
            try:
                self.wfile.write(b"event: end\ndata: {}\n\n")
                self.wfile.flush()
            except Exception:
                pass


def serve(host="127.0.0.1", port=8000, reports_dir="reports", api_key_file=None, model=None, open_browser=False):
    Handler.reports_dir = reports_dir
    Handler.api_key_file = api_key_file
    Handler.models = model
    os.makedirs(reports_dir, exist_ok=True)
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}"
    print(f"ReproCheck running at {url}")
    if open_browser:
        import webbrowser

        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        httpd.server_close()
