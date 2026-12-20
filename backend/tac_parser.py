"""Three-Address Code (TAC) parser, validator, and error detector."""

from __future__ import annotations

import re
from typing import List, Tuple

from .models import Diagnostic, TACInstruction, Token, is_number, is_string_literal

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
BIN_OPS = {
    "+", "-", "*", "/", "%",
    "==", "!=", "<", "<=", ">", ">=",
    "&&", "||", "<<", ">>", "&", "|", "^",
}
REL_OPS = {"==", "!=", "<", "<=", ">", ">="}
UN_OPS = {"-", "!", "~"}

TOKEN_SPEC = [
    ("SKIP", r"[ \t\r]+"),
    ("STRING", r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''),
    ("OP2", r"==|!=|<=|>=|&&|\|\||<<|>>"),
    ("OP1", r"[+\-*/%<>&|^!~=:,]"),
    ("FLOAT", r"\d+\.\d+"),
    ("INT", r"\d+"),
    ("IDENT", r"[A-Za-z_][A-Za-z0-9_]*"),
    ("UNKNOWN", r"."),
]
MASTER_RE = re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in TOKEN_SPEC))


def _is_operand(s: str) -> bool:
    return bool(IDENT_RE.match(s) or NUM_RE.match(s) or is_string_literal(s))


def tokenize_tac(source: str) -> List[Token]:
    tokens: List[Token] = []
    for line_no, raw_line in enumerate(source.splitlines(), start=1):
        line = _strip_comment(raw_line)
        if not line.strip():
            continue
        for match in MASTER_RE.finditer(line):
            kind = match.lastgroup or "UNKNOWN"
            if kind == "SKIP":
                continue
            value = match.group()
            col = match.start() + 1
            tokens.append(Token(kind=kind, value=value, line=line_no, column=col))
    return tokens


def _strip_comment(line: str) -> str:
    in_str = None
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_str:
            if ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ('"', "'"):
            in_str = ch
            continue
        if ch == "#":
            line = line[:idx]
            break
        if ch == "/" and idx + 1 < len(line) and line[idx + 1] == "/":
            line = line[:idx]
            break
    # Optional trailing C-style semicolon
    line = line.strip()
    if line.endswith(";"):
        line = line[:-1].rstrip()
    return line


def _parse_cond(cond_str: str) -> Tuple[str | None, str | None, str | None]:
    parts = cond_str.split()
    if len(parts) == 1 and _is_operand(parts[0]):
        return parts[0], None, None
    if len(parts) == 3 and _is_operand(parts[0]) and parts[1] in BIN_OPS and _is_operand(parts[2]):
        return parts[0], parts[1], parts[2]
    return None, None, None


