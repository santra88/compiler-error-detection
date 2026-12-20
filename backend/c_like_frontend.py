"""C-like language lexer, recursive-descent parser, semantic analyzer, and TAC generator."""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple

from .models import Diagnostic, TACInstruction, Token, format_number, is_number

KEYWORDS = {
    "int", "float", "double", "bool", "string", "void",
    "if", "else", "while", "for", "break", "continue",
    "return", "print",
    "true", "false",
}

TYPE_KEYWORDS = {"int", "float", "double", "bool", "string"}


# ---------- Lexer ----------

def tokenize_c_like(source: str) -> Tuple[List[Token], List[Diagnostic]]:
    tokens: List[Token] = []
    diagnostics: List[Diagnostic] = []
    i = 0
    n = len(source)
    line = 1
    col = 1

    def advance(count: int = 1) -> str:
        nonlocal i, line, col
        chunk = source[i:i + count]
        for ch in chunk:
            if ch == "\n":
                line += 1
                col = 1
            else:
                col += 1
        i += count
        return chunk

    while i < n:
        ch = source[i]

        if ch in " \t\r\n":
            advance(1)
            continue

        # Line comment //
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            while i < n and source[i] != "\n":
                advance(1)
            continue

        # Block comment /* ... */
        if ch == "/" and i + 1 < n and source[i + 1] == "*":
            start_line, start_col = line, col
            advance(2)
            closed = False
            while i < n:
                if source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    advance(2)
                    closed = True
                    break
                advance(1)
            if not closed:
                diagnostics.append(Diagnostic(
                    severity="error",
                    phase="lexical",
                    code="LEX001",
                    message="Unterminated block comment '/*'.",
                    line=start_line,
                    column=start_col,
                    suggestion="Add a closing '*/' for the block comment.",
                ))
            continue

        # Numbers
        if ch.isdigit():
            start_line, start_col = line, col
            num = ""
            has_dot = False
            malformed = False
            while i < n and (source[i].isdigit() or source[i] == "."):
                if source[i] == ".":
                    if has_dot:
                        malformed = True
                    has_dot = True
                num += advance(1)
            if i < n and (source[i].isalpha() or source[i] == "_"):
                while i < n and (source[i].isalnum() or source[i] == "_"):
                    num += advance(1)
                diagnostics.append(Diagnostic(
                    severity="error",
                    phase="lexical",
                    code="LEX002",
                    message=f"Invalid numeric literal or identifier '{num}'.",
                    line=start_line,
                    column=start_col,
                    suggestion="Identifiers cannot start with a digit.",
                ))
                continue
            if malformed or num.endswith("."):
                diagnostics.append(Diagnostic(
                    severity="error",
                    phase="lexical",
                    code="LEX003",
                    message=f"Malformed floating-point literal '{num}'.",
                    line=start_line,
                    column=start_col,
                    suggestion="Use at most one decimal point followed by digits (e.g. '3.14').",
                ))
                continue
            tokens.append(Token("FLOAT" if has_dot else "INT", num, start_line, start_col))
            continue

        # Identifiers / Keywords
        if ch.isalpha() or ch == "_":
            start_line, start_col = line, col
            ident = ""
            while i < n and (source[i].isalnum() or source[i] == "_"):
                ident += advance(1)
            kind = "KEYWORD" if ident in KEYWORDS else "IDENT"
            tokens.append(Token(kind, ident, start_line, start_col))
            continue

        # String literal "..."
        if ch == '"':
            start_line, start_col = line, col
            advance(1)
            chars: List[str] = ['"']
            closed = False
            while i < n:
                c = source[i]
                if c == "\\" and i + 1 < n:
                    chars.append(advance(1))
                    chars.append(advance(1))
                    continue
                if c == "\n":
                    break
                if c == '"':
                    chars.append(advance(1))
                    closed = True
                    break
                chars.append(advance(1))
            if not closed:
                diagnostics.append(Diagnostic(
                    severity="error",
                    phase="lexical",
                    code="LEX005",
                    message="Unterminated string literal.",
                    line=start_line,
                    column=start_col,
                    suggestion='Add a closing double quote \'"\' on the same line.',
                ))
            else:
                tokens.append(Token("STRING", "".join(chars), start_line, start_col))
            continue

        # Two-character operators
        two = source[i:i + 2]
        if two in ("==", "!=", "<=", ">=", "&&", "||", "++", "--", "<<", ">>", "+=", "-=", "*=", "/=", "%="):
            tokens.append(Token("OP", two, line, col))
            advance(2)
            continue

        # Single-character operators
        if ch in "+-*/%<>=!&|^~":
            tokens.append(Token("OP", ch, line, col))
            advance(1)
            continue

        # Punctuation
        if ch in "(){};,":
            tokens.append(Token("PUNCT", ch, line, col))
            advance(1)
            continue

        diagnostics.append(Diagnostic(
            severity="error",
            phase="lexical",
            code="LEX004",
            message=f"Unexpected character '{ch}'.",
            line=line,
            column=col,
            suggestion="Remove this invalid character or check for smart quotes / stray symbols.",
        ))
        advance(1)

    return tokens, diagnostics


