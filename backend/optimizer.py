"""Multi-pass Three-Address Code (TAC) optimizer engine."""

from __future__ import annotations

import difflib
import math
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .cfg import build_cfg
from .models import (
    OptChange,
    TACInstruction,
    format_number,
    is_int_literal,
    is_number,
    is_string_literal,
    is_temp_var,
    parse_number,
)

PASS_CATALOG: List[dict[str, str]] = [
    {
        "id": "constant_folding",
        "name": "Constant Folding",
        "short": "CF",
        "description": "Evaluates arithmetic, relational, and logical expressions whose operands are compile-time constants.",
    },
    {
        "id": "constant_propagation",
        "name": "Constant Propagation",
        "short": "CP",
        "description": "Replaces variable reads with their known constant values within basic blocks.",
    },
    {
        "id": "copy_propagation",
        "name": "Copy Propagation",
        "short": "CopyP",
        "description": "Replaces uses of copied variables (x = y) with the original source variable when safe.",
    },
    {
        "id": "algebraic_simplification",
        "name": "Algebraic Simplification",
        "short": "Alg",
        "description": "Simplifies identities like x + 0 -> x, x * 1 -> x, x * 0 -> 0, x - x -> 0, and double negations.",
    },
    {
        "id": "strength_reduction",
        "name": "Strength Reduction",
        "short": "SR",
        "description": "Replaces costly multiplies/divides by powers of two with shifts or additions.",
    },
    {
        "id": "cse",
        "name": "Common Subexpression Elimination",
        "short": "CSE",
        "description": "Reuses previously computed pure expressions within the same basic block.",
    },
    {
        "id": "licm",
        "name": "Loop-Invariant Code Motion",
        "short": "LICM",
        "description": "Hoists loop-invariant pure computations out of natural loops into a pre-header.",
    },
    {
        "id": "dead_code_elimination",
        "name": "Dead Code Elimination",
        "short": "DCE",
        "description": "Removes constant dead branches, unreachable basic blocks, and unused variable assignments via liveness analysis.",
    },
    {
        "id": "peephole",
        "name": "Peephole Optimization",
        "short": "PH",
        "description": "Eliminates redundant jumps, threads jump chains, removes self-assignments, and drops unused labels.",
    },
]

OPT_LEVEL_PRESETS: Dict[str, List[str]] = {
    "O0": [],
    "O1": ["constant_folding", "constant_propagation", "algebraic_simplification", "peephole"],
    "O2": [
        "constant_folding",
        "constant_propagation",
        "copy_propagation",
        "algebraic_simplification",
        "strength_reduction",
        "cse",
        "dead_code_elimination",
        "peephole",
    ],
    "O3": [p["id"] for p in PASS_CATALOG],
}

COMMUTATIVE_OPS = {"+", "*", "==", "!=", "&&", "||", "&", "|", "^"}


# ---------- Cost Model ----------

def estimate_cycles(instructions: List[TACInstruction]) -> int:
    total = 0
    for inst in instructions:
        k = inst.kind
        if k == "label":
            continue
        elif k in ("assign", "param"):
            total += 1
        elif k == "unop":
            total += 1
        elif k == "binop":
            if inst.op in ("/", "%"):
                total += 10
            elif inst.op == "*":
                total += 3
            else:
                total += 1
        elif k in ("goto", "if_goto", "if_false_goto"):
            total += 2
        elif k == "call":
            total += 5
        elif k == "print":
            total += 4
        elif k == "return":
            total += 1
    return total


def count_temps(instructions: List[TACInstruction]) -> int:
    temps: Set[str] = set()
    for inst in instructions:
        for val in (inst.dest, inst.arg1, inst.arg2):
            if is_temp_var(val):
                temps.add(val)  # type: ignore[arg-type]
    return len(temps)


def _read_vars(inst: TACInstruction) -> List[str]:
    out: List[str] = []
    def add_if_var(v: Optional[str]) -> None:
        if v and not is_number(v) and not is_string_literal(v):
            out.append(v)
    if inst.kind in ("assign", "unop", "param", "print", "return"):
        add_if_var(inst.arg1)
    elif inst.kind == "binop":
        add_if_var(inst.arg1)
        add_if_var(inst.arg2)
    elif inst.kind in ("if_goto", "if_false_goto"):
        add_if_var(inst.arg1)
        add_if_var(inst.arg2)
    return out


def _eval_binop(op: str, a_str: str, b_str: str) -> Optional[str]:
    if not (is_number(a_str) and is_number(b_str)):
        return None
    a = parse_number(a_str)
    b = parse_number(b_str)
    both_int = isinstance(a, int) and isinstance(b, int)
    try:
        if op == "+":
            res = a + b
        elif op == "-":
            res = a - b
        elif op == "*":
            res = a * b
        elif op == "/":
            if b == 0:
                return None
            res = a // b if both_int else a / b
        elif op == "%":
            if b == 0:
                return None
            res = a % b
        elif op == "==":
            return "1" if a == b else "0"
        elif op == "!=":
            return "1" if a != b else "0"
        elif op == "<":
            return "1" if a < b else "0"
        elif op == "<=":
            return "1" if a <= b else "0"
        elif op == ">":
            return "1" if a > b else "0"
        elif op == ">=":
            return "1" if a >= b else "0"
        elif op == "&&":
            return "1" if (a != 0 and b != 0) else "0"
        elif op == "||":
            return "1" if (a != 0 or b != 0) else "0"
        elif op == "<<" and both_int and 0 <= b <= 62:
            res = a << b
        elif op == ">>" and both_int and 0 <= b <= 62:
            res = a >> b
        elif op == "&" and both_int:
            res = a & b
        elif op == "|" and both_int:
            res = a | b
        elif op == "^" and both_int:
            res = a ^ b
        else:
            return None
        return format_number(res)
    except (ZeroDivisionError, OverflowError, ValueError):
        return None


