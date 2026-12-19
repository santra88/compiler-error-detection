"""Zero-dependency HTTP API & static file server for OptiCore."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import __version__
from .c_like_frontend import compile_c_like
from .history_store import HistoryStore
from .optimizer import OPT_LEVEL_PRESETS, PASS_CATALOG, optimize
from .samples import SAMPLES
from .tac_parser import parse_tac

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
HISTORY = HistoryStore()

MAX_BODY_BYTES = 1_048_576  # 1 MB safety limit

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


def analyze_source(payload: dict[str, Any]) -> dict[str, Any]:
    code = str(payload.get("code", ""))
    language = str(payload.get("language", "c_like")).lower()
    opt_level = str(payload.get("opt_level", "O3")).upper()
    if opt_level not in OPT_LEVEL_PRESETS:
        opt_level = "O3"

    raw_passes = payload.get("passes")
    enabled_passes = raw_passes if isinstance(raw_passes, list) else None
    max_iterations = int(payload.get("max_iterations", 8))

    ast_summary: dict[str, Any] | None = None
    if language == "tac":
        tac_insts, diagnostics, tokens = parse_tac(code)
    else:
        language = "c_like"
        tac_insts, diagnostics, tokens, ast_summary = compile_c_like(code)

    opt_result = optimize(
        tac_insts,
        enabled_passes=enabled_passes,
        opt_level=opt_level,
        max_iterations=max_iterations,
    )

    diag_dicts = [d.to_dict() for d in sorted(diagnostics, key=lambda d: (
        {"error": 0, "warning": 1, "info": 2}.get(d.severity, 3),
        d.line,
        d.column,
    ))]
    error_count = sum(1 for d in diag_dicts if d["severity"] == "error")
    warning_count = sum(1 for d in diag_dicts if d["severity"] == "warning")
    info_count = sum(1 for d in diag_dicts if d["severity"] == "info")

    return {
        "language": language,
        "opt_level": opt_level,
        "diagnostics": diag_dicts,
        "diagnostic_counts": {
            "errors": error_count,
            "warnings": warning_count,
            "info": info_count,
            "total": len(diag_dicts),
        },
        "tokens": [t.to_dict() for t in tokens[:400]],
        "token_count": len(tokens),
        "ast": ast_summary,
        **opt_result,
    }


class OptiCoreHandler(BaseHTTPRequestHandler):
    server_version = f"OptiCore/{__version__}"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if os.environ.get("OPTICORE_QUIET") != "1":
            super().log_message(format, *args)

    def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length_str = self.headers.get("Content-Length", "0")
        try:
            length = int(length_str)
        except ValueError:
            raise ValueError("Invalid Content-Length header.")
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError("Request body exceeds maximum allowed size (1 MB).")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object body.")
        return data

    def _serve_static(self, req_path: str) -> None:
        rel = "index.html" if req_path in ("", "/") else req_path.lstrip("/")
        target = (FRONTEND_DIR / rel).resolve()
        try:
            target.relative_to(FRONTEND_DIR.resolve())
        except ValueError:
            self._send_json({"error": "Forbidden"}, HTTPStatus.FORBIDDEN)
            return

        if not target.is_file():
            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return

        ctype, _ = mimetypes.guess_type(str(target))
        content = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/health":
            self._send_json({
                "status": "ok",
                "version": __version__,
                "passes": PASS_CATALOG,
                "presets": OPT_LEVEL_PRESETS,
            })
            return
        if path == "/api/samples":
            self._send_json({"samples": SAMPLES})
            return
        if path == "/api/history":
            self._send_json({"entries": HISTORY.list_entries()})
            return
        self._serve_static(path)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/analyze":
            try:
                result = analyze_source(body)
                self._send_json(result)
            except Exception as exc:  # pragma: no cover
                self._send_json({"error": f"Analysis failed: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if path == "/api/history":
            entry = HISTORY.add_entry(body)
            self._send_json({"entry": entry}, HTTPStatus.CREATED)
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/history":
            HISTORY.clear()
            self._send_json({"status": "cleared"})
            return
        if path.startswith("/api/history/"):
            entry_id = path.split("/api/history/", 1)[1].strip()
            deleted = HISTORY.delete_entry(entry_id)
            if deleted:
                self._send_json({"status": "deleted", "id": entry_id})
            else:
                self._send_json({"error": "Snapshot not found"}, HTTPStatus.NOT_FOUND)
            return
        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)


def create_server(host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), OptiCoreHandler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the OptiCore Compiler Optimization Toolkit server.")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = parser.parse_args()

    server = create_server(args.host, args.port)
    print(f"OptiCore v{__version__} running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down OptiCore server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
