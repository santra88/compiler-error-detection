"""Shared data models for OptiCore backend."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, List, Optional


@dataclass
class Diagnostic:
    severity: str  # "error" | "warning" | "info"
    phase: str     # "lexical" | "syntax" | "semantic" | "ir"
    message: str
    line: int = 1
    column: int = 1
    suggestion: Optional[str] = None
    code: str = "D000"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Token:
    kind: str
    value: str
    line: int
    column: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TACInstruction:
    kind: str  # label, assign, binop, unop, goto, if_goto, if_false_goto, param, call, print, return
    dest: Optional[str] = None
    op: Optional[str] = None
    arg1: Optional[str] = None
    arg2: Optional[str] = None
    label: Optional[str] = None
    src_line: Optional[int] = None
    arg_count: Optional[int] = None
    meta: dict[str, Any] = field(default_factory=dict)

    def format(self) -> str:
        k = self.kind
        if k == "label":
            return f"{self.label}:"
        if k == "assign":
            return f"{self.dest} = {self.arg1}"
        if k == "binop":
            return f"{self.dest} = {self.arg1} {self.op} {self.arg2}"
        if k == "unop":
            return f"{self.dest} = {self.op}{self.arg1}"
        if k == "goto":
            return f"goto {self.label}"
        if k == "if_goto":
            if self.op and self.arg2 is not None:
                return f"if {self.arg1} {self.op} {self.arg2} goto {self.label}"
            return f"if {self.arg1} goto {self.label}"
        if k == "if_false_goto":
            if self.op and self.arg2 is not None:
                return f"ifFalse {self.arg1} {self.op} {self.arg2} goto {self.label}"
            return f"ifFalse {self.arg1} goto {self.label}"
        if k == "param":
            return f"param {self.arg1}"
        if k == "call":
            cnt = self.arg_count if self.arg_count is not None else 0
            if self.dest:
                return f"{self.dest} = call {self.arg1}, {cnt}"
            return f"call {self.arg1}, {cnt}"
        if k == "print":
            return f"print {self.arg1}"
        if k == "return":
            return f"return {self.arg1}" if self.arg1 is not None else "return"
        return ""

    def clone(self) -> "TACInstruction":
        return TACInstruction(
            kind=self.kind,
            dest=self.dest,
            op=self.op,
            arg1=self.arg1,
            arg2=self.arg2,
            label=self.label,
            src_line=self.src_line,
            arg_count=self.arg_count,
            meta=dict(self.meta),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "text": self.format(),
            "dest": self.dest,
            "op": self.op,
            "arg1": self.arg1,
            "arg2": self.arg2,
            "label": self.label,
            "src_line": self.src_line,
            "arg_count": self.arg_count,
        }


@dataclass
class OptChange:
    pass_name: str
    rule: str
    before: str
    after: str
    line: Optional[int]
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def is_number(value: Optional[str]) -> bool:
    if value is None:
        return False
    try:
        float(value)
        return True
    except ValueError:
        return False


def is_int_literal(value: Optional[str]) -> bool:
    if value is None:
        return False
    s = value.strip()
    if s.startswith(("+", "-")):
        return s[1:].isdigit() and len(s) > 1
    return s.isdigit()


def parse_number(value: str) -> int | float:
    if is_int_literal(value):
        return int(value)
    return float(value)


def format_number(value: int | float) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if value == int(value):
        return str(int(value))
    return f"{value:.6g}"


def is_string_literal(value: Optional[str]) -> bool:
    if value is None or len(value) < 2:
        return False
    return (value[0] == '"' and value[-1] == '"') or (value[0] == "'" and value[-1] == "'")


def is_temp_var(name: Optional[str]) -> bool:
    if not name:
        return False
    return len(name) >= 2 and name[0] == "t" and name[1:].isdigit()