def _eval_unop(op: str, a_str: str) -> Optional[str]:
    if not is_number(a_str):
        return None
    a = parse_number(a_str)
    if op == "-":
        return format_number(-a)
    if op == "!":
        return "0" if a != 0 else "1"
    if op == "~" and isinstance(a, int):
        return format_number(~a)
    return None


def _is_power_of_two(n: int) -> Optional[int]:
    if n >= 2 and (n & (n - 1)) == 0:
        return int(math.log2(n))
    return None


# ---------- Pass 1: Constant Folding ----------

def pass_constant_folding(instructions: List[TACInstruction]) -> Tuple[List[TACInstruction], List[OptChange]]:
    out: List[TACInstruction] = []
    changes: List[OptChange] = []

    for inst in instructions:
        cur = inst.clone()
        before = cur.format()

        if cur.kind == "binop" and cur.op and cur.arg1 and cur.arg2:
            folded = _eval_binop(cur.op, cur.arg1, cur.arg2)
            if folded is not None:
                cur = TACInstruction("assign", dest=cur.dest, arg1=folded, src_line=cur.src_line)
                changes.append(OptChange(
                    pass_name="constant_folding",
                    rule=f"Fold '{inst.arg1} {inst.op} {inst.arg2}'",
                    before=before,
                    after=cur.format(),
                    line=cur.src_line,
                    explanation=f"Both operands are constants, so '{inst.arg1} {inst.op} {inst.arg2}' evaluates to {folded} at compile time.",
                ))

        elif cur.kind == "unop" and cur.op and cur.arg1:
            folded = _eval_unop(cur.op, cur.arg1)
            if folded is not None:
                cur = TACInstruction("assign", dest=cur.dest, arg1=folded, src_line=cur.src_line)
                changes.append(OptChange(
                    pass_name="constant_folding",
                    rule=f"Fold '{inst.op}{inst.arg1}'",
                    before=before,
                    after=cur.format(),
                    line=cur.src_line,
                    explanation=f"Unary constant expression '{inst.op}{inst.arg1}' folds directly to {folded}.",
                ))

        elif cur.kind in ("if_goto", "if_false_goto") and cur.op and cur.arg1 and cur.arg2:
            folded = _eval_binop(cur.op, cur.arg1, cur.arg2)
            if folded is not None:
                cur = TACInstruction(cur.kind, arg1=folded, label=cur.label, src_line=cur.src_line)
                changes.append(OptChange(
                    pass_name="constant_folding",
                    rule="Fold branch condition",
                    before=before,
                    after=cur.format(),
                    line=cur.src_line,
                    explanation=f"Branch condition '{inst.arg1} {inst.op} {inst.arg2}' is always {folded}.",
                ))

        out.append(cur)
    return out, changes


# ---------- Pass 2: Constant Propagation ----------

def pass_constant_propagation(instructions: List[TACInstruction]) -> Tuple[List[TACInstruction], List[OptChange]]:
    out: List[TACInstruction] = []
    changes: List[OptChange] = []
    consts: Dict[str, str] = {}

    for inst in instructions:
        cur = inst.clone()
        before = cur.format()

        # Reset at basic block boundaries (labels)
        if cur.kind == "label":
            consts.clear()
            out.append(cur)
            continue

        replaced = False
        if cur.kind in ("assign", "unop", "param", "print", "return"):
            if cur.arg1 and cur.arg1 in consts:
                cur.arg1 = consts[cur.arg1]
                replaced = True
        elif cur.kind == "binop":
            if cur.arg1 and cur.arg1 in consts:
                cur.arg1 = consts[cur.arg1]
                replaced = True
            if cur.arg2 and cur.arg2 in consts:
                cur.arg2 = consts[cur.arg2]
                replaced = True
        elif cur.kind in ("if_goto", "if_false_goto"):
            if cur.arg1 and cur.arg1 in consts:
                cur.arg1 = consts[cur.arg1]
                replaced = True
            if cur.arg2 and cur.arg2 in consts:
                cur.arg2 = consts[cur.arg2]
                replaced = True

        if replaced and cur.format() != before:
            changes.append(OptChange(
                pass_name="constant_propagation",
                rule="Substitute known constant",
                before=before,
                after=cur.format(),
                line=cur.src_line,
                explanation="Replaced variable reference with its known constant value in the current basic block.",
            ))

        # Update table
        if cur.dest:
            if cur.kind == "assign" and is_number(cur.arg1):
                consts[cur.dest] = cur.arg1  # type: ignore[assignment]
            else:
                consts.pop(cur.dest, None)

        out.append(cur)
        # Clear after jumps/returns
        if cur.kind in ("goto", "if_goto", "if_false_goto", "return"):
            consts.clear()

    return out, changes


