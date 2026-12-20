"""Thread-safe local JSON store for saved optimization snapshots."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List

HISTORY_FILE = Path(__file__).resolve().parent / ".history.json"
MAX_ENTRIES = 25


class HistoryStore:
    def __init__(self, path: Path = HISTORY_FILE) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _read_all(self) -> List[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []

    def _write_all(self, entries: List[dict[str, Any]]) -> None:
        self.path.write_text(json.dumps(entries, indent=2), encoding="utf-8")

    def list_entries(self) -> List[dict[str, Any]]:
        with self._lock:
            return self._read_all()

    def add_entry(self, payload: dict[str, Any]) -> dict[str, Any]:
        entry = {
            "id": uuid.uuid4().hex[:10],
            "title": str(payload.get("title") or "Untitled Snapshot")[:80],
            "language": str(payload.get("language") or "c_like"),
            "opt_level": str(payload.get("opt_level") or "O3"),
            "code": str(payload.get("code") or ""),
            "metrics": payload.get("metrics") or {},
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        with self._lock:
            entries = self._read_all()
            entries.insert(0, entry)
            entries = entries[:MAX_ENTRIES]
            self._write_all(entries)
        return entry

    def get_entry(self, entry_id: str) -> dict[str, Any] | None:
        with self._lock:
            for e in self._read_all():
                if e.get("id") == entry_id:
                    return e
            return None

    def update_entry(self, entry_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            entries = self._read_all()
            for e in entries:
                if e.get("id") == entry_id:
                    if "title" in payload and str(payload["title"]).strip():
                        e["title"] = str(payload["title"]).strip()[:80]
                    if "code" in payload:
                        e["code"] = str(payload["code"])
                    if "language" in payload:
                        e["language"] = str(payload["language"])
                    if "opt_level" in payload:
                        e["opt_level"] = str(payload["opt_level"])
                    if "metrics" in payload and isinstance(payload["metrics"], dict):
                        e["metrics"] = payload["metrics"]
                    e["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    self._write_all(entries)
                    return e
            return None

    def delete_entry(self, entry_id: str) -> bool:
        with self._lock:
            entries = self._read_all()
            new_entries = [e for e in entries if e.get("id") != entry_id]
            if len(new_entries) == len(entries):
                return False
            self._write_all(new_entries)
            return True

    def clear(self) -> None:
        with self._lock:
            self._write_all([])
