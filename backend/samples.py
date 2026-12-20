"""Curated sample programs for C-like source and Three-Address Code (TAC)."""

from __future__ import annotations

SAMPLES = [
    {
        "id": "c_full_opt",
        "title": "Full Optimization Showcase",
        "language": "c_like",
        "category": "Optimization",
        "description": "Triggers constant folding, propagation, algebraic simplification, strength reduction, CSE, and dead branch elimination.",
        "code": """int main() {
    int a = 4;
    int b = 6;
    int c = a + b;
    int x = c * 1 + 0;
    int y = (a + b) * 8;
    int z = (a + b) * 8;
    int dead = 999;

    if (10 > 20) {
        y = y + 100;
    } else {
        y = y / 4;
    }

    int result = x + y + z;
    print(result);
    return result;
}
""",
    },
    {
        "id": "c_licm_loop",
        "title": "Loop Optimization & LICM",
        "language": "c_like",
        "category": "Loops",
        "description": "Demonstrates loop-invariant code motion, strength reduction, and CFG natural loop detection.",
        "code": """int main() {
    int n = 10;
    int scale = 4;
    int offset = 3;
    int sum = 0;
    int i = 0;

    while (i < n) {
        int factor = scale * 2 + offset;
        int term = i * 8;
        sum = sum + term + factor;
        i++;
    }

    print(sum);
    return sum;
}
""",
    },
    {
        "id": "c_functions_exec",
        "title": "Functions, Recursion & Output",
        "language": "c_like",
        "category": "Execution",
        "description": "Multi-function C-like program with recursion, strings, compound assignment, and live stdout comparison.",
        "code": """int factorial(int n) {
    if (n <= 1) {
        return 1;
    }
    return n * factorial(n - 1);
}

int main() {
    int num = 5;
    int fact = factorial(num);
    int bonus = (2 + 3) * 4;
    int total = fact + bonus;
    print("Factorial =", fact);
    print("Total =", total);
    return total;
}
""",
    },
    {
        "id": "c_error_demo",
        "title": "Error & Warning Detection",
        "language": "c_like",
        "category": "Diagnostics",
        "description": "Contains intentional lexical/semantic bugs: typo suggestion, division by zero, uninitialized read, unused variable, and unreachable code.",
        "code": """int main() {
    int count = 10;
    int uninit;
    int unused = 42;
    int bad = count / 0;
    int total = coutn + uninit;
    int flag = 5;

    if (1) {
        return total;
        int unreachable = 7;
    }
    return bad;
}
""",
    },
    {
        "id": "tac_multi_pass",
        "title": "TAC Multi-Pass Pipeline",
        "language": "tac",
        "category": "Optimization",
        "description": "Exercises folding, copy propagation, algebraic rules, strength reduction, CSE, dead store removal, and peephole jumps.",
        "code": """# Multi-pass TAC optimization example
a = 3 + 5
b = a
t1 = b * 1
t2 = t1 + 0
t3 = x * 8
t4 = x * 8
t5 = t3 + t4
unused_tmp = 123 + 456
t6 = t5 - 0
t7 = t6 / 2
if 1 goto L_keep
t8 = 999
goto L_exit
L_keep:
t9 = t7
goto L_mid
L_mid:
goto L_exit
L_exit:
t9 = t9
print t9
return t9
""",
    },
    {
        "id": "tac_licm_loop",
        "title": "TAC Loop & Back-Edge CFG",
        "language": "tac",
        "category": "Loops",
        "description": "Shows natural loop detection and hoisting a loop-invariant calculation outside the loop.",
        "code": """# Loop with invariant expression inside body
i = 0
n = 10
base = 6
step = 4
acc = 0
L_loop:
if i >= n goto L_done
inv = base * step
t1 = i * 2
t2 = t1 + inv
acc = acc + t2
i = i + 1
goto L_loop
L_done:
print acc
return acc
""",
    },
    {
        "id": "tac_error_demo",
        "title": "TAC Error & Anomaly Audit",
        "language": "tac",
        "category": "Diagnostics",
        "description": "Triggers duplicate label, undefined jump target, division by zero, unreachable code, self-assignment, and redundant goto.",
        "code": """# TAC diagnostics showcase
x = 10
y = x / 0
x = x
goto L_next
L_next:
goto L_missing
dead_after = 42
L_dup:
z = unknown_var + 1
L_dup:
print z
return z
""",
    },
]