def parse_tac(source: str) -> Tuple[List[TACInstruction], List[Diagnostic], List[Token]]:
    instructions: List[TACInstruction] = []
    diagnostics: List[Diagnostic] = []
    tokens = tokenize_tac(source)

    label_re = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$")
    goto_re = re.compile(r"^goto\s+([A-Za-z_][A-Za-z0-9_]*)$", re.IGNORECASE)
    if_goto_re = re.compile(r"^(if|ifFalse|if_false)\s+(.+?)\s+goto\s+([A-Za-z_][A-Za-z0-9_]*)$", re.IGNORECASE)
    call_assign_re = re.compile(
        r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*call\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*,\s*(\d+))?$",
        re.IGNORECASE,
    )
    call_void_re = re.compile(r"^call\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*,\s*(\d+))?$", re.IGNORECASE)
    param_re = re.compile(r"^param\s+([^\s]+)$", re.IGNORECASE)
    print_re = re.compile(r'^print\s+("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[^\s]+)$', re.IGNORECASE)
    return_re = re.compile(r"^return(?:\s+([^\s]+))?$", re.IGNORECASE)
    assign_re = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$")

    defined_labels: dict[str, int] = {}

    for line_no, raw_line in enumerate(source.splitlines(), start=1):
        line = _strip_comment(raw_line)
        if not line:
            continue

        # Handle label prefix (possibly followed by an instruction on the same line)
        lbl_match = label_re.match(line)
        if lbl_match:
            lbl = lbl_match.group(1)
            rest = lbl_match.group(2).strip()
            if lbl in defined_labels:
                diagnostics.append(Diagnostic(
                    severity="error",
                    phase="syntax",
                    code="TAC101",
                    message=f"Duplicate label '{lbl}' (first defined on line {defined_labels[lbl]}).",
                    line=line_no,
                    column=1,
                    suggestion=f"Rename label '{lbl}' to a unique name such as '{lbl}_2'.",
                ))
            else:
                defined_labels[lbl] = line_no
            instructions.append(TACInstruction(kind="label", label=lbl, src_line=line_no))
            if not rest:
                continue
            line = rest

        # goto L
        m = goto_re.match(line)
        if m:
            instructions.append(TACInstruction(kind="goto", label=m.group(1), src_line=line_no))
            continue

        # if / ifFalse cond goto L
        m = if_goto_re.match(line)
        if m:
            kw = m.group(1).lower()
            cond_text = m.group(2).strip()
            target = m.group(3)
            a1, op, a2 = _parse_cond(cond_text)
            if a1 is None:
                diagnostics.append(Diagnostic(
                    severity="error",
                    phase="syntax",
                    code="TAC102",
                    message=f"Invalid branch condition '{cond_text}'.",
                    line=line_no,
                    column=1,
                    suggestion="Use a single operand (e.g. 'if t1 goto L1') or binary comparison (e.g. 'if a < b goto L1').",
                ))
                continue
            kind = "if_false_goto" if kw in ("iffalse", "if_false") else "if_goto"
            instructions.append(TACInstruction(
                kind=kind, arg1=a1, op=op, arg2=a2, label=target, src_line=line_no
            ))
            continue

        # x = call fn, n
        m = call_assign_re.match(line)
        if m:
            cnt = int(m.group(3)) if m.group(3) is not None else 0
            instructions.append(TACInstruction(
                kind="call", dest=m.group(1), arg1=m.group(2), arg_count=cnt, src_line=line_no
            ))
            continue

        # call fn, n
        m = call_void_re.match(line)
        if m:
            cnt = int(m.group(2)) if m.group(2) is not None else 0
            instructions.append(TACInstruction(
                kind="call", arg1=m.group(1), arg_count=cnt, src_line=line_no
            ))
            continue

        # param x
        m = param_re.match(line)
        if m and _is_operand(m.group(1)):
            instructions.append(TACInstruction(kind="param", arg1=m.group(1), src_line=line_no))
            continue

        # print x
        m = print_re.match(line)
        if m and _is_operand(m.group(1)):
            instructions.append(TACInstruction(kind="print", arg1=m.group(1), src_line=line_no))
            continue

        # return [x]
        m = return_re.match(line)
        if m:
            val = m.group(1)
            if val is not None and not _is_operand(val):
                diagnostics.append(Diagnostic(
                    severity="error",
                    phase="syntax",
                    code="TAC103",
                    message=f"Invalid return operand '{val}'.",
                    line=line_no,
                    column=1,
                    suggestion="Return a single variable or constant literal.",
                ))
                continue
            instructions.append(TACInstruction(kind="return", arg1=val, src_line=line_no))
            continue

        # Assignment: dest = rhs
        m = assign_re.match(line)
        if m:
            dest = m.group(1)
            rhs = m.group(2).strip()
            inst = _parse_rhs(dest, rhs, line_no, diagnostics)
            if inst:
                instructions.append(inst)
            continue

        diagnostics.append(Diagnostic(
            severity="error",
            phase="syntax",
            code="TAC100",
            message=f"Unrecognized TAC statement: '{line}'.",
            line=line_no,
            column=1,
            suggestion="Supported forms: 'x = y', 't = a + b', 't = -a', 'L1:', 'goto L1', 'if a < b goto L1', 'ifFalse c goto L1', 'param x', 'call f, 1', 'print x', 'return x'.",
        ))

    _validate_tac(instructions, defined_labels, diagnostics)
    return instructions, diagnostics, tokens


def _parse_rhs(dest: str, rhs: str, line_no: int, diagnostics: List[Diagnostic]) -> TACInstruction | None:
    # Single operand
    if _is_operand(rhs):
        return TACInstruction(kind="assign", dest=dest, arg1=rhs, src_line=line_no)

    # Unary op attached: -x, !x, ~x
    if len(rhs) >= 2 and rhs[0] in UN_OPS and _is_operand(rhs[1:].strip()):
        op = rhs[0]
        arg = rhs[1:].strip()
        if op == "-" and is_number(arg):
            return TACInstruction(kind="assign", dest=dest, arg1=f"-{arg}", src_line=line_no)
        return TACInstruction(kind="unop", dest=dest, op=op, arg1=arg, src_line=line_no)

    # Binary op: tokenize strictly with spaces or single operator split
    bin_match = re.match(
        r"^(-?\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*)\s*(==|!=|<=|>=|&&|\|\||<<|>>|[+\-*/%<>&|^])\s*(-?\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*)$",
        rhs,
    )
    if bin_match:
        a1, op, a2 = bin_match.group(1), bin_match.group(2), bin_match.group(3)
        if op in BIN_OPS:
            return TACInstruction(kind="binop", dest=dest, op=op, arg1=a1, arg2=a2, src_line=line_no)

    diagnostics.append(Diagnostic(
        severity="error",
        phase="syntax",
        code="TAC104",
        message=f"Invalid right-hand side expression '{rhs}' in assignment to '{dest}'.",
        line=line_no,
        column=1,
        suggestion="Three-Address Code allows at most one operator per instruction (e.g. 't1 = a + b'). Break complex expressions into temporaries.",
    ))
    return None