# ---------- Pass 3: Copy Propagation ----------

def pass_copy_propagation(instructions: List[TACInstruction]) -> Tuple[List[TACInstruction], List[OptChange]]:
    out: List[TACInstruction] = []
    changes: List[OptChange] = []
    copies: Dict[str, str] = {}

    def resolve(name: str) -> str:
        seen: Set[str] = set()
        cur = name
        while cur in copies and cur not in seen:
            seen.add(cur)
            cur = copies[cur]
        return cur

    for inst in instructions:
        cur = inst.clone()
        before = cur.format()

        if cur.kind == "label":
            copies.clear()
            out.append(cur)
            continue

        def maybe_sub(val: Optional[str]) -> Optional[str]:
            if val and not is_number(val) and not is_string_literal(val):
                r = resolve(val)
                if r != val:
                    return r
            return val

        if cur.kind in ("assign", "unop", "param", "print", "return"):
            cur.arg1 = maybe_sub(cur.arg1)
        elif cur.kind == "binop":
            cur.arg1 = maybe_sub(cur.arg1)
            cur.arg2 = maybe_sub(cur.arg2)
        elif cur.kind in ("if_goto", "if_false_goto"):
            cur.arg1 = maybe_sub(cur.arg1)
            cur.arg2 = maybe_sub(cur.arg2)

        if cur.format() != before:
            changes.append(OptChange(
                pass_name="copy_propagation",
                rule="Propagate copy",
                before=before,
                after=cur.format(),
                line=cur.src_line,
                explanation="Replaced variable use with the variable it was copied from.",
            ))

        # Invalidate any copy that reads or writes cur.dest
        if cur.dest:
            copies = {k: v for k, v in copies.items() if k != cur.dest and v != cur.dest}
            if cur.kind == "assign" and cur.arg1 and not is_number(cur.arg1) and not is_string_literal(cur.arg1) and cur.arg1 != cur.dest:
                copies[cur.dest] = cur.arg1

        out.append(cur)
        if cur.kind in ("goto", "if_goto", "if_false_goto", "return"):
            copies.clear()

    return out, changes


# ---------- Pass 4: Algebraic Simplification ----------

def pass_algebraic_simplification(instructions: List[TACInstruction]) -> Tuple[List[TACInstruction], List[OptChange]]:
    out: List[TACInstruction] = []
    changes: List[OptChange] = []

    for inst in instructions:
        cur = inst.clone()
        before = cur.format()

        if cur.kind == "binop" and cur.op and cur.arg1 is not None and cur.arg2 is not None:
            a, op, b = cur.arg1, cur.op, cur.arg2
            rule: Optional[str] = None
            expl: Optional[str] = None
            new_inst: Optional[TACInstruction] = None

            if op == "+" and b in ("0", "0.0"):
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x + 0 -> x", "Adding zero is an identity operation."
            elif op == "+" and a in ("0", "0.0"):
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=b, src_line=cur.src_line), "0 + x -> x", "Adding zero is an identity operation."
            elif op == "-" and b in ("0", "0.0"):
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x - 0 -> x", "Subtracting zero leaves the operand unchanged."
            elif op == "-" and a in ("0", "0.0"):
                new_inst, rule, expl = TACInstruction("unop", cur.dest, op="-", arg1=b, src_line=cur.src_line), "0 - x -> -x", "Zero minus an operand simplifies to unary negation."
            elif op == "-" and a == b:
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1="0", src_line=cur.src_line), "x - x -> 0", "Subtracting a value from itself always yields 0."
            elif op == "*" and b in ("1", "1.0"):
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x * 1 -> x", "Multiplying by 1 is an identity operation."
            elif op == "*" and a in ("1", "1.0"):
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=b, src_line=cur.src_line), "1 * x -> x", "Multiplying by 1 is an identity operation."
            elif op == "*" and (a in ("0", "0.0") or b in ("0", "0.0")):
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1="0", src_line=cur.src_line), "x * 0 -> 0", "Multiplying by 0 always yields 0."
            elif op == "/" and b in ("1", "1.0"):
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x / 1 -> x", "Dividing by 1 leaves the operand unchanged."
            elif op == "/" and a == b and a != "0":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1="1", src_line=cur.src_line), "x / x -> 1", "Dividing a non-zero variable by itself yields 1."
            elif op == "%" and b == "1":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1="0", src_line=cur.src_line), "x % 1 -> 0", "Modulo 1 always yields 0 for integers."
            elif op == "&&" and b == "1":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x && 1 -> x", "Logical AND with true returns the other operand."
            elif op == "&&" and a == "1":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=b, src_line=cur.src_line), "1 && x -> x", "Logical AND with true returns the other operand."
            elif op == "&&" and (a == "0" or b == "0"):
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1="0", src_line=cur.src_line), "x && 0 -> 0", "Logical AND with false is always 0."
            elif op == "||" and b == "0":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x || 0 -> x", "Logical OR with false returns the other operand."
            elif op == "||" and a == "0":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=b, src_line=cur.src_line), "0 || x -> x", "Logical OR with false returns the other operand."
            elif op == "||" and (a == "1" or b == "1"):
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1="1", src_line=cur.src_line), "x || 1 -> 1", "Logical OR with true is always 1."
            elif op == "^" and b == "0":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x ^ 0 -> x", "XOR with 0 leaves the operand unchanged."
            elif op == "^" and a == b:
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1="0", src_line=cur.src_line), "x ^ x -> 0", "XOR of a value with itself yields 0."
            elif op == "|" and b == "0":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x | 0 -> x", "Bitwise OR with 0 is an identity operation."
            elif op == "|" and a == b:
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x | x -> x", "Bitwise OR of a value with itself yields itself."
            elif op == "&" and b == "0":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1="0", src_line=cur.src_line), "x & 0 -> 0", "Bitwise AND with 0 is always 0."
            elif op == "&" and a == b:
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x & x -> x", "Bitwise AND of a value with itself yields itself."
            elif op == "<<" and b == "0":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x << 0 -> x", "Shifting left by 0 bits leaves the value unchanged."
            elif op == ">>" and b == "0":
                new_inst, rule, expl = TACInstruction("assign", cur.dest, arg1=a, src_line=cur.src_line), "x >> 0 -> x", "Shifting right by 0 bits leaves the value unchanged."

            if new_inst and rule and expl:
                cur = new_inst
                changes.append(OptChange(
                    pass_name="algebraic_simplification",
                    rule=rule,
                    before=before,
                    after=cur.format(),
                    line=cur.src_line,
                    explanation=expl,
                ))

        out.append(cur)
    return out, changes


