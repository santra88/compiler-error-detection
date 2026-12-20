"""Comprehensive unit and HTTP API tests for OptiCore."""

from __future__ import annotations

import json
import os
import threading
import unittest
from urllib.request import Request, urlopen

from backend.c_like_frontend import compile_c_like
from backend.cfg import build_cfg
from backend.optimizer import (
    optimize,
    pass_algebraic_simplification,
    pass_constant_folding,
    pass_cse,
    pass_dead_code_elimination,
    pass_licm,
    pass_peephole,
    pass_strength_reduction,
)
from backend.samples import SAMPLES
from backend.server import analyze_source, compare_opt_levels, create_server, execute_source, format_source
from backend.tac_parser import parse_tac


class TestTACParserAndDiagnostics(unittest.TestCase):
    def test_valid_tac_parsing(self) -> None:
        code = "a = 3 + 4\nb = a\nif b > 5 goto L1\nL1:\nreturn b"
        insts, diags, tokens = parse_tac(code)
        self.assertEqual(len(insts), 5)
        self.assertTrue(len(tokens) > 5)
        errors = [d for d in diags if d.severity == "error"]
        self.assertEqual(errors, [])

    def test_tac_error_detection(self) -> None:
        code = """
        x = 10
        y = x / 0
        goto L_missing
        dead = 1
        L_dup:
        L_dup:
        """
        _, diags, _ = parse_tac(code)
        codes = {d.code for d in diags}
        self.assertIn("TAC203", codes)  # div by zero
        self.assertIn("TAC202", codes)  # undefined label
        self.assertIn("TAC101", codes)  # duplicate label
        self.assertIn("TAC201", codes)  # unreachable code


class TestCLikeFrontend(unittest.TestCase):
    def test_compile_c_like_valid(self) -> None:
        code = """
        int main() {
            int a = 5;
            int b = a + 3;
            print(b);
            return b;
        }
        """
        tac, diags, tokens, ast = compile_c_like(code)
        self.assertTrue(len(tac) >= 4)
        self.assertTrue(len(tokens) >= 10)
        self.assertEqual(ast["kind"], "Program")
        errors = [d for d in diags if d.severity == "error"]
        self.assertEqual(errors, [])

    def test_semantic_errors_and_suggestions(self) -> None:
        code = """
        int main() {
            int count = 10;
            int uninit;
            int bad = count / 0;
            int tot = coutn + uninit;
            return tot;
            int after = 1;
        }
        """
        _, diags, _, _ = compile_c_like(code)
        codes = {d.code for d in diags}
        self.assertIn("SEM104", codes)  # div by zero
        self.assertIn("SEM103", codes)  # undeclared var
        self.assertIn("SEM205", codes)  # uninitialized var
        self.assertIn("SEM202", codes)  # unreachable after return

        typo_diag = next(d for d in diags if d.code == "SEM103")
        self.assertIn("count", typo_diag.suggestion or "")

    def test_syntax_error_missing_semicolon(self) -> None:
        code = "int x = 5\nint y = 6;"
        _, diags, _, _ = compile_c_like(code)
        self.assertTrue(any(d.phase == "syntax" and d.severity == "error" for d in diags))