def _validate_tac(
    instructions: List[TACInstruction],
    defined_labels: dict[str, int],
    diagnostics: List[Diagnostic],
) -> None:
    referenced_labels: set[str] = set()
    defined_vars: set[str] = set()
    after_terminator = False
    terminator_line = 0

    for idx, inst in enumerate(instructions):
        line_no = inst.src_line or 1

        if inst.kind == "label":
            after_terminator = False
            continue

        if after_terminator:
            diagnostics.append(Diagnostic(
                severity="warning",
                phase="semantic",
                code="TAC201",
                message=f"Unreachable instruction '{inst.format()}' after unconditional jump/return on line {terminator_line}.",
                line=line_no,
                column=1,
                suggestion="Remove dead code or add a reachable label before this instruction.",
            ))
            after_terminator = False

        # Check jump targets
        if inst.kind in ("goto", "if_goto", "if_false_goto") and inst.label:
            referenced_labels.add(inst.label)
            if inst.label not in defined_labels:
                diagnostics.append(Diagnostic(
                    severity="error",
                    phase="semantic",
                    code="TAC202",
                    message=f"Undefined label target '{inst.label}'.",
                    line=line_no,
                    column=1,
                    suggestion=f"Define '{inst.label}:' or check the label spelling.",
                ))

        # Check redundant jump to next label
        if inst.kind == "goto" and idx + 1 < len(instructions):
            nxt = instructions[idx + 1]
            if nxt.kind == "label" and nxt.label == inst.label:
                diagnostics.append(Diagnostic(
                    severity="info",
                    phase="ir",
                    code="TAC301",
                    message=f"Redundant 'goto {inst.label}' jumps to the immediately following label.",
                    line=line_no,
                    column=1,
                    suggestion="Peephole optimization can safely remove this jump.",
                ))

        # Check division/modulo by literal zero
        if inst.kind == "binop" and inst.op in ("/", "%") and is_number(inst.arg2):
            if float(inst.arg2) == 0.0:
                diagnostics.append(Diagnostic(
                    severity="error",
                    phase="semantic",
                    code="TAC203",
                    message=f"Division or modulo by zero in '{inst.format()}'.",
                    line=line_no,
                    column=1,
                    suggestion="Replace divisor '0' with a non-zero value or guard the operation.",
                ))

        # Self-assignment
        if inst.kind == "assign" and inst.dest == inst.arg1:
            diagnostics.append(Diagnostic(
                severity="warning",
                phase="ir",
                code="TAC204",
                message=f"Redundant self-assignment '{inst.dest} = {inst.arg1}'.",
                line=line_no,
                column=1,
                suggestion="Remove this no-op instruction.",
            ))

        # Track potentially uninitialized reads (heuristic linear scan)
        for operand in _read_operands(inst):
            if operand and not is_number(operand) and not is_string_literal(operand) and operand not in defined_vars:
                # Avoid spamming if already warned for same var? Keep it per first occurrence
                diagnostics.append(Diagnostic(
                    severity="warning",
                    phase="semantic",
                    code="TAC205",
                    message=f"Variable '{operand}' may be used before being assigned in this TAC stream.",
                    line=line_no,
                    column=1,
                    suggestion=f"Assign an initial value to '{operand}' before reading it (or treat it as an input parameter).",
                ))
                defined_vars.add(operand)

        if inst.dest:
            defined_vars.add(inst.dest)

        if inst.kind in ("goto", "return"):
            after_terminator = True
            terminator_line = line_no

    # Check unused labels (info)
    for lbl, line_no in defined_labels.items():
        if lbl not in referenced_labels:
            diagnostics.append(Diagnostic(
                severity="info",
                phase="ir",
                code="TAC302",
                message=f"Label '{lbl}' is never targeted by any jump instruction.",
                line=line_no,
                column=1,
                suggestion="Peephole optimization can remove unused labels.",
            ))


def _read_operands(inst: TACInstruction) -> List[str]:
    ops: List[str] = []
    if inst.kind == "assign":
        if inst.arg1:
            ops.append(inst.arg1)
    elif inst.kind == "binop":
        if inst.arg1:
            ops.append(inst.arg1)
        if inst.arg2:
            ops.append(inst.arg2)
    elif inst.kind == "unop":
        if inst.arg1:
            ops.append(inst.arg1)
    elif inst.kind in ("if_goto", "if_false_goto"):
        if inst.arg1:
            ops.append(inst.arg1)
        if inst.arg2:
            ops.append(inst.arg2)
    elif inst.kind in ("param", "print", "return"):
        if inst.arg1:
            ops.append(inst.arg1)
    return ops
