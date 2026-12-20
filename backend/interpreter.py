"""Safe, sandboxed Three-Address Code (TAC) interpreter and runtime comparator."""

from __future__ import annotations

import math
import time
from typing import Any, Callable, Dict, List, Optional

from .models import TACInstruction, format_number, is_number, is_string_literal, is_temp_var, parse_number

DEFAULT_MAX_STEPS = 10_000
MAX_CALL_DEPTH = 128
MAX_OUTPUT_LINES = 500


def _decode_string(literal: str) -> str:
    inner = literal[1:-1]
    out: List[str] = []
    i = 0
    escapes = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'"}
    while i < len(inner):
        if inner[i] == "\\" and i + 1 < len(inner) and inner[i + 1] in escapes:
            out.append(escapes[inner[i + 1]])
            i += 2
        else:
            out.append(inner[i])
            i += 1
    return "".join(out)


def _format_runtime_value(val: Any) -> str:
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float)):
        return format_number(val)
    return str(val)


def _eval_binop_runtime(op: str, left: Any, right: Any) -> Any:
    if isinstance(left, str) or isinstance(right, str):
        if op == "+":
            return _format_runtime_value(left) + _format_runtime_value(right)
        if op == "==":
            return 1 if left == right else 0
        if op == "!=":
            return 1 if left != right else 0
        raise RuntimeError(f"Operator '{op}' cannot be applied to string values.")

    both_int = isinstance(left, int) and isinstance(right, int)
    if op == "+":
        return left + right
    if op == "-":
        return left - right
    if op == "*":
        return left * right
    if op == "/":
        if right == 0:
            raise ZeroDivisionError("Division by zero at runtime.")
        return left // right if both_int else left / right
    if op == "%":
        if right == 0:
            raise ZeroDivisionError("Modulo by zero at runtime.")
        return left % right
    if op == "==":
        return 1 if left == right else 0
    if op == "!=":
        return 1 if left != right else 0
    if op == "<":
        return 1 if left < right else 0
    if op == "<=":
        return 1 if left <= right else 0
    if op == ">":
        return 1 if left > right else 0
    if op == ">=":
        return 1 if left >= right else 0
    if op == "&&":
        return 1 if (left != 0 and right != 0) else 0
    if op == "||":
        return 1 if (left != 0 or right != 0) else 0
    if op == "<<":
        li, ri = int(left), int(right)
        if ri < 0 or ri > 62:
            raise RuntimeError(f"Shift count {ri} out of safe range (0..62).")
        return li << ri
    if op == ">>":
        li, ri = int(left), int(right)
        if ri < 0 or ri > 62:
            raise RuntimeError(f"Shift count {ri} out of safe range (0..62).")
        return li >> ri
    if op == "&":
        return int(left) & int(right)
    if op == "|":
        return int(left) | int(right)
    if op == "^":
        return int(left) ^ int(right)
    raise RuntimeError(f"Unsupported binary operator '{op}'.")


def _eval_unop_runtime(op: str, val: Any) -> Any:
    if isinstance(val, str):
        raise RuntimeError(f"Unary operator '{op}' cannot be applied to string.")
    if op == "-":
        return -val
    if op == "!":
        return 0 if val != 0 else 1
    if op == "~":
        return ~int(val)
    raise RuntimeError(f"Unsupported unary operator '{op}'.")


def _builtin_call(name: str, args: List[Any]) -> tuple[bool, Any]:
    builtins: Dict[str, Callable[..., Any]] = {
        "abs": lambda x: abs(x),
        "min": lambda *xs: min(xs) if xs else 0,
        "max": lambda *xs: max(xs) if xs else 0,
        "pow": lambda a, b: a ** b if abs(b) <= 64 else (_ for _ in ()).throw(RuntimeError("Exponent too large.")),
        "sqrt": lambda x: math.sqrt(x) if x >= 0 else (_ for _ in ()).throw(RuntimeError("sqrt of negative number.")),
        "floor": lambda x: math.floor(x),
        "ceil": lambda x: math.ceil(x),
    }
    fn = builtins.get(name)
    if fn is None:
        return False, None
    return True, fn(*args)