class TestOptimizerPasses(unittest.TestCase):
    def test_constant_folding(self) -> None:
        insts, _, _ = parse_tac("t1 = 3 + 7\nt2 = 10 > 2\nreturn t2")
        out, changes = pass_constant_folding(insts)
        self.assertEqual(out[0].format(), "t1 = 10")
        self.assertEqual(out[1].format(), "t2 = 1")
        self.assertEqual(len(changes), 2)

    def test_algebraic_simplification(self) -> None:
        insts, _, _ = parse_tac("t1 = x + 0\nt2 = x * 1\nt3 = x * 0\nt4 = x - x\nreturn t4")
        out, changes = pass_algebraic_simplification(insts)
        self.assertEqual(out[0].format(), "t1 = x")
        self.assertEqual(out[1].format(), "t2 = x")
        self.assertEqual(out[2].format(), "t3 = 0")
        self.assertEqual(out[3].format(), "t4 = 0")
        self.assertEqual(len(changes), 4)

    def test_strength_reduction(self) -> None:
        insts, _, _ = parse_tac("t1 = x * 2\nt2 = x * 8\nt3 = y / 4\nreturn t3")
        out, changes = pass_strength_reduction(insts)
        self.assertEqual(out[0].format(), "t1 = x + x")
        self.assertEqual(out[1].format(), "t2 = x << 3")
        self.assertEqual(out[2].format(), "t3 = y >> 2")
        self.assertEqual(len(changes), 3)

    def test_cse(self) -> None:
        insts, _, _ = parse_tac("t1 = a + b\nt2 = b + a\nt3 = t1 + t2\nreturn t3")
        out, changes = pass_cse(insts)
        self.assertEqual(out[1].format(), "t2 = t1")
        self.assertEqual(len(changes), 1)

    def test_licm_hoists_invariant(self) -> None:
        code = """
        i = 0
        n = 5
        a = 3
        b = 4
        sum = 0
        L1:
        if i >= n goto L2
        inv = a * b
        sum = sum + inv
        i = i + 1
        goto L1
        L2:
        return sum
        """
        insts, _, _ = parse_tac(code)
        out, changes = pass_licm(insts)
        self.assertTrue(any("inv = a * b" in c.before for c in changes))
        texts = [i.format() for i in out]
        self.assertLess(texts.index("inv = a * b"), texts.index("L1:"))

    def test_dead_code_elimination(self) -> None:
        code = """
        dead = 100
        a = 5
        if 1 goto L_yes
        b = 999
        L_yes:
        return a
        """
        insts, _, _ = parse_tac(code)
        out, _ = pass_dead_code_elimination(insts)
        texts = [i.format() for i in out]
        self.assertNotIn("dead = 100", texts)
        self.assertNotIn("b = 999", texts)
        self.assertIn("return a", texts)

    def test_peephole_jump_threading_and_unused_label(self) -> None:
        code = """
        x = 1
        x = x
        goto L1
        L1:
        goto L2
        L2:
        return x
        """
        insts, _, _ = parse_tac(code)
        out, _ = pass_peephole(insts)
        texts = [i.format() for i in out]
        self.assertNotIn("x = x", texts)
        self.assertNotIn("L1:", texts)
        self.assertIn("return x", texts)

    def test_full_pipeline_reduces_all_opt_samples(self) -> None:
        for sample in SAMPLES:
            if sample["category"] == "Optimization":
                res = analyze_source({
                    "code": sample["code"],
                    "language": sample["language"],
                    "opt_level": "O3",
                })
                self.assertGreater(
                    res["metrics"]["reduction_percent"],
                    0,
                    msg=f"Expected reduction on sample {sample['id']}",
                )
                self.assertTrue(res["metrics"]["converged"])

    def test_cfg_detects_loop(self) -> None:
        code = "i = 0\nL1:\nif i >= 10 goto L2\ni = i + 1\ngoto L1\nL2:\nreturn i"
        insts, _, _ = parse_tac(code)
        cfg = build_cfg(insts)
        self.assertEqual(len(cfg.loops), 1)
        self.assertTrue(any(e.is_back_edge for e in cfg.edges))


class TestExecutionAndCompilerExtensions(unittest.TestCase):
    def test_recursion_and_stdout(self) -> None:
        code = """
        int factorial(int n) {
            if (n <= 1) { return 1; }
            return n * factorial(n - 1);
        }
        int main() {
            int res = factorial(5);
            print("fact =", res);
            return res;
        }
        """
        res = execute_source({"language": "c_like", "opt_level": "O3", "code": code})
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["return_value"], "120")
        self.assertEqual(res["output"], ["fact =", "120"])
        self.assertTrue(res["outputs_match"])

    def test_compound_assign_break_continue(self) -> None:
        code = """
        int main() {
            int sum = 0;
            for (int i = 0; i < 10; i++) {
                if (i == 2) { continue; }
                if (i == 6) { break; }
                sum += i;
            }
            print(sum);
            return sum;
        }
        """
        res = execute_source({"language": "c_like", "opt_level": "O2", "code": code})
        self.assertEqual(res["status"], "ok")
        # 0 + 1 + 3 + 4 + 5 = 13
        self.assertEqual(res["return_value"], "13")
        self.assertEqual(res["output"], ["13"])
        self.assertTrue(res["outputs_match"])

    def test_infinite_loop_guard(self) -> None:
        code = "L1:\ngoto L1"
        res = execute_source({"language": "tac", "opt_level": "O0", "code": code, "max_steps": 50})
        self.assertEqual(res["status"], "runtime_error")
        self.assertIn("50 steps", res["error"] or "")

    def test_tac_string_print_no_uninit_warning(self) -> None:
        insts, diags, _ = parse_tac('print "hello world"\nreturn 0')
        self.assertEqual(len(insts), 2)
        self.assertFalse(any(d.code == "TAC205" for d in diags))

    def test_break_outside_loop_and_arity_error(self) -> None:
        code = """
        int add(int a, int b) { return a + b; }
        int main() {
            int x = add(1);
            break;
            return x;
        }
        """
        _, diags, _, _ = compile_c_like(code)
        codes = {d.code for d in diags}
        self.assertIn("SEM106", codes)
        self.assertIn("SEM105", codes)

    def test_compare_and_format(self) -> None:
        code = "int main(){\nint a=3+4;\nint b=a*8;\nreturn b;\n}"
        cmp_res = compare_opt_levels({"language": "c_like", "code": code})
        self.assertEqual([x["level"] for x in cmp_res["levels"]], ["O0", "O1", "O2", "O3"])
        self.assertGreaterEqual(cmp_res["levels"][3]["reduction_percent"], 0)
        fmt = format_source(code, "c_like")
        self.assertIn("    int a=3+4;", fmt["formatted"])


class TestHTTPServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ["OPTICORE_QUIET"] = "1"
        cls.server = create_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def test_health_and_samples(self) -> None:
        with urlopen(f"{self.base}/api/health") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["status"], "ok")
            self.assertEqual(len(data["passes"]), 9)

        with urlopen(f"{self.base}/api/samples") as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertGreaterEqual(len(data["samples"]), 6)

    def test_static_frontend_served(self) -> None:
        with urlopen(f"{self.base}/") as resp:
            self.assertEqual(resp.status, 200)
            body = resp.read().decode("utf-8")
            self.assertIn("OptiCore", body)

    def test_analyze_endpoint(self) -> None:
        payload = json.dumps({
            "language": "c_like",
            "opt_level": "O3",
            "code": "int main() { int a = 2 + 3; int b = a * 8; print(b); return b; }",
        }).encode("utf-8")
        req = Request(
            f"{self.base}/api/analyze",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIn("optimized_tac", data)
            self.assertIn("cfg_after", data)
            self.assertIn("execution", data)
            self.assertEqual(data["execution"]["output"], ["40"])
            self.assertTrue(data["execution"]["outputs_match"])
            self.assertGreater(data["metrics"]["total_transformations"], 0)

    def test_execute_compare_format_and_history_crud(self) -> None:
        # /api/execute
        exec_req = Request(
            f"{self.base}/api/execute",
            data=json.dumps({
                "language": "tac",
                "opt_level": "O3",
                "code": "a = 4 + 6\nprint a\nreturn a",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(exec_req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["return_value"], "10")
            self.assertEqual(data["output"], ["10"])

        # /api/compare
        cmp_req = Request(
            f"{self.base}/api/compare",
            data=json.dumps({
                "language": "c_like",
                "code": "int main() { int x = 2 + 3; return x * 4; }",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(cmp_req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(len(data["levels"]), 4)

        # /api/format
        fmt_req = Request(
            f"{self.base}/api/format",
            data=json.dumps({
                "language": "tac",
                "code": "L1: x = 1\ngoto L1",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(fmt_req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            self.assertIn("L1:\n    x = 1", data["formatted"])

        # /api/history CRUD (create -> patch rename -> get -> delete)
        create_req = Request(
            f"{self.base}/api/history",
            data=json.dumps({
                "title": "Test Snap",
                "language": "tac",
                "opt_level": "O3",
                "code": "return 1",
                "metrics": {"reduction_percent": 10},
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(create_req) as resp:
            self.assertEqual(resp.status, 201)
            snap_id = json.loads(resp.read().decode("utf-8"))["entry"]["id"]

        patch_req = Request(
            f"{self.base}/api/history/{snap_id}",
            data=json.dumps({"title": "Renamed Snap"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urlopen(patch_req) as resp:
            self.assertEqual(resp.status, 200)
            entry = json.loads(resp.read().decode("utf-8"))["entry"]
            self.assertEqual(entry["title"], "Renamed Snap")

        with urlopen(f"{self.base}/api/history/{snap_id}") as resp:
            self.assertEqual(resp.status, 200)

        del_req = Request(f"{self.base}/api/history/{snap_id}", method="DELETE")
        with urlopen(del_req) as resp:
            self.assertEqual(resp.status, 200)


if __name__ == "__main__":
    unittest.main()
