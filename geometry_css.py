"""Геометрия потока, смещения и маркеры списков."""

import re
from dataclasses import dataclass

from css_styles import pixels


def offset(value, em, reference):
    """Сохранить знак смещений и внешних отступов."""
    return -pixels(value[1:], em, reference) if value.startswith("-") else pixels(value, em, reference)


def shift(items, dx, dy):
    """Перенести фрагмент, оставив фиксированные элементы у края окна."""
    for item in items:
        if not item.get("fixed"):
            item["x"] += dx
            item["y"] += dy
            if "stop" in item:
                item["stop"] += dy
                item["anchor"] += dy


def marker(kind, number):
    """Сформировать маркер списка по номеру и стилю."""
    if kind in ("lower-alpha", "upper-alpha", "lower-latin", "upper-latin") and number > 0:
        letters = ""
        while number:
            number, index = divmod(number - 1, 26)
            letters = chr(97 + index) + letters
        return (letters.upper() if kind.startswith("upper") else letters) + "."
    if kind in ("lower-roman", "upper-roman") and 0 < number < 4000:
        letters = ""
        for value, digits in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
                              (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                              (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
            count, number = divmod(number, value)
            letters += digits * count
        return (letters.lower() if kind.startswith("lower") else letters) + "."
    return {"none": "", "decimal": f"{number}.", "decimal-leading-zero": f"{number:02d}.",
            "square": "▪", "circle": "◦"}.get(kind, "•")


def integer(value, default):
    return int(value) if re.fullmatch(r"[+-]?\d{1,8}", value.strip()) else default


@dataclass
class FloatBox:
    side: str
    x: float
    top: float
    right: float
    bottom: float


def bounds(floats, left, y, width, minimum=1):
    """Найти свободный отрезок строки или спуститься под ближайшую картинку."""
    while True:
        active = [f for f in floats if f.top <= y < f.bottom]
        lo, hi = left, left + width
        for f in active:
            if f.side == "left":
                lo = max(lo, f.right)
            else:
                hi = min(hi, f.x)
        if not active or hi - lo >= min(minimum, width):
            return lo, max(1, hi - lo), y
        y = min(f.bottom for f in active)