def execute_tac(
    instructions: List[TACInstruction],
    functions: Optional[Dict[str, Dict[str, Any]]] = None,
    inputs: Optional[Dict[str, int | float | str]] = None,
    max_steps: int = DEFAULT_MAX_STEPS,
) -> Dict[str, Any]:
    """Execute a TAC instruction list safely and return output, return value, steps, and variables."""
    safe_max_steps = max(1, min(int(max_steps), 50_000))
    func_table = functions or {}
    output: List[str] = []
    truncated = False
    steps = 0
    start_time = time.perf_counter()

    def build_label_map(insts: List[TACInstruction]) -> Dict[str, int]:
        lmap: Dict[str, int] = {}
        for idx, inst in enumerate(insts):
            if inst.kind == "label" and inst.label and inst.label not in lmap:
                lmap[inst.label] = idx
        return lmap

    def run_frame(
        insts: List[TACInstruction],
        env: Dict[str, Any],
        depth: int,
    ) -> Any:
        nonlocal steps, truncated
        if depth > MAX_CALL_DEPTH:
            raise RecursionError(f"Maximum call depth ({MAX_CALL_DEPTH}) exceeded.")

        labels = build_label_map(insts)
        param_stack: List[Any] = []
        pc = 0
        n = len(insts)

        def read_val(operand: Optional[str]) -> Any:
            if operand is None:
                return 0
            if is_string_literal(operand):
                return _decode_string(operand)
            if is_number(operand):
                return parse_number(operand)
            if operand in env:
                return env[operand]
            # Default uninitialized variable to 0 (standard forgiving VM behavior)
            return 0

        while pc < n:
            steps += 1
            if steps > safe_max_steps:
                raise RuntimeError(
                    f"Execution stopped after {safe_max_steps} steps (possible infinite loop)."
                )

            inst = insts[pc]
            k = inst.kind

            if k == "label":
                pc += 1
                continue

            if k == "assign":
                if inst.dest:
                    env[inst.dest] = read_val(inst.arg1)
                pc += 1
                continue

            if k == "binop":
                if inst.dest and inst.op:
                    env[inst.dest] = _eval_binop_runtime(inst.op, read_val(inst.arg1), read_val(inst.arg2))
                pc += 1
                continue

            if k == "unop":
                if inst.dest and inst.op:
                    env[inst.dest] = _eval_unop_runtime(inst.op, read_val(inst.arg1))
                pc += 1
                continue

            if k == "goto":
                if not inst.label or inst.label not in labels:
                    raise RuntimeError(f"Jump to undefined label '{inst.label}'.")
                pc = labels[inst.label]
                continue

            if k in ("if_goto", "if_false_goto"):
                if inst.op and inst.arg2 is not None:
                    cond_val = _eval_binop_runtime(inst.op, read_val(inst.arg1), read_val(inst.arg2))
                else:
                    cond_val = read_val(inst.arg1)
                truthy = bool(cond_val != 0) if not isinstance(cond_val, str) else bool(cond_val)
                should_jump = truthy if k == "if_goto" else (not truthy)
                if should_jump:
                    if not inst.label or inst.label not in labels:
                        raise RuntimeError(f"Jump to undefined label '{inst.label}'.")
                    pc = labels[inst.label]
                else:
                    pc += 1
                continue

            if k == "param":
                param_stack.append(read_val(inst.arg1))
                pc += 1
                continue

            if k == "call":
                fname = inst.arg1 or ""
                argc = int(inst.arg_count or 0)
                if argc > 0:
                    call_args = param_stack[-argc:]
                    param_stack = param_stack[:-argc]
                else:
                    call_args = []

                if fname in func_table:
                    fn_meta = func_table[fname]
                    fn_env: Dict[str, Any] = {}
                    for idx, pname in enumerate(fn_meta.get("params", [])):
                        fn_env[pname] = call_args[idx] if idx < len(call_args) else 0
                    ret = run_frame(fn_meta["instructions"], fn_env, depth + 1)
                else:
                    ok, ret = _builtin_call(fname, call_args)
                    if not ok:
                        raise RuntimeError(f"Undefined function '{fname}'.")

                if inst.dest:
                    env[inst.dest] = 0 if ret is None else ret
                pc += 1
                continue

            if k == "print":
                val = read_val(inst.arg1)
                if len(output) < MAX_OUTPUT_LINES:
                    output.append(_format_runtime_value(val))
                else:
                    truncated = True
                pc += 1
                continue

            if k == "return":
                return read_val(inst.arg1) if inst.arg1 is not None else None

            pc += 1

        return None

    top_env: Dict[str, Any] = {}
    if isinstance(inputs, dict):
        for k, v in inputs.items():
            if isinstance(k, str):
                top_env[k] = v

    error_msg: Optional[str] = None
    ret_val: Any = None
    status = "ok"
    try:
        ret_val = run_frame(instructions, top_env, 0)
    except Exception as exc:
        status = "runtime_error"
        error_msg = str(exc)

    elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)

    # Expose user-defined variables (hide internal compiler temporaries like t1, t2)
    clean_vars = {
        k: _format_runtime_value(v)
        for k, v in sorted(top_env.items())
        if not is_temp_var(k)
    }

    return {
        "status": status,
        "output": output,
        "output_truncated": truncated,
        "return_value": _format_runtime_value(ret_val) if ret_val is not None else None,
        "steps_executed": steps,
        "duration_ms": elapsed_ms,
        "variables": clean_vars,
        "error": error_msg,
    }


def compare_execution(
    original_tac: List[TACInstruction],
    optimized_tac: List[TACInstruction],
    functions: Optional[Dict[str, Dict[str, Any]]] = None,
    inputs: Optional[Dict[str, int | float | str]] = None,
    max_steps: int = DEFAULT_MAX_STEPS,
) -> Dict[str, Any]:
    """Run original and optimized TAC and compare outputs and runtime steps."""
    before = execute_tac(original_tac, functions=functions, inputs=inputs, max_steps=max_steps)
    after = execute_tac(optimized_tac, functions=functions, inputs=inputs, max_steps=max_steps)

    outputs_match = (
        before["status"] == after["status"]
        and before["output"] == after["output"]
        and before["return_value"] == after["return_value"]
    )
    b_steps = before["steps_executed"]
    a_steps = after["steps_executed"]
    step_red_pct = round(((b_steps - a_steps) / b_steps) * 100.0, 1) if b_steps > 0 else 0.0

    return {
        "status": after["status"],
        "output": after["output"],
        "return_value": after["return_value"],
        "variables": after["variables"],
        "error": after["error"],
        "before": before,
        "after": after,
        "outputs_match": outputs_match,
        "step_reduction_percent": step_red_pct,
    }