# ---------- Pass 5: Strength Reduction ----------

def pass_strength_reduction(instructions: List[TACInstruction]) -> Tuple[List[TACInstruction], List[OptChange]]:
    out: List[TACInstruction] = []
    changes: List[OptChange] = []

    for inst in instructions:
        cur = inst.clone()
        before = cur.format()

        if cur.kind == "binop" and cur.op == "*" and cur.arg1 and cur.arg2:
            # Handle x * 2 -> x + x and x * 2^k -> x << k (and commutative)
            var, num_str = (cur.arg1, cur.arg2) if is_int_literal(cur.arg2) else (cur.arg2, cur.arg1)
            if is_int_literal(num_str) and not is_number(var):
                k_val = int(num_str)
                if k_val == 2:
                    cur = TACInstruction("binop", dest=cur.dest, op="+", arg1=var, arg2=var, src_line=cur.src_line)
                    changes.append(OptChange(
                        pass_name="strength_reduction",
                        rule="x * 2 -> x + x",
                        before=before,
                        after=cur.format(),
                        line=cur.src_line,
                        explanation="Replaced multiplication by 2 with a cheaper self-addition.",
                    ))
                else:
                    exp = _is_power_of_two(k_val)
                    if exp is not None:
                        cur = TACInstruction("binop", dest=cur.dest, op="<<", arg1=var, arg2=str(exp), src_line=cur.src_line)
                        changes.append(OptChange(
                            pass_name="strength_reduction",
                            rule=f"x * {k_val} -> x << {exp}",
                            before=before,
                            after=cur.format(),
                            line=cur.src_line,
                            explanation=f"Replaced multiplication by power of two ({k_val} = 2^{exp}) with a left bit-shift.",
                        ))

        elif cur.kind == "binop" and cur.op == "/" and cur.arg1 and cur.arg2:
            if not is_number(cur.arg1) and is_int_literal(cur.arg2):
                k_val = int(cur.arg2)
                exp = _is_power_of_two(k_val)
                if exp is not None:
                    cur = TACInstruction("binop", dest=cur.dest, op=">>", arg1=cur.arg1, arg2=str(exp), src_line=cur.src_line)
                    changes.append(OptChange(
                        pass_name="strength_reduction",
                        rule=f"x / {k_val} -> x >> {exp}",
                        before=before,
                        after=cur.format(),
                        line=cur.src_line,
                        explanation=f"Replaced division by power of two ({k_val} = 2^{exp}) with a right bit-shift (valid for non-negative integers).",
                    ))

        out.append(cur)
    return out, changes


# ---------- Pass 6: Local Common Subexpression Elimination (CSE) ----------