# ---------- AST Nodes ----------

@dataclass
class ASTNode:
    kind: str
    line: int
    column: int
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        def convert(v: Any) -> Any:
            if isinstance(v, ASTNode):
                return v.to_dict()
            if isinstance(v, list):
                return [convert(x) for x in v]
            return v
        out: dict[str, Any] = {"kind": self.kind, "line": self.line}
        for k, v in self.data.items():
            out[k] = convert(v)
        return out


# ---------- Parser ----------

class _Parser:
    def __init__(self, tokens: List[Token], diagnostics: List[Diagnostic]):
        self.tokens = tokens
        self.diagnostics = diagnostics
        self.pos = 0

    def peek(self, offset: int = 0) -> Optional[Token]:
        idx = self.pos + offset
        if 0 <= idx < len(self.tokens):
            return self.tokens[idx]
        return None

    def advance(self) -> Optional[Token]:
        tok = self.peek()
        if tok is not None:
            self.pos += 1
        return tok

    def match_val(self, *values: str) -> Optional[Token]:
        tok = self.peek()
        if tok and tok.value in values:
            self.pos += 1
            return tok
        return None

    def expect_val(self, value: str, message: Optional[str] = None, suggestion: Optional[str] = None) -> Optional[Token]:
        tok = self.peek()
        if tok and tok.value == value:
            self.pos += 1
            return tok
        err_line = tok.line if tok else (self.tokens[-1].line if self.tokens else 1)
        err_col = tok.column if tok else (self.tokens[-1].column + 1 if self.tokens else 1)
        found = f"'{tok.value}'" if tok else "end of file"
        self.diagnostics.append(Diagnostic(
            severity="error",
            phase="syntax",
            code="SYN001",
            message=message or f"Expected '{value}' but found {found}.",
            line=err_line,
            column=err_col,
            suggestion=suggestion or f"Insert '{value}' at this location.",
        ))
        return None

    def synchronize(self) -> None:
        while self.peek() is not None:
            tok = self.peek()
            assert tok is not None
            if tok.value == ";":
                self.advance()
                return
            if tok.value == "}":
                return
            if tok.kind == "KEYWORD" and tok.value in ("int", "float", "double", "bool", "string", "void", "if", "while", "for", "break", "continue", "return", "print"):
                return
            self.advance()

    def parse_program(self) -> ASTNode:
        items: List[ASTNode] = []
        while self.peek() is not None:
            before = self.pos
            stmt = self.parse_top_level()
            if stmt:
                items.append(stmt)
            if self.pos == before:
                # Guarantee forward progress
                self.advance()
        return ASTNode("Program", 1, 1, {"body": items})

    def parse_top_level(self) -> Optional[ASTNode]:
        tok = self.peek()
        if not tok:
            return None
        # Detect function definition: <type> <ident> ( ... ) { ... }
        t1 = self.peek(1)
        t2 = self.peek(2)
        if (
            tok.kind == "KEYWORD"
            and tok.value in ("int", "float", "double", "bool", "string", "void")
            and t1 is not None and t1.kind == "IDENT"
            and t2 is not None and t2.value == "("
        ):
            return self.parse_function()
        return self.parse_statement()

    def parse_function(self) -> Optional[ASTNode]:
        type_tok = self.advance()
        name_tok = self.advance()
        assert type_tok and name_tok
        self.expect_val("(")
        params: List[dict[str, str]] = []
        if self.peek() and self.peek().value != ")":
            while True:
                p_type = self.peek()
                if p_type and p_type.kind == "KEYWORD" and p_type.value in TYPE_KEYWORDS:
                    self.advance()
                    p_name = self.peek()
                    if p_name and p_name.kind == "IDENT":
                        self.advance()
                        params.append({"type": p_type.value, "name": p_name.value})
                    else:
                        self.diagnostics.append(Diagnostic(
                            severity="error", phase="syntax", code="SYN002",
                            message="Expected parameter name after type.",
                            line=p_type.line, column=p_type.column,
                        ))
                else:
                    self.diagnostics.append(Diagnostic(
                        severity="error", phase="syntax", code="SYN003",
                        message=f"Expected parameter type in function '{name_tok.value}'.",
                        line=(p_type.line if p_type else name_tok.line),
                        column=(p_type.column if p_type else name_tok.column),
                    ))
                    break
                if not self.match_val(","):
                    break
        self.expect_val(")")
        body = self.parse_block()
        return ASTNode(
            "FunctionDecl",
            type_tok.line,
            type_tok.column,
            {"return_type": type_tok.value, "name": name_tok.value, "params": params, "body": body},
        )

    def parse_block(self) -> ASTNode:
        brace = self.expect_val("{", "Expected '{' to open block.")
        line = brace.line if brace else 1
        col = brace.column if brace else 1
        stmts: List[ASTNode] = []
        while self.peek() is not None and self.peek().value != "}":
            before = self.pos
            stmt = self.parse_statement()
            if stmt:
                stmts.append(stmt)
            if self.pos == before:
                self.advance()
        self.expect_val("}", "Expected '}' to close block.")
        return ASTNode("Block", line, col, {"body": stmts})

    def parse_statement(self) -> Optional[ASTNode]:
        tok = self.peek()
        if not tok:
            return None

        if tok.value == "{":
            return self.parse_block()

        if tok.value == ";":
            self.advance()
            return None

        if tok.kind == "KEYWORD" and tok.value in TYPE_KEYWORDS:
            return self.parse_var_decl()

        if tok.kind == "KEYWORD" and tok.value == "if":
            return self.parse_if()

        if tok.kind == "KEYWORD" and tok.value == "while":
            return self.parse_while()

        if tok.kind == "KEYWORD" and tok.value == "for":
            return self.parse_for()

        if tok.kind == "KEYWORD" and tok.value == "break":
            kw = self.advance()
            assert kw
            self.expect_val(";", "Missing semicolon ';' after 'break'.")
            return ASTNode("Break", kw.line, kw.column)

        if tok.kind == "KEYWORD" and tok.value == "continue":
            kw = self.advance()
            assert kw
            self.expect_val(";", "Missing semicolon ';' after 'continue'.")
            return ASTNode("Continue", kw.line, kw.column)

        if tok.kind == "KEYWORD" and tok.value == "return":
            return self.parse_return()

        if tok.kind == "KEYWORD" and tok.value == "print":
            return self.parse_print()

        if tok.kind == "IDENT":
            nxt = self.peek(1)
            if nxt and nxt.value in ("=", "++", "--", "+=", "-=", "*=", "/=", "%="):
                node = self.parse_assign_like()
                self.expect_val(";", "Missing semicolon ';' after statement.", "Add ';' at the end of the statement.")
                return node

        # Fallback: try expression statement
        expr = self.parse_expr()
        if expr:
            self.expect_val(";", "Missing semicolon ';' after expression.")
            return ASTNode("ExprStmt", expr.line, expr.column, {"expr": expr})
        self.synchronize()
        return None

    def parse_var_decl(self) -> Optional[ASTNode]:
        type_tok = self.advance()
        assert type_tok
        decls: List[ASTNode] = []
        while True:
            name_tok = self.peek()
            if not name_tok or name_tok.kind != "IDENT":
                self.diagnostics.append(Diagnostic(
                    severity="error", phase="syntax", code="SYN004",
                    message=f"Expected variable name after type '{type_tok.value}'.",
                    line=type_tok.line, column=type_tok.column,
                ))
                self.synchronize()
                return None
            self.advance()
            init = None
            if self.match_val("="):
                init = self.parse_expr()
            decls.append(ASTNode("VarDecl", name_tok.line, name_tok.column, {
                "var_type": type_tok.value,
                "name": name_tok.value,
                "init": init,
            }))
            if not self.match_val(","):
                break
        self.expect_val(";", "Missing semicolon ';' at end of variable declaration.", "Add ';' at the end of the declaration.")
        if len(decls) == 1:
            return decls[0]
        return ASTNode("MultiVarDecl", type_tok.line, type_tok.column, {"decls": decls})

    def parse_assign_like(self) -> Optional[ASTNode]:
        name_tok = self.advance()
        assert name_tok
        op_tok = self.advance()
        if not op_tok:
            return None
        if op_tok.value in ("++", "--"):
            delta = "+" if op_tok.value == "++" else "-"
            return ASTNode("Assign", name_tok.line, name_tok.column, {
                "name": name_tok.value,
                "value": ASTNode("BinOp", op_tok.line, op_tok.column, {
                    "op": delta,
                    "left": ASTNode("Var", name_tok.line, name_tok.column, {"name": name_tok.value}),
                    "right": ASTNode("Literal", op_tok.line, op_tok.column, {"value": "1", "lit_type": "int"}),
                }),
            })
        if op_tok.value in ("+=", "-=", "*=", "/=", "%="):
            bin_op = op_tok.value[0]
            rhs = self.parse_expr()
            return ASTNode("Assign", name_tok.line, name_tok.column, {
                "name": name_tok.value,
                "value": ASTNode("BinOp", op_tok.line, op_tok.column, {
                    "op": bin_op,
                    "left": ASTNode("Var", name_tok.line, name_tok.column, {"name": name_tok.value}),
                    "right": rhs,
                }),
            })
        val = self.parse_expr()
        return ASTNode("Assign", name_tok.line, name_tok.column, {"name": name_tok.value, "value": val})

    def parse_if(self) -> ASTNode:
        kw = self.advance()
        assert kw
        self.expect_val("(", "Expected '(' after 'if'.")
        cond = self.parse_expr()
        self.expect_val(")", "Expected ')' after 'if' condition.")
        then_branch = self.parse_statement()
        else_branch = None
        if self.match_val("else"):
            else_branch = self.parse_statement()
        return ASTNode("If", kw.line, kw.column, {
            "cond": cond,
            "then": then_branch,
            "else": else_branch,
        })

    def parse_while(self) -> ASTNode:
        kw = self.advance()
        assert kw
        self.expect_val("(", "Expected '(' after 'while'.")
        cond = self.parse_expr()
        self.expect_val(")", "Expected ')' after 'while' condition.")
        body = self.parse_statement()
        return ASTNode("While", kw.line, kw.column, {"cond": cond, "body": body})

    def parse_for(self) -> ASTNode:
        kw = self.advance()
        assert kw
        self.expect_val("(", "Expected '(' after 'for'.")
        init = None
        tok = self.peek()
        if tok and tok.value != ";":
            if tok.kind == "KEYWORD" and tok.value in TYPE_KEYWORDS:
                init = self.parse_var_decl()
            else:
                init = self.parse_assign_like()
                self.expect_val(";", "Expected ';' after for-loop initializer.")
        else:
            self.match_val(";")

        cond = None
        if self.peek() and self.peek().value != ";":
            cond = self.parse_expr()
        self.expect_val(";", "Expected ';' after for-loop condition.")

        update = None
        if self.peek() and self.peek().value != ")":
            update = self.parse_assign_like()
        self.expect_val(")", "Expected ')' after for-loop clauses.")

        body = self.parse_statement()
        return ASTNode("For", kw.line, kw.column, {
            "init": init, "cond": cond, "update": update, "body": body
        })

    def parse_return(self) -> ASTNode:
        kw = self.advance()
        assert kw
        val = None
        if self.peek() and self.peek().value != ";":
            val = self.parse_expr()
        self.expect_val(";", "Missing semicolon ';' after 'return' statement.")
        return ASTNode("Return", kw.line, kw.column, {"value": val})

    def parse_print(self) -> ASTNode:
        kw = self.advance()
        assert kw
        self.expect_val("(", "Expected '(' after 'print'.")
        args: List[ASTNode] = []
        if self.peek() and self.peek().value != ")":
            while True:
                arg = self.parse_expr()
                if arg:
                    args.append(arg)
                if not self.match_val(","):
                    break
        self.expect_val(")", "Expected ')' after print argument.")
        self.expect_val(";", "Missing semicolon ';' after 'print' statement.")
        return ASTNode("Print", kw.line, kw.column, {"value": args[0] if args else None, "args": args})

    # Precedence climbing
    def parse_expr(self) -> Optional[ASTNode]:
        return self._parse_binary(0)

    PRECEDENCE = {
        "||": 1,
        "&&": 2,
        "|": 3,
        "^": 4,
        "&": 5,
        "==": 6, "!=": 6,
        "<": 7, "<=": 7, ">": 7, ">=": 7,
        "<<": 8, ">>": 8,
        "+": 9, "-": 9,
        "*": 10, "/": 10, "%": 10,
    }

    def _parse_binary(self, min_prec: int) -> Optional[ASTNode]:
        left = self._parse_unary()
        if left is None:
            return None
        while True:
            tok = self.peek()
            if not tok or tok.value not in self.PRECEDENCE:
                break
            prec = self.PRECEDENCE[tok.value]
            if prec < min_prec:
                break
            op_tok = self.advance()
            assert op_tok
            right = self._parse_binary(prec + 1)
            if right is None:
                self.diagnostics.append(Diagnostic(
                    severity="error", phase="syntax", code="SYN005",
                    message=f"Expected expression after operator '{op_tok.value}'.",
                    line=op_tok.line, column=op_tok.column,
                ))
                break
            left = ASTNode("BinOp", op_tok.line, op_tok.column, {
                "op": op_tok.value, "left": left, "right": right
            })
        return left

    def _parse_unary(self) -> Optional[ASTNode]:
        tok = self.peek()
        if tok and tok.value in ("-", "!", "~"):
            self.advance()
            operand = self._parse_unary()
            if operand is None:
                self.diagnostics.append(Diagnostic(
                    severity="error", phase="syntax", code="SYN006",
                    message=f"Expected operand after unary operator '{tok.value}'.",
                    line=tok.line, column=tok.column,
                ))
                return None
            return ASTNode("UnOp", tok.line, tok.column, {"op": tok.value, "operand": operand})
        return self._parse_primary()

    def _parse_primary(self) -> Optional[ASTNode]:
        tok = self.peek()
        if not tok:
            return None

        if tok.kind == "INT":
            self.advance()
            return ASTNode("Literal", tok.line, tok.column, {"value": tok.value, "lit_type": "int"})

        if tok.kind == "FLOAT":
            self.advance()
            return ASTNode("Literal", tok.line, tok.column, {"value": tok.value, "lit_type": "float"})

        if tok.kind == "STRING":
            self.advance()
            return ASTNode("Literal", tok.line, tok.column, {"value": tok.value, "lit_type": "string"})

        if tok.kind == "KEYWORD" and tok.value in ("true", "false"):
            self.advance()
            return ASTNode("Literal", tok.line, tok.column, {"value": "1" if tok.value == "true" else "0", "lit_type": "bool"})

        if tok.kind == "IDENT":
            self.advance()
            # Function call
            if self.match_val("("):
                args: List[ASTNode] = []
                if self.peek() and self.peek().value != ")":
                    while True:
                        arg = self.parse_expr()
                        if arg:
                            args.append(arg)
                        if not self.match_val(","):
                            break
                self.expect_val(")", f"Expected ')' after arguments to '{tok.value}'.")
                return ASTNode("Call", tok.line, tok.column, {"name": tok.value, "args": args})
            return ASTNode("Var", tok.line, tok.column, {"name": tok.value})

        if tok.value == "(":
            self.advance()
            expr = self.parse_expr()
            self.expect_val(")", "Unclosed parenthesis '('.")
            return expr

        self.diagnostics.append(Diagnostic(
            severity="error", phase="syntax", code="SYN007",
            message=f"Unexpected token '{tok.value}' in expression.",
            line=tok.line, column=tok.column,
            suggestion="Check for missing operands or extra punctuation.",
        ))
        return None


