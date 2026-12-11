"""Shared logic for brace-style languages (C, C++, TypeScript).

Why a shared class instead of inheriting BaseProcessor directly?
BaseProcessor.block_swap / operand_swap rely on string-splitting operators and on
`if (...)` being treated as a 3-child node, which only works by accident for
parenthesized conditions. Here both transforms use tree-sitter *field names*
(condition / consequence / alternative / left / operator / right) so they are
exact. insert_dead_code and var_renaming are inherited unchanged.
"""
import random

from newnat.data_models import FunctionInfo
from newnat.utils import *
from newnat.language_processors.BaseProcessor import BaseProcessor


class CStyleParterns:
    # `&&` / `||` are deliberately NOT swappable: short-circuit evaluation means
    # `p != NULL && p->x > 0` would crash after a swap.
    OPERAND_PAIRS = {
        "<=": ">=", ">=": "<=", "<": ">", ">": "<",
        "==": "==", "!=": "!=",
    }
    LOGIC_PAIRS = {}          # referenced by BaseProcessor.operand_swap

    INT_DECL = "int"          # type keyword for the dead for-loop counter
    FALSE = "0"               # literal used as an always-false condition
    TRUE = "1"                # literal used when a `for (;;)` condition is empty
    # `&&=`, `||=`, `??=` are excluded on purpose (short-circuit semantics).
    COMPOUND_OPS = {"+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}

    @classmethod
    def _wrap(cls, text: str, indent: str) -> bytes:
        return f"\n{indent}".join(text.split("\n")).encode()

    @classmethod
    def get_dead_for_loop(cls, body: str, indent: str) -> bytes:
        if random.random() < 0.5:
            var = f"_i_{random.randint(0, 9)}"
            loop = f"\nfor ( {cls.INT_DECL} {var} = 0; {var} > 0; {var}++ ) {{\n\t{body}\n}}\n"
        else:
            loop = f"\nfor ( ; {cls.FALSE} ; ) {{\n\t{body}\n}}\n"
        return cls._wrap(loop, indent)

    @classmethod
    def get_dead_while_loop(cls, body: str, indent: str) -> bytes:
        cond = cls.FALSE if random.random() < 0.5 else "1 < 0"
        return cls._wrap(f"\nwhile ({cond}) {{\n\t{body}\n}}\n", indent)

    @classmethod
    def get_dead_if_condition(cls, body: str, indent: str) -> bytes:
        cond = cls.FALSE if random.random() < 0.5 else "1 < 0"
        return cls._wrap(f"\nif ({cond}) {{\n\t{body}\n}}\n", indent)

    @classmethod
    def get_reversed_operand(cls, condition: tuple[str, str, str]) -> bytes:
        left, op, right = condition
        return f"{right} {cls.OPERAND_PAIRS[op]} {left}".encode()


class CStyleProcessor(BaseProcessor):
    language: str = ""
    parterns = CStyleParterns

    # Operands considered side-effect free (safe to reorder).
    PURE_ATOMS = {
        "identifier", "field_identifier", "property_identifier",
        "number_literal", "number", "string", "string_literal",
        "char_literal", "true", "false", "null", "nullptr", "this",
        "qualified_identifier",
    }
    PURE_COMPOSITES = {
        "field_expression", "member_expression", "subscript_expression",
        "unary_expression", "pointer_expression", "parenthesized_expression",
    }
    FOR_TYPES = {"for_statement"}
    WHILE_TYPES = {"while_statement"}
    CONTINUE_TYPES = {"continue_statement"}
    # C/C++ use `assignment_expression`, TS/JS use `augmented_assignment_expression`;
    # the operator check (COMPOUND_OPS) filters out plain `=`.
    COMPOUND_NODE_TYPES = {"assignment_expression", "augmented_assignment_expression"}
    NO_PAREN_PARENTS = {"parenthesized_expression", "condition_clause", "template_argument_list"}

    def __init__(self):
        self.config = LANGUAGE_CONFIG[self.language]
        self.dead_code_functions = [
            self.parterns.get_dead_for_loop,
            self.parterns.get_dead_while_loop,
            self.parterns.get_dead_if_condition,
        ]

    # ------------------------------------------------------------------ utils
    def _is_pure(self, node) -> bool:
        if node.type in self.PURE_ATOMS:
            return True
        if node.type in self.PURE_COMPOSITES:
            return all(self._is_pure(c) for c in node.named_children)
        return False

    def _breaks_syntax(self, src: bytes, modified_src: bytes) -> bool:
        """True if the edit turned a clean file into one with parse errors.
        (If the original already had errors we cannot tell, so we allow the edit.)"""
        parser = get_parser(self.language)
        if parser.parse(src).root_node.has_error:
            return False
        return parser.parse(modified_src).root_node.has_error

    def _result(self, fn, src, new_bytes, node, original_code):
        modified_src = replace_bytes(src, new_bytes, node.start_byte, node.end_byte)
        if self._breaks_syntax(src, modified_src):      # reject, caller tries the next candidate
            return bytes(src), original_code, False
        end = fn.end_byte + len(new_bytes) - (node.end_byte - node.start_byte)
        modified_code = modified_src[fn.start_byte:end].decode()
        return modified_src, modified_code, modified_code != original_code

    # ----------------------------------------------------------- insert_dead_code
    def insert_dead_code(self, fn: FunctionInfo, src: bytes) \
        -> tuple[bytes, str, bool]:
        """Like BaseProcessor.insert_dead_code, but the dead block is only inserted
        right after a statement that sits directly inside a `{ ... }` block.
        Inserting after an `if` branch would orphan its `else`; inserting after a
        `do` body would break `do ... while`."""
        original_src, original_code = bytes(src), fn.source
        max_nodes = int(count_children(fn.root_node) / 4)
        statements = extract_statement_within_size(
            fn, src, min_node=1, max_node=max_nodes, endswith=None)
        block_types = set(self.config["condition_blocks"])
        anchors = [s for s in statements if s.parent is not None and s.parent.type in block_types]
        if not statements or not anchors:
            return original_src, original_code, False

        random.shuffle(statements)
        for body in statements:
            anchor = random.choice(anchors)
            dead = random.choice(self.dead_code_functions)(
                text_of(body, src), last_line_indent(anchor, src))
            modified_src = insert_bytes(src, dead, anchor.end_byte)
            if self._breaks_syntax(src, modified_src):
                continue
            modified_code = modified_src[fn.start_byte: fn.end_byte + len(dead)].decode()
            if modified_code != original_code:
                return modified_src, modified_code, True
        return original_src, original_code, False

    # --------------------------------------------------------------- operand_swap
    def operand_swap(self, fn: FunctionInfo, src: bytes) \
        -> tuple[bytes, str, bool]:
        original_src, original_code = bytes(src), fn.source

        candidates = []
        for node in tree_walk(fn.root_node):
            if node.type not in self.config["comparisons"]:
                continue
            left = node.child_by_field_name("left")
            right = node.child_by_field_name("right")
            op = node.child_by_field_name("operator")
            if left is None or right is None or op is None:
                continue
            if text_of(op, src) not in self.parterns.OPERAND_PAIRS:
                continue
            if self._is_pure(left) and self._is_pure(right):
                candidates.append((node, left, op, right))

        random.shuffle(candidates)
        for node, left, op, right in candidates:
            new = self.parterns.get_reversed_operand(
                (text_of(left, src), text_of(op, src), text_of(right, src))
            )
            modified_src, modified_code, changed = self._result(fn, src, new, node, original_code)
            if changed:
                return modified_src, modified_code, True
        return original_src, original_code, False

    # ----------------------------------------------------------------- block_swap
    def block_swap(self, fn: FunctionInfo, src: bytes) \
        -> tuple[bytes, str, bool]:
        """if (c) {A} else {B}  ->  if (!(c)) {B} else {A}"""
        original_src, original_code = bytes(src), fn.source
        block_types = set(self.config["condition_blocks"])
        cond_types = set(self.config["condition_types"])

        candidates = []
        for node in tree_walk(fn.root_node):
            if node.type not in self.config["if_conditions"]:
                continue
            cond = node.child_by_field_name("condition")
            cons = node.child_by_field_name("consequence")
            alt = node.child_by_field_name("alternative")
            if cond is None or cons is None or alt is None:
                continue
            if cond.type not in cond_types:
                continue

            inner = [c for c in cond.named_children if c.type != "comment"]
            # skip `if (init; x)` / `if (T x = f())` (C++), they cannot be negated textually
            if len(inner) != 1 or inner[0].type in ("declaration", "condition_declaration", "expression_statement"):
                continue

            if alt.type in self.config["else_conditions"]:
                bodies = [c for c in alt.named_children if c.type != "comment"]
                body = bodies[-1] if bodies else None
            else:
                body = alt
            # only plain `{...} else {...}`; skips `else if` chains and brace-less bodies
            if body is None or cons.type not in block_types or body.type not in block_types:
                continue
            candidates.append((node, cond, inner[0], cons, body))

        random.shuffle(candidates)
        for node, cond, expr, cons, body in candidates:
            prefix = src[node.start_byte:cond.start_byte].decode()   # "if " / "if constexpr "
            new = (
                f"{prefix}(!({text_of(expr, src)})) "
                f"{text_of(body, src)} else {text_of(cons, src)}"
            ).encode()
            modified_src, modified_code, changed = self._result(fn, src, new, node, original_code)
            if changed:
                return modified_src, modified_code, True
        return original_src, original_code, False

    # ------------------------------------------------------- shared helpers
    @staticmethod
    def _strip_semicolon(text: str) -> str:
        return text.strip().rstrip(";").strip()

    @staticmethod
    def _has_descendant(node, types) -> bool:
        return any(n.type in types for n in tree_walk(node))

    def _condition_expr(self, cond):
        """The single expression inside `( ... )`, or None for declaration / init forms."""
        if cond is None or cond.type not in self.config["condition_types"]:
            return None
        inner = [c for c in cond.named_children if c.type != "comment"]
        if len(inner) != 1 or inner[0].type in ("declaration", "condition_declaration", "expression_statement"):
            return None
        return inner[0]

    # -------------------------------------------------------- for_while_swap
    def _for_to_while(self, node, src, block_types):
        """for (I; C; U) {B}  ->  { I; while (C) {B; U;} }   (None if unsafe)"""
        body = node.child_by_field_name("body")
        cond = node.child_by_field_name("condition")
        init = node.child_by_field_name("initializer")
        upd = node.child_by_field_name("update") or node.child_by_field_name("increment")
        if body is None or body.type not in block_types:
            return None
        # `continue` would skip the moved update; closures would lose per-iteration `let` bindings.
        if self._has_descendant(body, self.CONTINUE_TYPES | set(self.config["functions"])):
            return None

        init_text = self._strip_semicolon(text_of(init, src)) if init is not None else ""
        init_text = init_text + ";" if init_text else ""
        cond_text = self._strip_semicolon(text_of(cond, src)) if cond is not None else ""
        cond_text = cond_text or self.parterns.TRUE
        upd_text = text_of(upd, src).strip() if upd is not None else ""

        body_text = text_of(body, src).rstrip()
        if not body_text.endswith("}"):
            return None
        new_body = body_text[:-1].rstrip()
        if upd_text:
            new_body += f"\n{upd_text};"
        new_body += "\n}"
        return f"{{\n{init_text}\nwhile ({cond_text}) {new_body}\n}}"

    def _while_to_for(self, node, src):
        """while (C) S  ->  for ( ; C ; ) S   (always safe, `continue` keeps working)"""
        expr = self._condition_expr(node.child_by_field_name("condition"))
        body = node.child_by_field_name("body")
        if expr is None or body is None:
            return None
        return f"for ( ; {text_of(expr, src)} ; ) {text_of(body, src)}"

    def for_while_swap(self, fn: FunctionInfo, src: bytes) \
        -> tuple[bytes, str, bool]:
        original_src, original_code = bytes(src), fn.source
        block_types = set(self.config["condition_blocks"])

        candidates = []
        for node in tree_walk(fn.root_node):
            if node.has_error:
                continue
            if node.type in self.FOR_TYPES:
                new_text = self._for_to_while(node, src, block_types)
            elif node.type in self.WHILE_TYPES:
                new_text = self._while_to_for(node, src)
            else:
                continue
            if new_text is not None:
                candidates.append((node, new_text))

        random.shuffle(candidates)
        for node, new_text in candidates:
            modified_src, modified_code, changed = self._result(fn, src, new_text.encode(), node, original_code)
            if changed:
                return modified_src, modified_code, True
        return original_src, original_code, False

    # ------------------------------------------------- compound_assign_expand
    def compound_assign_expand(self, fn: FunctionInfo, src: bytes) \
        -> tuple[bytes, str, bool]:
        """x += e  ->  x = x + (e)   (only when `x` has no side effects)"""
        original_src, original_code = bytes(src), fn.source

        candidates = []
        for node in tree_walk(fn.root_node):
            if node.type not in self.COMPOUND_NODE_TYPES or node.has_error:
                continue
            left = node.child_by_field_name("left")
            op = node.child_by_field_name("operator")
            right = node.child_by_field_name("right")
            if left is None or op is None or right is None:
                continue
            if text_of(op, src) in self.parterns.COMPOUND_OPS and self._is_pure(left):
                candidates.append((node, left, op, right))

        random.shuffle(candidates)
        for node, left, op, right in candidates:
            l, o, r = text_of(left, src), text_of(op, src)[:-1], text_of(right, src)
            if right.type not in self.PURE_ATOMS:
                r = f"({r})"
            modified_src, modified_code, changed = self._result(
                fn, src, f"{l} = {l} {o} {r}".encode(), node, original_code)
            if changed:
                return modified_src, modified_code, True
        return original_src, original_code, False

    # ---------------------------------------------------------- redundant_paren
    def redundant_paren(self, fn: FunctionInfo, src: bytes) \
        -> tuple[bytes, str, bool]:
        """a + b  ->  (a + b)"""
        original_src, original_code = bytes(src), fn.source

        candidates = [
            n for n in tree_walk(fn.root_node)
            if n.type == "binary_expression" and not n.has_error
            and n.parent is not None and n.parent.type not in self.NO_PAREN_PARENTS
        ]
        random.shuffle(candidates)
        for node in candidates:
            modified_src, modified_code, changed = self._result(
                fn, src, f"({text_of(node, src)})".encode(), node, original_code)
            if changed:
                return modified_src, modified_code, True
        return original_src, original_code, False