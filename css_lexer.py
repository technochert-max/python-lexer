"""Лексический анализ CSS с сохранением исходных позиций лексем."""

import re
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