def pass_cse(instructions: List[TACInstruction]) -> Tuple[List[TACInstruction], List[OptChange]]:
    out: List[TACInstruction] = []
    changes: List[OptChange] = []
    # expr_key -> holder variable name
    available: Dict[Tuple[str, ...], str] = {}
    # holder -> expr_key
    var_to_expr: Dict[str, Tuple[str, ...]] = {}

    def make_key(inst: TACInstruction) -> Optional[Tuple[str, ...]]:
        if inst.kind == "binop" and inst.op and inst.arg1 and inst.arg2:
            a1, a2 = inst.arg1, inst.arg2
            if inst.op in COMMUTATIVE_OPS and a1 > a2:
                a1, a2 = a2, a1
            return ("binop", inst.op, a1, a2)
        if inst.kind == "unop" and inst.op and inst.arg1:
            return ("unop", inst.op, inst.arg1)
        return None

    def invalidate_var(var: str) -> None:
        # Remove any expression computed into var
        old_key = var_to_expr.pop(var, None)
        if old_key and available.get(old_key) == var:
            del available[old_key]
        # Remove any expression that depends on var as operand
        to_remove = [k for k in available if var in k[2:]]
        for k in to_remove:
            holder = available.pop(k)
            var_to_expr.pop(holder, None)

    for inst in instructions:
        cur = inst.clone()
        before = cur.format()

        if cur.kind == "label":
            available.clear()
            var_to_expr.clear()
            out.append(cur)
            continue

        key = make_key(cur)
        if key and key in available:
            holder = available[key]
            cur = TACInstruction("assign", dest=cur.dest, arg1=holder, src_line=cur.src_line)
            changes.append(OptChange(
                pass_name="cse",
                rule="Reuse available expression",
                before=before,
                after=cur.format(),
                line=cur.src_line,
                explanation=f"Expression was already computed and is still available in '{holder}' within this basic block.",
            ))
            if cur.dest:
                invalidate_var(cur.dest)
        else:
            if cur.dest:
                invalidate_var(cur.dest)
            if key and cur.dest and cur.dest not in key[2:]:
                available[key] = cur.dest
                var_to_expr[cur.dest] = key

        out.append(cur)
        if cur.kind in ("goto", "if_goto", "if_false_goto", "return"):
            available.clear()
            var_to_expr.clear()

    return out, changes


# ---------- Pass 7: Loop-Invariant Code Motion (LICM) ----------

def pass_licm(instructions: List[TACInstruction]) -> Tuple[List[TACInstruction], List[OptChange]]:
    if not instructions:
        return instructions, []

    cfg = build_cfg(instructions)
    if not cfg.loops:
        return [i.clone() for i in instructions], []

    out = [i.clone() for i in instructions]
    changes: List[OptChange] = []
    # Process loops from inner/earliest header once per pass
    hoisted_indices: Set[int] = set()
    insertions: Dict[int, List[TACInstruction]] = {}

    for loop in cfg.loops:
        header_block = cfg.block_map[loop.header]
        loop_blocks = [cfg.block_map[bid] for bid in loop.blocks]
        # Collect all variables defined anywhere inside the loop
        loop_defs: Set[str] = set()
        for blk in loop_blocks:
            for inst in blk.instructions:
                if inst.dest:
                    loop_defs.add(inst.dest)

        # Find pure definitions inside loop body (skip header itself to avoid hoisting loop condition)
        invariant_vars: Set[str] = set()
        hoist_list: List[TACInstruction] = []

        # Collect candidates strictly inside non-header loop blocks (or header after condition)
        def_counts: Dict[str, int] = {}
        for blk in loop_blocks:
            for inst in blk.instructions:
                if inst.dest:
                    def_counts[inst.dest] = def_counts.get(inst.dest, 0) + 1

        for blk in loop_blocks:
            for offset, inst in enumerate(blk.instructions):
                global_idx = blk.start_idx + offset
                if global_idx in hoisted_indices:
                    continue
                if inst.kind not in ("binop", "unop", "assign"):
                    continue
                if not inst.dest or def_counts.get(inst.dest, 0) != 1:
                    continue
                # Skip unsafe divisions
                if inst.kind == "binop" and inst.op in ("/", "%") and not (is_number(inst.arg2) and float(inst.arg2) != 0):
                    continue
                # Don't hoist assignments to the loop induction/header-tested vars
                operands = _read_vars(inst)
                if all(op not in loop_defs or op in invariant_vars for op in operands):
                    # Ensure we don't hoist the header label itself or branch-only constants defined at end
                    if blk.id == header_block.id and offset == 0:
                        continue
                    hoisted_indices.add(global_idx)
                    invariant_vars.add(inst.dest)
                    hoist_list.append(inst.clone())
                    changes.append(OptChange(
                        pass_name="licm",
                        rule=f"Hoist invariant out of loop {loop.header}",
                        before=inst.format(),
                        after=f"[before {loop.header}] {inst.format()}",
                        line=inst.src_line,
                        explanation=f"Operands of '{inst.format()}' are never modified inside loop {loop.header}, so computing it once before the loop saves repeated work.",
                    ))

        if hoist_list:
            # Insert immediately before header's first instruction (header label)
            insert_pos = header_block.start_idx
            insertions.setdefault(insert_pos, []).extend(hoist_list)

    if not changes:
        return out, []

    rebuilt: List[TACInstruction] = []
    for idx, inst in enumerate(out):
        if idx in insertions:
            rebuilt.extend(insertions[idx])
        if idx not in hoisted_indices:
            rebuilt.append(inst)
    return rebuilt, changes


# ---------- Pass 8: Dead Code Elimination (DCE) ----------