# ---------- Semantic Analyzer ----------

@dataclass
class _Sym:
    name: str
    var_type: str
    line: int
    initialized: bool = False
    used: bool = False


class _SemanticAnalyzer:
    def __init__(self, diagnostics: List[Diagnostic]):
        self.diagnostics = diagnostics
        self.scopes: List[dict[str, _Sym]] = [{}]
        self.functions: dict[str, str] = {}
        self.function_arities: dict[str, int] = {}
        self.loop_depth = 0

    def push_scope(self) -> None:
        self.scopes.append({})

    def pop_scope(self) -> None:
        scope = self.scopes.pop()
        for sym in scope.values():
            if not sym.used:
                self.diagnostics.append(Diagnostic(
                    severity="warning",
                    phase="semantic",
                    code="SEM201",
                    message=f"Unused variable '{sym.name}' declared on line {sym.line}.",
                    line=sym.line,
                    column=1,
                    suggestion=f"Remove '{sym.name}' or use it in an expression/output.",
                ))

    def lookup(self, name: str) -> Optional[_Sym]:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def all_names(self) -> List[str]:
        names: set[str] = set()
        for scope in self.scopes:
            names.update(scope.keys())
        return sorted(names)

    def analyze(self, node: ASTNode) -> None:
        # First pass: collect function names & parameter counts
        for item in node.data.get("body", []):
            if item.kind == "FunctionDecl":
                self.functions[item.data["name"]] = item.data["return_type"]
                self.function_arities[item.data["name"]] = len(item.data.get("params", []))
        for item in node.data.get("body", []):
            self.visit_stmt(item)
        self.pop_scope()

    def visit_stmt(self, node: Optional[ASTNode]) -> bool:
        """Returns True if the statement definitely returns."""
        if node is None:
            return False

        k = node.kind
        if k == "FunctionDecl":
            self.push_scope()
            for p in node.data["params"]:
                self.scopes[-1][p["name"]] = _Sym(p["name"], p["type"], node.line, initialized=True, used=True)
            self.visit_stmt(node.data["body"])
            self.pop_scope()
            return False

        if k == "Block":
            self.push_scope()
            returned = False
            warned_unreachable = False
            for s in node.data["body"]:
                if returned and not warned_unreachable:
                    self.diagnostics.append(Diagnostic(
                        severity="warning",
                        phase="semantic",
                        code="SEM202",
                        message="Unreachable code after 'return' statement.",
                        line=s.line,
                        column=s.column,
                        suggestion="Remove unreachable statements after 'return'.",
                    ))
                    warned_unreachable = True
                if self.visit_stmt(s):
                    returned = True
            self.pop_scope()
            return returned

        if k == "MultiVarDecl":
            for d in node.data["decls"]:
                self.visit_stmt(d)
            return False

        if k == "VarDecl":
            name = node.data["name"]
            vtype = node.data["var_type"]
            if name in self.scopes[-1]:
                prev = self.scopes[-1][name]
                self.diagnostics.append(Diagnostic(
                    severity="error",
                    phase="semantic",
                    code="SEM101",
                    message=f"Variable '{name}' is already declared in this scope (line {prev.line}).",
                    line=node.line,
                    column=node.column,
                    suggestion=f"Rename '{name}' or assign to it without redeclaring '{vtype}'.",
                ))
            init = node.data.get("init")
            if init is not None:
                self.visit_expr(init)
            self.scopes[-1][name] = _Sym(name, vtype, node.line, initialized=(init is not None), used=False)
            return False

        if k == "Assign":
            name = node.data["name"]
            val = node.data.get("value")
            sym = self.lookup(name)
            if sym is None:
                suggestion = self._suggest_name(name)
                self.diagnostics.append(Diagnostic(
                    severity="error",
                    phase="semantic",
                    code="SEM102",
                    message=f"Assignment to undeclared variable '{name}'.",
                    line=node.line,
                    column=node.column,
                    suggestion=suggestion or f"Declare '{name}' before use (e.g. 'int {name};').",
                ))
            if val is not None:
                self.visit_expr(val)
            if sym is not None:
                sym.initialized = True
            return False

        if k == "If":
            cond = node.data.get("cond")
            ctype = self.visit_expr(cond)
            const_cond = self._eval_const(cond)
            if const_cond is not None:
                self.diagnostics.append(Diagnostic(
                    severity="warning",
                    phase="semantic",
                    code="SEM203",
                    message=f"Constant condition in 'if' statement (always {'true' if const_cond else 'false'}).",
                    line=node.line,
                    column=node.column,
                    suggestion="Dead code elimination can remove the unreachable branch.",
                ))
            _ = ctype
            r1 = self.visit_stmt(node.data.get("then"))
            r2 = self.visit_stmt(node.data.get("else")) if node.data.get("else") else False
            return r1 and r2

        if k == "While":
            cond = node.data.get("cond")
            self.visit_expr(cond)
            const_cond = self._eval_const(cond)
            if const_cond is not None and const_cond == 0:
                self.diagnostics.append(Diagnostic(
                    severity="warning",
                    phase="semantic",
                    code="SEM204",
                    message="Loop condition is always false; loop body will never execute.",
                    line=node.line,
                    column=node.column,
                    suggestion="Remove this dead loop or fix the condition.",
                ))
            self.loop_depth += 1
            self.visit_stmt(node.data.get("body"))
            self.loop_depth -= 1
            return False

        if k == "For":
            self.push_scope()
            if node.data.get("init"):
                self.visit_stmt(node.data["init"])
            if node.data.get("cond"):
                self.visit_expr(node.data["cond"])
            if node.data.get("update"):
                self.visit_stmt(node.data["update"])
            if node.data.get("body"):
                self.loop_depth += 1
                self.visit_stmt(node.data["body"])
                self.loop_depth -= 1
            self.pop_scope()
            return False

        if k in ("Break", "Continue"):
            if self.loop_depth == 0:
                self.diagnostics.append(Diagnostic(
                    severity="error",
                    phase="semantic",
                    code="SEM105",
                    message=f"'{k.lower()}' statement used outside of a loop.",
                    line=node.line,
                    column=node.column,
                    suggestion=f"Move '{k.lower()};' inside a 'while' or 'for' loop.",
                ))
            return False

        if k == "Return":
            if node.data.get("value"):
                self.visit_expr(node.data["value"])
            return True

        if k == "Print":
            args = node.data.get("args")
            if args:
                for a in args:
                    self.visit_expr(a)
            elif node.data.get("value"):
                self.visit_expr(node.data["value"])
            return False

        if k == "ExprStmt":
            self.visit_expr(node.data.get("expr"))
            return False

        return False

    def visit_expr(self, node: Optional[ASTNode]) -> str:
        if node is None:
            return "unknown"
        k = node.kind
        if k == "Literal":
            return node.data["lit_type"]
        if k == "Var":
            name = node.data["name"]
            sym = self.lookup(name)
            if sym is None:
                suggestion = self._suggest_name(name)
                self.diagnostics.append(Diagnostic(
                    severity="error",
                    phase="semantic",
                    code="SEM103",
                    message=f"Use of undeclared variable '{name}'.",
                    line=node.line,
                    column=node.column,
                    suggestion=suggestion or f"Declare '{name}' before using it.",
                ))
                return "unknown"
            sym.used = True
            if not sym.initialized:
                self.diagnostics.append(Diagnostic(
                    severity="warning",
                    phase="semantic",
                    code="SEM205",
                    message=f"Variable '{name}' may be used before initialization.",
                    line=node.line,
                    column=node.column,
                    suggestion=f"Initialize '{name}' when declaring it (e.g. '{sym.var_type} {name} = 0;').",
                ))
            return sym.var_type
        if k == "UnOp":
            t = self.visit_expr(node.data.get("operand"))
            return "bool" if node.data["op"] == "!" else t
        if k == "BinOp":
            lt = self.visit_expr(node.data.get("left"))
            rt = self.visit_expr(node.data.get("right"))
            op = node.data["op"]
            if op in ("/", "%"):
                rval = self._eval_const(node.data.get("right"))
                if rval is not None and rval == 0:
                    self.diagnostics.append(Diagnostic(
                        severity="error",
                        phase="semantic",
                        code="SEM104",
                        message=f"Division or modulo by zero detected in '{op}' expression.",
                        line=node.line,
                        column=node.column,
                        suggestion="Change the divisor to a non-zero expression or guard it with an 'if' check.",
                    ))
            if op in ("==", "!=", "<", "<=", ">", ">=", "&&", "||"):
                return "bool"
            if lt == "float" or rt == "float":
                return "float"
            return lt if lt != "unknown" else rt
        if k == "Call":
            fname = node.data["name"]
            args = node.data.get("args", [])
            for arg in args:
                self.visit_expr(arg)
            if fname in self.function_arities and len(args) != self.function_arities[fname]:
                self.diagnostics.append(Diagnostic(
                    severity="error",
                    phase="semantic",
                    code="SEM106",
                    message=f"Function '{fname}' expects {self.function_arities[fname]} argument(s), got {len(args)}.",
                    line=node.line,
                    column=node.column,
                    suggestion=f"Pass exactly {self.function_arities[fname]} argument(s) to '{fname}(...)'.",
                ))
            return self.functions.get(fname, "int")
        return "unknown"

    def _suggest_name(self, name: str) -> Optional[str]:
        candidates = self.all_names()
        matches = difflib.get_close_matches(name, candidates, n=1, cutoff=0.6)
        if matches:
            return f"Did you mean '{matches[0]}'?"
        return None

    def _eval_const(self, node: Optional[ASTNode]) -> Optional[float]:
        if node is None:
            return None
        if node.kind == "Literal":
            if node.data.get("lit_type") == "string":
                return None
            return float(node.data["value"])
        if node.kind == "UnOp":
            v = self._eval_const(node.data.get("operand"))
            if v is None:
                return None
            if node.data["op"] == "-":
                return -v
            if node.data["op"] == "!":
                return 0.0 if v != 0 else 1.0
        if node.kind == "BinOp":
            l = self._eval_const(node.data.get("left"))
            r = self._eval_const(node.data.get("right"))
            if l is None or r is None:
                return None
            op = node.data["op"]
            try:
                if op == "+": return l + r
                if op == "-": return l - r
                if op == "*": return l * r
                if op == "/": return None if r == 0 else l / r
                if op == "%": return None if r == 0 else l % r
                if op == "==": return 1.0 if l == r else 0.0
                if op == "!=": return 1.0 if l != r else 0.0
                if op == "<": return 1.0 if l < r else 0.0
                if op == "<=": return 1.0 if l <= r else 0.0
                if op == ">": return 1.0 if l > r else 0.0
                if op == ">=": return 1.0 if l >= r else 0.0
                if op == "&&": return 1.0 if (l != 0 and r != 0) else 0.0
                if op == "||": return 1.0 if (l != 0 or r != 0) else 0.0
            except ZeroDivisionError:
                return None
        return None


