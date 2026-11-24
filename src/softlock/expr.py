"""Requirement expressions: a tiny boolean language over items and flags.

Grammar:
    expr  := and ("or" and)*
    and   := unary ("and" unary)*
    unary := "not" unary | atom
    atom  := "true" | NAME | NAME ">=" INT | "(" expr ")"
    NAME  := [A-Za-z_][A-Za-z0-9_]*

A bare NAME is true when it is an item with quantity >= 1 or a set flag;
``NAME >= N`` is true when the item quantity is >= N. No eval is used.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field

_TOKEN = re.compile(r"\s*(?:(>=)|([()])|(\d+)|([A-Za-z_][A-Za-z0-9_]*))")
_KEYWORDS = frozenset({"true", "and", "or", "not"})


class ExprError(ValueError):
    """Raised when a requirement expression cannot be parsed."""


_Eval = Callable[[Mapping[str, int], Collection[str]], bool]


@dataclass(frozen=True)
class Expr:
    source: str
    _fn: _Eval = field(compare=False, repr=False)
    _names: frozenset[str] = field(compare=False, repr=False)
    _negated: frozenset[str] = field(default=frozenset(), compare=False, repr=False)

    def evaluate(self, inv: Mapping[str, int], flags: Collection[str]) -> bool:
        return self._fn(inv, flags)

    def names(self) -> frozenset[str]:
        return self._names

    def negated_names(self) -> frozenset[str]:
        """Names that appear under an odd number of `not` somewhere in the expression."""
        return self._negated


def _tokenize(text: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = _TOKEN.match(text, pos)
        if not m:
            raise ExprError(f"invalid expression {text!r}: unexpected character at {pos}")
        op, paren, num, word = m.groups()
        if op:
            tokens.append(("op", op))
        elif paren:
            tokens.append(("paren", paren))
        elif num:
            tokens.append(("int", num))
        else:
            tokens.append(("kw" if word in _KEYWORDS else "name", word))
        pos = m.end()
    return tokens


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.tokens = _tokenize(text)
        self.i = 0
        self.names: set[str] = set()
        self.negated: set[str] = set()
        self.under_not = False  # inside an odd number of `not`

    def fail(self, why: str) -> ExprError:
        return ExprError(f"invalid expression {self.text!r}: {why}")

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self) -> tuple[str, str]:
        tok = self.peek()
        if tok is None:
            raise self.fail("unexpected end")
        self.i += 1
        return tok

    def accept(self, kind: str, value: str) -> bool:
        if self.peek() == (kind, value):
            self.i += 1
            return True
        return False

    def parse(self) -> _Eval:
        fn = self.expr()
        if self.peek() is not None:
            raise self.fail(f"unexpected {self.peek()[1]!r}")
        return fn

    def expr(self) -> _Eval:
        parts = [self.and_()]
        while self.accept("kw", "or"):
            parts.append(self.and_())
        if len(parts) == 1:
            return parts[0]
        return lambda inv, flags: any(p(inv, flags) for p in parts)

    def and_(self) -> _Eval:
        parts = [self.unary()]
        while self.accept("kw", "and"):
            parts.append(self.unary())
        if len(parts) == 1:
            return parts[0]
        return lambda inv, flags: all(p(inv, flags) for p in parts)

    def unary(self) -> _Eval:
        if self.accept("kw", "not"):
            self.under_not = not self.under_not
            inner = self.unary()
            self.under_not = not self.under_not
            return lambda inv, flags: not inner(inv, flags)
        return self.atom()

    def atom(self) -> _Eval:
        kind, value = self.take()
        if kind == "kw" and value == "true":
            return lambda inv, flags: True
        if kind == "paren" and value == "(":
            inner = self.expr()
            if not self.accept("paren", ")"):
                raise self.fail("missing ')'")
            return inner
        if kind == "name":
            self.names.add(value)
            if self.under_not:
                self.negated.add(value)
            if self.accept("op", ">="):
                kind2, num = self.take()
                if kind2 != "int":
                    raise self.fail(f"expected a number after '>=', got {num!r}")
                need = int(num)
                return lambda inv, flags: inv.get(value, 0) >= need
            return lambda inv, flags: inv.get(value, 0) >= 1 or value in flags
        raise self.fail(f"unexpected {value!r}")


def parse(text: str | None) -> Expr:
    """Parse a requirement expression; None or empty means always true."""
    if text is None or text.strip() == "":
        return Expr("true", lambda inv, flags: True, frozenset())
    parser = _Parser(text)
    fn = parser.parse()
    return Expr(text, fn, frozenset(parser.names), frozenset(parser.negated))