def pass_dead_code_elimination(instructions: List[TACInstruction]) -> Tuple[List[TACInstruction], List[OptChange]]:
    changes: List[OptChange] = []
    work = [i.clone() for i in instructions]

    # Step A: Fold constant branches
    step_a: List[TACInstruction] = []
    for inst in work:
        if inst.kind in ("if_goto", "if_false_goto") and inst.op is None and is_number(inst.arg1):
            val = float(inst.arg1)  # type: ignore[arg-type]
            taken = (val != 0) if inst.kind == "if_goto" else (val == 0)
            if taken:
                new_inst = TACInstruction("goto", label=inst.label, src_line=inst.src_line)
                changes.append(OptChange(
                    pass_name="dead_code_elimination",
                    rule="Always-taken branch -> goto",
                    before=inst.format(),
                    after=new_inst.format(),
                    line=inst.src_line,
                    explanation="Condition is always true at compile time; converted conditional jump to unconditional goto.",
                ))
                step_a.append(new_inst)
            else:
                changes.append(OptChange(
                    pass_name="dead_code_elimination",
                    rule="Remove never-taken branch",
                    before=inst.format(),
                    after="(removed)",
                    line=inst.src_line,
                    explanation="Condition is always false at compile time; removed dead conditional branch.",
                ))
        else:
            step_a.append(inst)
    work = step_a

    if not work:
        return work, changes

    # Step B: Remove unreachable basic blocks using CFG
    cfg = build_cfg(work)
    reachable_indices: Set[int] = set()
    for blk in cfg.blocks:
        if blk.reachable:
            reachable_indices.update(range(blk.start_idx, blk.end_idx))
        else:
            for inst in blk.instructions:
                changes.append(OptChange(
                    pass_name="dead_code_elimination",
                    rule=f"Remove unreachable block {blk.id}",
                    before=inst.format(),
                    after="(removed)",
                    line=inst.src_line,
                    explanation=f"Basic block {blk.id} has no control-flow path from the entry block.",
                ))
    work = [inst for idx, inst in enumerate(work) if idx in reachable_indices]
    if not work:
        return work, changes

    # Step C: Backward liveness analysis to remove dead stores
    cfg = build_cfg(work)
    live_in: Dict[str, Set[str]] = {b.id: set() for b in cfg.blocks}
    live_out: Dict[str, Set[str]] = {b.id: set() for b in cfg.blocks}

    use_map: Dict[str, Set[str]] = {}
    def_map: Dict[str, Set[str]] = {}
    for blk in cfg.blocks:
        u: Set[str] = set()
        d: Set[str] = set()
        for inst in blk.instructions:
            for v in _read_vars(inst):
                if v not in d:
                    u.add(v)
            if inst.dest:
                d.add(inst.dest)
        use_map[blk.id] = u
        def_map[blk.id] = d

    # Determine exit blocks (no outgoing edges) — assume non-temp user vars at program end may be observable
    exit_blocks = {b.id for b in cfg.blocks if not b.succs}
    all_user_vars = {
        v for inst in work
        for v in ([inst.dest] if inst.dest and not is_temp_var(inst.dest) else [])
    }
    has_explicit_output = any(inst.kind in ("print", "return") for inst in work)

    changed = True
    while changed:
        changed = False
        for blk in reversed(cfg.blocks):
            new_out: Set[str] = set()
            for succ in blk.succs:
                new_out |= live_in[succ]
            if blk.id in exit_blocks and not has_explicit_output:
                # If no print/return exists, keep final non-temp user vars observable
                new_out |= all_user_vars
            new_in = use_map[blk.id] | (new_out - def_map[blk.id])
            if new_out != live_out[blk.id] or new_in != live_in[blk.id]:
                live_out[blk.id] = new_out
                live_in[blk.id] = new_in
                changed = True

    keep_mask = [True] * len(work)
    for blk in cfg.blocks:
        live = set(live_out[blk.id])
        for offset in range(len(blk.instructions) - 1, -1, -1):
            inst = blk.instructions[offset]
            g_idx = blk.start_idx + offset
            if inst.kind in ("assign", "binop", "unop") and inst.dest and inst.dest not in live:
                # Skip division/modulo by zero (preserve error semantics)
                if inst.kind == "binop" and inst.op in ("/", "%") and is_number(inst.arg2) and float(inst.arg2) == 0:
                    continue
                keep_mask[g_idx] = False
                changes.append(OptChange(
                    pass_name="dead_code_elimination",
                    rule=f"Remove dead assignment to '{inst.dest}'",
                    before=inst.format(),
                    after="(removed)",
                    line=inst.src_line,
                    explanation=f"Value assigned to '{inst.dest}' is never read before being overwritten or exiting.",
                ))
                continue
            if inst.dest:
                live.discard(inst.dest)
            for v in _read_vars(inst):
                live.add(v)

    work = [inst for idx, inst in enumerate(work) if keep_mask[idx]]
    return work, changes


# ---------- Pass 9: Peephole Optimization ----------