# ---------- TAC Generator ----------

class _TACGen:
    def __init__(self) -> None:
        self.instructions: List[TACInstruction] = []
        self.temp_id = 0
        self.label_id = 0
        self.loop_targets: List[Tuple[str, str]] = []  # (continue_label, break_label)

    def new_temp(self) -> str:
        self.temp_id += 1
        return f"t{self.temp_id}"

    def new_label(self) -> str:
        self.label_id += 1
        return f"L{self.label_id}"

    def emit(self, inst: TACInstruction) -> None:
        self.instructions.append(inst)

    def gen_program(self, prog: ASTNode) -> List[TACInstruction]:
        items = prog.data.get("body", [])
        funcs = [x for x in items if x.kind == "FunctionDecl"]
        non_funcs = [x for x in items if x.kind != "FunctionDecl"]
        main_fn = next((f for f in funcs if f.data.get("name") == "main"), None)
        if main_fn is not None and len(funcs) >= 1 and not non_funcs:
            # Emit main's body directly for clean entry TAC
            self.gen_stmt(main_fn.data["body"])
        else:
            for item in items:
                self.gen_stmt(item)
        return self.instructions

    def gen_functions(self, prog: ASTNode) -> dict[str, dict[str, Any]]:
        func_tacs: dict[str, dict[str, Any]] = {}
        for item in prog.data.get("body", []):
            if item.kind == "FunctionDecl":
                gen = _TACGen()
                gen.gen_stmt(item.data["body"])
                func_tacs[item.data["name"]] = {
                    "name": item.data["name"],
                    "return_type": item.data["return_type"],
                    "params": [p["name"] for p in item.data.get("params", [])],
                    "instructions": gen.instructions,
                }
        return func_tacs

    def gen_stmt(self, node: Optional[ASTNode]) -> None:
        if node is None:
            return
        k = node.kind
        if k == "FunctionDecl":
            self.gen_stmt(node.data["body"])
        elif k == "Block":
            for s in node.data["body"]:
                self.gen_stmt(s)
        elif k == "MultiVarDecl":
            for d in node.data["decls"]:
                self.gen_stmt(d)
        elif k == "VarDecl":
            init = node.data.get("init")
            if init is not None:
                val = self.gen_expr(init)
                self.emit(TACInstruction("assign", dest=node.data["name"], arg1=val, src_line=node.line))
        elif k == "Assign":
            val = self.gen_expr(node.data.get("value"))
            self.emit(TACInstruction("assign", dest=node.data["name"], arg1=val, src_line=node.line))
        elif k == "Print":
            args = node.data.get("args") or ([node.data["value"]] if node.data.get("value") is not None else [])
            for a in args:
                val = self.gen_expr(a)
                self.emit(TACInstruction("print", arg1=val, src_line=node.line))
        elif k == "Return":
            val_node = node.data.get("value")
            if val_node is not None:
                val = self.gen_expr(val_node)
                self.emit(TACInstruction("return", arg1=val, src_line=node.line))
            else:
                self.emit(TACInstruction("return", src_line=node.line))
        elif k == "ExprStmt":
            self.gen_expr(node.data.get("expr"))
        elif k == "If":
            cond = node.data.get("cond")
            then_b = node.data.get("then")
            else_b = node.data.get("else")
            l_else = self.new_label()
            l_end = self.new_label() if else_b else l_else
            self._emit_branch_if_false(cond, l_else, node.line)
            self.gen_stmt(then_b)
            if else_b:
                self.emit(TACInstruction("goto", label=l_end, src_line=node.line))
                self.emit(TACInstruction("label", label=l_else, src_line=node.line))
                self.gen_stmt(else_b)
                self.emit(TACInstruction("label", label=l_end, src_line=node.line))
            else:
                self.emit(TACInstruction("label", label=l_else, src_line=node.line))
        elif k == "While":
            l_start = self.new_label()
            l_end = self.new_label()
            self.emit(TACInstruction("label", label=l_start, src_line=node.line))
            self._emit_branch_if_false(node.data.get("cond"), l_end, node.line)
            self.loop_targets.append((l_start, l_end))
            self.gen_stmt(node.data.get("body"))
            self.loop_targets.pop()
            self.emit(TACInstruction("goto", label=l_start, src_line=node.line))
            self.emit(TACInstruction("label", label=l_end, src_line=node.line))
        elif k == "For":
            if node.data.get("init"):
                self.gen_stmt(node.data["init"])
            l_start = self.new_label()
            l_continue = self.new_label() if node.data.get("update") else l_start
            l_end = self.new_label()
            self.emit(TACInstruction("label", label=l_start, src_line=node.line))
            if node.data.get("cond"):
                self._emit_branch_if_false(node.data["cond"], l_end, node.line)
            self.loop_targets.append((l_continue, l_end))
            if node.data.get("body"):
                self.gen_stmt(node.data["body"])
            self.loop_targets.pop()
            if node.data.get("update"):
                self.emit(TACInstruction("label", label=l_continue, src_line=node.line))
                self.gen_stmt(node.data["update"])
            self.emit(TACInstruction("goto", label=l_start, src_line=node.line))
            self.emit(TACInstruction("label", label=l_end, src_line=node.line))
        elif k == "Break":
            if self.loop_targets:
                self.emit(TACInstruction("goto", label=self.loop_targets[-1][1], src_line=node.line))
        elif k == "Continue":
            if self.loop_targets:
                self.emit(TACInstruction("goto", label=self.loop_targets[-1][0], src_line=node.line))

    def _emit_branch_if_false(self, cond: Optional[ASTNode], target: str, line: int) -> None:
        if cond is None:
            return
        if cond.kind == "BinOp" and cond.data["op"] in ("==", "!=", "<", "<=", ">", ">="):
            left = self.gen_expr(cond.data["left"])
            right = self.gen_expr(cond.data["right"])
            self.emit(TACInstruction(
                "if_false_goto", arg1=left, op=cond.data["op"], arg2=right, label=target, src_line=line
            ))
        else:
            c = self.gen_expr(cond)
            self.emit(TACInstruction("if_false_goto", arg1=c, label=target, src_line=line))

    def gen_expr(self, node: Optional[ASTNode]) -> str:
        if node is None:
            return "0"
        k = node.kind
        if k == "Literal":
            return str(node.data["value"])
        if k == "Var":
            return node.data["name"]
        if k == "UnOp":
            operand = self.gen_expr(node.data["operand"])
            if node.data["op"] == "-" and is_number(operand):
                return format_number(-float(operand))
            t = self.new_temp()
            self.emit(TACInstruction("unop", dest=t, op=node.data["op"], arg1=operand, src_line=node.line))
            return t
        if k == "BinOp":
            left = self.gen_expr(node.data["left"])
            right = self.gen_expr(node.data["right"])
            t = self.new_temp()
            self.emit(TACInstruction("binop", dest=t, op=node.data["op"], arg1=left, arg2=right, src_line=node.line))
            return t
        if k == "Call":
            args = [self.gen_expr(a) for a in node.data.get("args", [])]
            for a in args:
                self.emit(TACInstruction("param", arg1=a, src_line=node.line))
            t = self.new_temp()
            self.emit(TACInstruction("call", dest=t, arg1=node.data["name"], arg_count=len(args), src_line=node.line))
            return t
        return "0"


def compile_c_like_full(
    source: str,
) -> Tuple[List[TACInstruction], List[Diagnostic], List[Token], dict[str, Any], dict[str, dict[str, Any]]]:
    tokens, diagnostics = tokenize_c_like(source)
    parser = _Parser(tokens, diagnostics)
    ast = parser.parse_program()
    analyzer = _SemanticAnalyzer(diagnostics)
    analyzer.analyze(ast)
    tac_gen = _TACGen()
    tac = tac_gen.gen_program(ast)
    func_tacs = tac_gen.gen_functions(ast)
    return tac, diagnostics, tokens, ast.to_dict(), func_tacs


def compile_c_like(source: str) -> Tuple[List[TACInstruction], List[Diagnostic], List[Token], dict[str, Any]]:
    tac, diagnostics, tokens, ast_dict, _ = compile_c_like_full(source)
    return tac, diagnostics, tokens, ast_dict
