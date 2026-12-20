"""Production-grade zero-dependency HTTP API & static file server for OptiCore."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import time
import traceback
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from . import __version__
from .c_like_frontend import compile_c_like_full
from .history_store import HistoryStore
from .interpreter import DEFAULT_MAX_STEPS, compare_execution
from .models import TACInstruction
from .optimizer import OPT_LEVEL_PRESETS, PASS_CATALOG, optimize
from .samples import SAMPLES
from .tac_parser import parse_tac

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
HISTORY = HistoryStore()
STARTED_AT = time.monotonic()

MAX_BODY_BYTES = 1_048_576  # 1 MB safety limit

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


def _safe_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _compile_source(code: str, language: str) -> tuple[
    str,
    List[TACInstruction],
    List[Any],
    List[Any],
    Optional[dict[str, Any]],
    Dict[str, Dict[str, Any]],
]:
    lang = str(language or "c_like").lower().strip()
    if lang == "tac":
        tac_insts, diagnostics, tokens = parse_tac(code)
        return "tac", tac_insts, diagnostics, tokens, None, {}
    tac_insts, diagnostics, tokens, ast_summary, func_tacs = compile_c_like_full(code)
    return "c_like", tac_insts, diagnostics, tokens, ast_summary, func_tacs


def _rehydrate_tac(inst_dicts: List[dict[str, Any]]) -> List[TACInstruction]:
    out: List[TACInstruction] = []
    for d in inst_dicts:
        out.append(TACInstruction(
            kind=d["kind"],
            dest=d.get("dest"),
            op=d.get("op"),
            arg1=d.get("arg1"),
            arg2=d.get("arg2"),
            label=d.get("label"),
            src_line=d.get("src_line"),
            arg_count=d.get("arg_count"),
        ))
    return out


def analyze_source(payload: dict[str, Any]) -> dict[str, Any]:
    code = str(payload.get("code", ""))
    opt_level = str(payload.get("opt_level", "O3")).upper().strip()
    if opt_level not in OPT_LEVEL_PRESETS:
        opt_level = "O3"

    raw_passes = payload.get("passes")
    enabled_passes = [str(p) for p in raw_passes] if isinstance(raw_passes, list) else None
    max_iterations = _safe_int(payload.get("max_iterations"), 8, 1, 20)
    should_execute = bool(payload.get("execute", True))
    max_steps = _safe_int(payload.get("max_steps"), DEFAULT_MAX_STEPS, 1, 50_000)
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else None

    language, tac_insts, diagnostics, tokens, ast_summary, func_tacs = _compile_source(
        code, str(payload.get("language", "c_like"))
    )

    opt_result = optimize(
        tac_insts,
        enabled_passes=enabled_passes,
        opt_level=opt_level,
        max_iterations=max_iterations,
    )

    # Optimize helper functions with the same pass selection when executing
    opt_func_tacs: Dict[str, Dict[str, Any]] = {}
    for fname, meta in func_tacs.items():
        fn_opt = optimize(
            meta["instructions"],
            enabled_passes=enabled_passes,
            opt_level=opt_level,
            max_iterations=max_iterations,
        )
        opt_func_tacs[fname] = {
            **meta,
            "instructions": _rehydrate_tac(fn_opt["optimized_instructions"]),
        }

    diag_dicts = [d.to_dict() for d in sorted(diagnostics, key=lambda d: (
        {"error": 0, "warning": 1, "info": 2}.get(d.severity, 3),
        d.line,
        d.column,
    ))]
    error_count = sum(1 for d in diag_dicts if d["severity"] == "error")
    warning_count = sum(1 for d in diag_dicts if d["severity"] == "warning")
    info_count = sum(1 for d in diag_dicts if d["severity"] == "info")

    execution: Optional[dict[str, Any]] = None
    if should_execute:
        if error_count > 0:
            execution = {
                "status": "compile_error",
                "output": [],
                "return_value": None,
                "variables": {},
                "error": f"Execution skipped: {error_count} compile error(s) detected. Fix errors and run again.",
                "before": None,
                "after": None,
                "outputs_match": None,
                "step_reduction_percent": 0.0,
            }
        else:
            opt_insts = _rehydrate_tac(opt_result["optimized_instructions"])
            execution = compare_execution(
                tac_insts,
                opt_insts,
                functions=opt_func_tacs,
                inputs=inputs,
                max_steps=max_steps,
            )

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
        "functions": [
            {"name": name, "return_type": meta["return_type"], "params": meta["params"]}
            for name, meta in func_tacs.items()
        ],
        "execution": execution,
        **opt_result,
    }


def execute_source(payload: dict[str, Any]) -> dict[str, Any]:
    code = str(payload.get("code", ""))
    opt_level = str(payload.get("opt_level", "O3")).upper().strip()
    if opt_level not in OPT_LEVEL_PRESETS:
        opt_level = "O3"
    raw_passes = payload.get("passes")
    enabled_passes = [str(p) for p in raw_passes] if isinstance(raw_passes, list) else None
    max_iterations = _safe_int(payload.get("max_iterations"), 8, 1, 20)
    max_steps = _safe_int(payload.get("max_steps"), DEFAULT_MAX_STEPS, 1, 50_000)
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else None

    language, tac_insts, diagnostics, _, _, func_tacs = _compile_source(
        code, str(payload.get("language", "c_like"))
    )
    errors = [d.to_dict() for d in diagnostics if d.severity == "error"]
    if errors:
        return {
            "language": language,
            "opt_level": opt_level,
            "status": "compile_error",
            "output": [],
            "return_value": None,
            "variables": {},
            "error": f"Execution blocked by {len(errors)} error(s).",
            "diagnostics": errors,
            "before": None,
            "after": None,
            "outputs_match": None,
            "step_reduction_percent": 0.0,
        }

    opt_result = optimize(
        tac_insts,
        enabled_passes=enabled_passes,
        opt_level=opt_level,
        max_iterations=max_iterations,
    )
    opt_insts = _rehydrate_tac(opt_result["optimized_instructions"])
    exec_result = compare_execution(
        tac_insts,
        opt_insts,
        functions=func_tacs,
        inputs=inputs,
        max_steps=max_steps,
    )
    return {
        "language": language,
        "opt_level": opt_level,
        "metrics": opt_result["metrics"],
        **exec_result,
    }


def compare_opt_levels(payload: dict[str, Any]) -> dict[str, Any]:
    code = str(payload.get("code", ""))
    max_iterations = _safe_int(payload.get("max_iterations"), 8, 1, 20)
    max_steps = _safe_int(payload.get("max_steps"), DEFAULT_MAX_STEPS, 1, 50_000)

    language, tac_insts, diagnostics, _, _, func_tacs = _compile_source(
        code, str(payload.get("language", "c_like"))
    )
    error_count = sum(1 for d in diagnostics if d.severity == "error")

    levels: List[dict[str, Any]] = []
    for level in ("O0", "O1", "O2", "O3"):
        opt = optimize(tac_insts, enabled_passes=None, opt_level=level, max_iterations=max_iterations)
        exec_steps = None
        exec_status = "skipped"
        if error_count == 0:
            opt_insts = _rehydrate_tac(opt["optimized_instructions"])
            ex = compare_execution(tac_insts, opt_insts, functions=func_tacs, max_steps=max_steps)
            exec_steps = ex["after"]["steps_executed"]
            exec_status = ex["after"]["status"]
        levels.append({
            "level": level,
            "passes_enabled": opt["enabled_passes"],
            "instructions": opt["metrics"]["optimized_instructions"],
            "original_instructions": opt["metrics"]["original_instructions"],
            "reduction_percent": opt["metrics"]["reduction_percent"],
            "estimated_cycles": opt["metrics"]["estimated_cycles_after"],
            "cycle_reduction_percent": opt["metrics"]["cycle_reduction_percent"],
            "transformations": opt["metrics"]["total_transformations"],
            "iterations": opt["metrics"]["iterations_run"],
            "temps": opt["metrics"]["optimized_temps"],
            "blocks": opt["metrics"]["optimized_blocks"],
            "runtime_steps": exec_steps,
            "runtime_status": exec_status,
        })

    return {
        "language": language,
        "error_count": error_count,
        "levels": levels,
    }


def format_source(code: str, language: str) -> dict[str, Any]:
    lang = str(language or "c_like").lower().strip()
    if lang == "tac":
        formatted_lines: List[str] = []
        for raw in code.splitlines():
            s = raw.strip()
            if not s:
                if formatted_lines and formatted_lines[-1] != "":
                    formatted_lines.append("")
                continue
            if s.startswith(("#", "//")):
                formatted_lines.append(s)
                continue
            # Normalize spacing around '=' and ',' without touching strings
            m_lbl = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$", s)
            if m_lbl:
                lbl, rest = m_lbl.group(1), m_lbl.group(2).strip()
                formatted_lines.append(f"{lbl}:")
                if rest:
                    formatted_lines.append(f"    {rest}")
                continue
            formatted_lines.append(f"    {s}" if formatted_lines and formatted_lines[-1].endswith(":") else s)
        while formatted_lines and formatted_lines[-1] == "":
            formatted_lines.pop()
        return {"language": "tac", "formatted": "\n".join(formatted_lines) + ("\n" if formatted_lines else "")}

    # C-like indentation formatter
    lines_out: List[str] = []
    indent = 0
    for raw in code.splitlines():
        s = raw.strip()
        if not s:
            if lines_out and lines_out[-1] != "":
                lines_out.append("")
            continue
        leading_close = s.startswith("}")
        if leading_close:
            indent = max(0, indent - 1)
        lines_out.append(("    " * indent) + s)
        # Count braces outside strings/comments
        in_str = False
        escaped = False
        i = 0
        opens = 0
        closes = 0
        while i < len(s):
            ch = s[i]
            if escaped:
                escaped = False
            elif in_str:
                if ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == "/" and i + 1 < len(s) and s[i + 1] == "/":
                    break
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    opens += 1
                elif ch == "}":
                    closes += 1
            i += 1
        delta = opens - closes + (1 if leading_close else 0)
        indent = max(0, indent + delta)
    while lines_out and lines_out[-1] == "":
        lines_out.pop()
    return {"language": "c_like", "formatted": "\n".join(lines_out) + ("\n" if lines_out else "")}


class OptiCoreHandler(BaseHTTPRequestHandler):
    server_version = f"OptiCore/{__version__}"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if os.environ.get("OPTICORE_QUIET") != "1":
            ts = datetime.now().strftime("%H:%M:%S")
            print(f"[{ts}] {self.address_string()} - {format % args}", flush=True)

    def _send_common_headers(self, is_api: bool = False) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if is_api:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Cache-Control", "no-store")
        else:
            self.send_header("Cache-Control", "no-cache")

    def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self._send_common_headers(is_api=True)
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
        self._send_common_headers(is_api=False)
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_common_headers(is_api=True)
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/health":
            self._send_json({
                "status": "ok",
                "version": __version__,
                "uptime_seconds": round(time.monotonic() - STARTED_AT, 1),
                "passes": PASS_CATALOG,
                "presets": OPT_LEVEL_PRESETS,
                "endpoints": [
                    "GET /api/health",
                    "GET /api/passes",
                    "GET /api/samples",
                    "GET /api/samples/<id>",
                    "POST /api/analyze",
                    "POST /api/execute",
                    "POST /api/compare",
                    "POST /api/format",
                    "GET /api/history",
                    "GET /api/history/<id>",
                    "POST /api/history",
                    "PATCH /api/history/<id>",
                    "DELETE /api/history/<id>",
                    "DELETE /api/history",
                ],
            })
            return
        if path == "/api/passes":
            self._send_json({"passes": PASS_CATALOG, "presets": OPT_LEVEL_PRESETS})
            return
        if path == "/api/samples":
            self._send_json({"samples": SAMPLES})
            return
        if path.startswith("/api/samples/"):
            sample_id = path.split("/api/samples/", 1)[1].strip()
            sample = next((s for s in SAMPLES if s["id"] == sample_id), None)
            if sample:
                self._send_json({"sample": sample})
            else:
                self._send_json({"error": "Sample not found"}, HTTPStatus.NOT_FOUND)
            return
        if path == "/api/history":
            self._send_json({"entries": HISTORY.list_entries()})
            return
        if path.startswith("/api/history/"):
            entry_id = path.split("/api/history/", 1)[1].strip()
            entry = HISTORY.get_entry(entry_id)
            if entry:
                self._send_json({"entry": entry})
            else:
                self._send_json({"error": "Snapshot not found"}, HTTPStatus.NOT_FOUND)
            return
        if path.startswith("/api/"):
            self._send_json({"error": "API endpoint not found"}, HTTPStatus.NOT_FOUND)
            return
        self._serve_static(path)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        try:
            if path == "/api/analyze":
                self._send_json(analyze_source(body))
                return
            if path == "/api/execute":
                self._send_json(execute_source(body))
                return
            if path == "/api/compare":
                self._send_json(compare_opt_levels(body))
                return
            if path == "/api/format":
                self._send_json(format_source(str(body.get("code", "")), str(body.get("language", "c_like"))))
                return
            if path == "/api/history":
                entry = HISTORY.add_entry(body)
                self._send_json({"entry": entry}, HTTPStatus.CREATED)
                return
            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
        except Exception as exc:  # pragma: no cover
            if os.environ.get("OPTICORE_QUIET") != "1":
                traceback.print_exc()
            self._send_json({"error": f"Server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle_update()

    def do_PUT(self) -> None:  # noqa: N802
        self._handle_update()

    def _handle_update(self) -> None:
        path = urlparse(self.path).path
        if not path.startswith("/api/history/"):
            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return
        try:
            body = self._read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        entry_id = path.split("/api/history/", 1)[1].strip()
        updated = HISTORY.update_entry(entry_id, body)
        if updated:
            self._send_json({"entry": updated})
        else:
            self._send_json({"error": "Snapshot not found"}, HTTPStatus.NOT_FOUND)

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


class OptiCoreHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def create_server(host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return OptiCoreHTTPServer((host, port), OptiCoreHandler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the OptiCore Compiler Optimization Toolkit server.")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = parser.parse_args()

    server = create_server(args.host, args.port)
    print(f"OptiCore v{__version__} running at http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down OptiCore server...", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
