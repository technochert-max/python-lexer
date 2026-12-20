"""Вычисление условий экрана и подстановка пользовательских свойств CSS."""

import re
from functools import lru_cache

from css_lexer import tokenize_css


@lru_cache(maxsize=1024)
def media_matches(query, width, height):
    """Проверить список запросов для светлого экрана в пикселях CSS."""
    def condition(term):
        term = term.strip()
        if term in ("screen", "all"):
            return True
        if not (term.startswith("(") and term.endswith(")")):
            return False
        key, _, value = term[1:-1].partition(":")
        key, value = key.strip(), value.strip()
        if key == "orientation":
            return value == ("landscape" if width > height else "portrait")
        if key == "prefers-color-scheme":
            return value == "light"
        axis = re.fullmatch(r"(?:(min|max)-)?(width|height)", key)
        calc = re.fullmatch(r"calc\(\s*([\d]+(?:\.\d+)?)px\s*([-+])\s*(\d+(?:\.\d+)?)px\s*\)", value)
        if calc:
            value = str(float(calc[1]) + float(calc[2] + calc[3])) + "px"
        length = re.fullmatch(r"(\d*\.?\d+)(px|em|rem)?", value)
        if not axis or not length:
            return False
        limit = float(length[1]) * (16 if length[2] in ("em", "rem") else 1)
        size = width if axis[2] == "width" else height
        return {"min": size >= limit, "max": size <= limit, None: size == limit}[axis[1]]

    for branch in query.lower().split(","):
        branch = branch.strip()
        negative = branch.startswith("not ")
        branch = re.sub(r"^(not|only)\s+", "", branch)
        if all(condition(s) for s in re.split(r"\band\b", branch)) != negative:
            return True
    return False


@lru_cache(maxsize=4096)
def _parts(value):
    """Выделить var() вне кавычек, оставив вложенные функции в запасном значении."""
    tokens = list(tokenize_css(value))
    start = i = 0
    pieces = []
    while i + 1 < len(tokens):
        if tokens[i].value.lower() != "var" or tokens[i + 1].kind != "(":
            i += 1
            continue
        pieces.append(value[start:tokens[i].offset])
        i += 2
        begin = i
        comma = None
        depth = 1
        while i < len(tokens):
            token = tokens[i]
            if token.kind == "(":
                depth += 1
            elif token.kind == ")":
                depth -= 1
                if not depth:
                    break
            elif token.kind == "," and depth == 1 and comma is None:
                comma = i
            i += 1
        if depth:
            return None
        name = "".join(t.value for t in tokens[begin:i if comma is None else comma]).strip()
        if not name.startswith("--"):
            return None
        fallback = None if comma is None else value[tokens[comma].offset + 1:tokens[i].offset].strip()
        pieces.append((name, fallback))
        start = tokens[i].offset + 1
        i += 1
    pieces.append(value[start:])
    return pieces


class Variables:
    """Разрешить ссылки в пределах одного элемента, наследуя вычисленные значения."""

    def __init__(self, parent, local):
        self.parent = parent
        self.local = local
        self.values = {}
        self.stack = []
        self.invalid = set()

    def get(self, name):
        if name not in self.local or self.local[name] in ("inherit", "unset"):
            return self.parent.get(name)
        if name in self.stack:
            self.invalid.update(self.stack[self.stack.index(name):])
            return None
        if name not in self.values:
            self.stack.append(name)
            value = self.resolve(self.local[name])
            self.stack.pop()
            self.values[name] = None if name in self.invalid or value == "initial" else value
        return self.values[name]

    def resolve(self, value, depth=0):
        """Разобрать вложенные ссылки, ограничивая глубину и объём результата."""
        if depth + len(self.stack) > 64:
            return None
        if "var(" not in value.lower():
            return value
        parts = _parts(value)
        if parts is None:
            return None
        result = []
        size = 0
        for part in parts:
            if isinstance(part, tuple):
                name, fallback = part
                part = self.get(name)
                if part is None and fallback is not None:
                    part = self.resolve(fallback, depth + 1)
                if part is None:
                    return None
            size += len(part)
            if size > 65536:
                return None
            result.append(part)
        return "".join(result)