def pass_peephole(instructions: List[TACInstruction]) -> Tuple[List[TACInstruction], List[OptChange]]:
    work = [i.clone() for i in instructions]
    changes: List[OptChange] = []

    # 1. Remove self-assignments: x = x
    step1: List[TACInstruction] = []
    for inst in work:
        if inst.kind == "assign" and inst.dest == inst.arg1:
            changes.append(OptChange(
                pass_name="peephole",
                rule="Remove self-assignment",
                before=inst.format(),
                after="(removed)",
                line=inst.src_line,
                explanation=f"Assigning '{inst.dest}' to itself is a no-op.",
            ))
        else:
            step1.append(inst)
    work = step1

    # 2. Jump-to-jump threading: if label L1 immediately precedes `goto L2`, redirect jumps targeting L1 -> L2
    label_redirects: Dict[str, str] = {}
    for i in range(len(work) - 1):
        if work[i].kind == "label" and work[i].label:
            j = i + 1
            while j < len(work) and work[j].kind == "label":
                j += 1
            if j < len(work) and work[j].kind == "goto" and work[j].label and work[j].label != work[i].label:
                label_redirects[work[i].label] = work[j].label  # type: ignore[assignment]

    def resolve_lbl(lbl: str) -> str:
        seen: Set[str] = set()
        cur = lbl
        while cur in label_redirects and cur not in seen:
            seen.add(cur)
            cur = label_redirects[cur]
        return cur

    for inst in work:
        if inst.kind in ("goto", "if_goto", "if_false_goto") and inst.label:
            new_lbl = resolve_lbl(inst.label)
            if new_lbl != inst.label:
                before = inst.format()
                inst.label = new_lbl
                changes.append(OptChange(
                    pass_name="peephole",
                    rule="Thread jump-to-jump",
                    before=before,
                    after=inst.format(),
                    line=inst.src_line,
                    explanation=f"Redirected jump straight to '{new_lbl}' to skip an intermediate unconditional jump.",
                ))

    # 3. Collapse inverted branch + goto over fallthrough label:
    #    ifFalse c goto L1; goto L2; L1:  ==>  if c goto L2; L1:
    step3: List[TACInstruction] = []
    i = 0
    while i < len(work):
        if (
            i + 2 < len(work)
            and work[i].kind in ("if_false_goto", "if_goto")
            and work[i + 1].kind == "goto"
            and work[i + 2].kind == "label"
            and work[i].label == work[i + 2].label
        ):
            br = work[i]
            gt = work[i + 1]
            flipped_kind = "if_goto" if br.kind == "if_false_goto" else "if_false_goto"
            new_br = TACInstruction(
                flipped_kind,
                arg1=br.arg1,
                op=br.op,
                arg2=br.arg2,
                label=gt.label,
                src_line=br.src_line,
            )
            changes.append(OptChange(
                pass_name="peephole",
                rule="Invert branch to eliminate goto",
                before=f"{br.format()}; {gt.format()}",
                after=new_br.format(),
                line=br.src_line,
                explanation="Flipped the conditional branch to jump directly to the else/exit target and drop the extra goto.",
            ))
            step3.append(new_br)
            i += 2
            continue
        step3.append(work[i])
        i += 1
    work = step3

    # 4. Remove redundant goto to immediately following label
    step4: List[TACInstruction] = []
    for idx, inst in enumerate(work):
        if inst.kind == "goto" and inst.label:
            # Look ahead past any contiguous labels to see if target matches
            j = idx + 1
            matched = False
            while j < len(work) and work[j].kind == "label":
                if work[j].label == inst.label:
                    matched = True
                    break
                j += 1
            if matched:
                changes.append(OptChange(
                    pass_name="peephole",
                    rule="Remove redundant jump",
                    before=inst.format(),
                    after="(removed)",
                    line=inst.src_line,
                    explanation=f"Control naturally falls through to '{inst.label}' on the very next instruction.",
                ))
                continue
        step4.append(inst)
    work = step4

    # 5. Remove unused labels
    used_labels: Set[str] = {
        inst.label for inst in work
        if inst.kind in ("goto", "if_goto", "if_false_goto") and inst.label
    }
    step5: List[TACInstruction] = []
    for inst in work:
        if inst.kind == "label" and inst.label and inst.label not in used_labels:
            changes.append(OptChange(
                pass_name="peephole",
                rule=f"Remove unused label '{inst.label}'",
                before=inst.format(),
                after="(removed)",
                line=inst.src_line,
                explanation=f"No jump instruction references label '{inst.label}'.",
            ))
            continue
        step5.append(inst)
    work = step5

    return work, changes


PASS_REGISTRY: Dict[str, Callable[[List[TACInstruction]], Tuple[List[TACInstruction], List[OptChange]]]] = {
    "constant_folding": pass_constant_folding,
    "constant_propagation": pass_constant_propagation,
    "copy_propagation": pass_copy_propagation,
    "algebraic_simplification": pass_algebraic_simplification,
    "strength_reduction": pass_strength_reduction,
    "cse": pass_cse,
    "licm": pass_licm,
    "dead_code_elimination": pass_dead_code_elimination,
    "peephole": pass_peephole,
}


