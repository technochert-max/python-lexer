"""Лексический и синтаксический анализ CSS."""

import re
from dataclasses import dataclass
from typing import NamedTuple


class Token(NamedTuple):
    """Тип, исходный текст и смещение от начала таблицы стилей."""

    kind: str
    value: str
    offset: int


_NAME = r"(?:--|-?[^\W\d])[\w-]*"
_NUMBER = r"[+-]?(?:\d*\.\d+|\d+)(?:[eE][+-]?\d+)?"
_TOKEN = re.compile(
    r"(?P<SPACE>\s+)"
    r"|(?P<COMMENT>/\*.*?(?:\*/|\Z))"
    r"""|(?P<STRING>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')"""
    r"|(?P<HASH>#[\w-]+)"
    rf"|(?P<AT>@{_NAME})"
    rf"|(?P<DIMENSION>{_NUMBER}{_NAME})"
    rf"|(?P<PERCENTAGE>{_NUMBER}%)"
    rf"|(?P<NUMBER>{_NUMBER})"
    rf"|(?P<IDENT>{_NAME})"
    r"|(?P<DELIM>.)",
    re.DOTALL,
)


def tokenize_css(source: str):
    """Разбить CSS на лексемы. Пробелы нужны для селекторов потомков."""
    for match in _TOKEN.finditer(source):
        kind = match.lastgroup
        if kind != "COMMENT":
            value = match.group()
            yield Token(value if kind == "DELIM" else kind, value, match.start())


@dataclass(frozen=True)
class Declaration:
    """Свойство, его значение и признак повышенного приоритета."""

    name: str
    value: str
    important: bool


@dataclass(frozen=True)
class Selector:
    """Цепочка составных селекторов и отношения между ними."""

    parts: tuple
    relations: tuple
    specificity: tuple


@dataclass(frozen=True)
class Rule:
    """Группа селекторов с общим набором объявлений."""

    selectors: tuple
    declarations: tuple
    media: tuple = ()


def _trim(tokens):
    start, end = 0, len(tokens)
    while start < end and tokens[start].kind == "SPACE":
        start += 1
    while end > start and tokens[end - 1].kind == "SPACE":
        end -= 1
    return tokens[start:end]


def _split(tokens, separator):
    """Учитывать вложенные скобки в функциях и значениях."""
    start = 0
    stack = []
    pairs = {"(": ")", "[": "]", "{": "}"}
    for i, token in enumerate(tokens):
        if token.kind in pairs:
            stack.append(pairs[token.kind])
        elif stack and token.kind == stack[-1]:
            stack.pop()
        elif not stack and token.kind == separator:
            yield _trim(tokens[start:i])
            start = i + 1
    yield _trim(tokens[start:])


def _selector(tokens):
    parts, relations = [], []
    ids = classes = tags = 0
    i = 0
    while i < len(tokens):
        part = []
        if tokens[i].kind in ("IDENT", "*"):
            part.append(("tag", tokens[i].value.lower()))
            tags += tokens[i].kind == "IDENT"
            i += 1
        while i < len(tokens):
            if (tokens[i].kind == ":" and i + 1 < len(tokens)
                    and tokens[i + 1].value.lower() == "root"):
                part.append(("root", ""))
                classes += 1
                i += 1
            elif tokens[i].kind == "[":
                end = i + 1
                while end < len(tokens) and tokens[end].kind != "]":
                    end += 1
                args = [t for t in tokens[i+1:end] if t.kind != "SPACE"]
                if end == len(tokens) or not args or args[0].kind != "IDENT":
                    return None
                op = "".join(t.value for t in args[1:-1])
                if len(args) != 1 and op not in ("=", "~="):
                    return None
                part.append(("attr", (args[0].value.lower(), op, args[-1].value.strip("'\""))))
                classes += 1
                i = end
            elif tokens[i].kind == "HASH":
                part.append(("id", tokens[i].value[1:]))
                ids += 1
            elif (tokens[i].kind == "." and i + 1 < len(tokens)
                  and tokens[i + 1].kind == "IDENT"):
                i += 1
                part.append(("class", tokens[i].value))
                classes += 1
            else:
                break
            i += 1
        if not part:
            return None
        parts.append(tuple(part))
        if i == len(tokens):
            break
        if tokens[i].kind not in ("SPACE", ">"):
            return None
        while i < len(tokens) and tokens[i].kind == "SPACE":
            i += 1
        if i < len(tokens) and tokens[i].kind == ">":
            relations.append(">")
            i += 1
            while i < len(tokens) and tokens[i].kind == "SPACE":
                i += 1
        else:
            relations.append(" ")
        if i == len(tokens):
            return None
    if parts:
        return Selector(tuple(parts), tuple(relations), (ids, classes, tags))


def _declarations(tokens):
    for group in _split(tokens, ";"):
        if not group or group[0].kind != "IDENT":
            continue
        rest = _trim(group[1:])
        if not rest or rest[0].kind != ":":
            continue
        value = _trim(rest[1:])
        important = False
        if value and value[-1].value.lower() == "important":
            before = _trim(value[:-1])
            if before and before[-1].kind == "!":
                value = _trim(before[:-1])
                important = True
        if value and not any(t.kind in ("{", "}", "!") for t in value):
            name = group[0].value
            yield Declaration(name if name.startswith('--') else name.lower(),
                              "".join(t.value for t in value), important)


def parse_declarations(source: str):
    """Разобрать содержимое атрибута style."""
    return tuple(_declarations(list(tokenize_css(source))))


def parse_css(source: str, media=()):
    """Сохранить порядок и условия правил для повторной вёрстки окна."""
    return _rules(list(tokenize_css(source)), media)


def _rules(tokens, media):
    rules = []
    i = 0
    while i < len(tokens):
        start = i
        while i < len(tokens) and tokens[i].kind not in ("{", "}", ";"):
            i += 1
        header = _trim(tokens[start:i])
        i += 1
        if i > len(tokens) or tokens[i - 1].kind != "{":
            continue
        start = i
        depth = 1
        while i < len(tokens) and depth:
            if tokens[i].kind == "{":
                depth += 1
            elif tokens[i].kind == "}":
                depth -= 1
            i += 1
        body = tokens[start:i if depth else i - 1]
        if header and header[0].value.lower() == "@media" and len(media) < 32:
            query = "".join(t.value for t in header[1:]).strip()
            if query:
                rules.extend(_rules(body, media + (query,)))
            continue
        if not header or header[0].kind == "AT":
            continue
        selectors = tuple(_selector(group) for group in _split(header, ","))
        declarations = tuple(_declarations(body))
        if all(selectors) and declarations:
            rules.append(Rule(selectors, declarations, media))
    return rules