def compute_diff(before_lines: List[str], after_lines: List[str]) -> List[dict[str, Any]]:
    matcher = difflib.SequenceMatcher(a=before_lines, b=after_lines)
    diff: List[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                diff.append({
                    "type": "equal",
                    "old_line": i1 + offset + 1,
                    "new_line": j1 + offset + 1,
                    "old_text": before_lines[i1 + offset],
                    "new_text": after_lines[j1 + offset],
                })
        elif tag == "delete":
            for offset in range(i2 - i1):
                diff.append({
                    "type": "delete",
                    "old_line": i1 + offset + 1,
                    "new_line": None,
                    "old_text": before_lines[i1 + offset],
                    "new_text": None,
                })
        elif tag == "insert":
            for offset in range(j2 - j1):
                diff.append({
                    "type": "insert",
                    "old_line": None,
                    "new_line": j1 + offset + 1,
                    "old_text": None,
                    "new_text": after_lines[j1 + offset],
                })
        elif tag == "replace":
            max_len = max(i2 - i1, j2 - j1)
            for offset in range(max_len):
                old_txt = before_lines[i1 + offset] if i1 + offset < i2 else None
                new_txt = after_lines[j1 + offset] if j1 + offset < j2 else None
                old_ln = (i1 + offset + 1) if old_txt is not None else None
                new_ln = (j1 + offset + 1) if new_txt is not None else None
                dtype = "replace" if (old_txt is not None and new_txt is not None) else ("delete" if new_txt is None else "insert")
                diff.append({
                    "type": dtype,
                    "old_line": old_ln,
                    "new_line": new_ln,
                    "old_text": old_txt,
                    "new_text": new_txt,
                })
    return diff


def optimize(
    instructions: List[TACInstruction],
    enabled_passes: Optional[List[str]] = None,
    opt_level: str = "O3",
    max_iterations: int = 8,
) -> dict[str, Any]:
    if enabled_passes is None:
        selected = list(OPT_LEVEL_PRESETS.get(opt_level, OPT_LEVEL_PRESETS["O3"]))
    else:
        selected = [p for p in enabled_passes if p in PASS_REGISTRY]

    original = [i.clone() for i in instructions]
    cfg_before = build_cfg(original)
    current = [i.clone() for i in original]

    pass_history: List[dict[str, Any]] = []
    all_changes: List[dict[str, Any]] = []

    iterations_run = 0
    converged = True

    if selected:
        converged = False
        for iteration in range(1, max(1, min(max_iterations, 20)) + 1):
            iterations_run = iteration
            iter_changed = False
            for pass_id in selected:
                before_text = [i.format() for i in current]
                next_insts, changes = PASS_REGISTRY[pass_id](current)
                after_text = [i.format() for i in next_insts]
                if changes or before_text != after_text:
                    iter_changed = True
                    meta = next((p for p in PASS_CATALOG if p["id"] == pass_id), {"name": pass_id, "short": pass_id})
                    pass_history.append({
                        "iteration": iteration,
                        "pass_id": pass_id,
                        "pass_name": meta["name"],
                        "pass_short": meta["short"],
                        "changes_count": len(changes),
                        "changes": [c.to_dict() for c in changes],
                        "before": before_text,
                        "after": after_text,
                    })
                    all_changes.extend(c.to_dict() for c in changes)
                    current = next_insts
            if not iter_changed:
                converged = True
                break

    cfg_after = build_cfg(current)

    orig_lines = [i.format() for i in original]
    opt_lines = [i.format() for i in current]

    # Metrics exclude pure labels from instruction count for accuracy
    orig_exec = [i for i in original if i.kind != "label"]
    opt_exec = [i for i in current if i.kind != "label"]
    orig_count = len(orig_exec)
    opt_count = len(opt_exec)
    removed = orig_count - opt_count
    reduction_pct = round((removed / orig_count) * 100.0, 1) if orig_count > 0 else 0.0

    cyc_before = estimate_cycles(original)
    cyc_after = estimate_cycles(current)
    cyc_red_pct = round(((cyc_before - cyc_after) / cyc_before) * 100.0, 1) if cyc_before > 0 else 0.0

    return {
        "original_tac": orig_lines,
        "optimized_tac": opt_lines,
        "original_instructions": [i.to_dict() for i in original],
        "optimized_instructions": [i.to_dict() for i in current],
        "diff": compute_diff(orig_lines, opt_lines),
        "pass_history": pass_history,
        "changes": all_changes,
        "cfg_before": cfg_before.to_dict(),
        "cfg_after": cfg_after.to_dict(),
        "metrics": {
            "original_instructions": orig_count,
            "optimized_instructions": opt_count,
            "instructions_removed": removed,
            "reduction_percent": reduction_pct,
            "original_lines": len(orig_lines),
            "optimized_lines": len(opt_lines),
            "original_temps": count_temps(original),
            "optimized_temps": count_temps(current),
            "original_blocks": len(cfg_before.blocks),
            "optimized_blocks": len(cfg_after.blocks),
            "unreachable_blocks_removed": sum(1 for b in cfg_before.blocks if not b.reachable),
            "loops_detected": len(cfg_before.loops),
            "estimated_cycles_before": cyc_before,
            "estimated_cycles_after": cyc_after,
            "cycle_reduction_percent": cyc_red_pct,
            "total_transformations": len(all_changes),
            "iterations_run": iterations_run,
            "converged": converged,
        },
        "enabled_passes": selected,
    }
