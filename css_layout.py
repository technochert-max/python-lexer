"""Геометрия потока, Flexbox и Grid в координатах сцены."""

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


def number(value, default=0):
    if re.fullmatch(r"[+-]?\d*\.?\d+", value):
        return max(-100000, min(100000, float(value)))
    return default


def spacing(mode, extra, count):
    """Начальный сдвиг и добавка к промежутку между элементами."""
    extra = max(0, extra)
    if mode in ("end", "flex-end", "right"):
        return extra, 0
    if mode == "center":
        return extra / 2, 0
    if mode == "space-between" and count > 1:
        return 0, extra / (count - 1)
    if mode == "space-around" and count:
        return extra / (2 * count), extra / count
    if mode == "space-evenly":
        return extra / (count + 1), extra / (count + 1)
    return 0, 0


@dataclass
class Box:
    """Уже измеренный фрагмент сцены, который можно перенести без повторной вёрстки."""

    node: object
    items: list
    width: float
    height: float
    background: object

    def position(self, x, y, height, align):
        own = self.node.style.get("align-self", "auto")
        if own != "auto":
            align = own
        if align in ("stretch", "normal") and self.node.style.get("height", "auto") == "auto":
            self.background["h"] += max(0, height - self.height)
        else:
            y += spacing(align, height - self.height, 1)[0]
        shift(self.items, x, y)


class Container:
    """Общая система измерений для одномерной и двумерной раскладки."""

    def __init__(self, layout, node, left, top, width):
        self.layout = layout
        self.style = node.style
        self.left, self.top, self.width = left, top, width
        self.children = sorted(layout.box_children(node),
                               key=lambda n: number(n.style.get("order", "")))
        self.em = self.style["font-size"]
        self.dx = self.length(self.style.get("column-gap", ""))
        self.dy = self.length(self.style.get("row-gap", ""))
        self.align = self.style.get("align-items", "stretch")
        self.justify = self.style.get("justify-content", "normal")

    def length(self, value, default=0):
        return pixels(value, self.em, self.width, default)

    def measure(self, child, width):
        start = len(self.layout.items)
        width = max(1, width)
        background = {}
        height = self.layout.block(child, 0, 0, width, slot=background)
        return Box(child, self.layout.items[start:], width, height, background)

    def flex(self):
        """Сформировать строки, затем распределить свободное место внутри каждой."""
        direction = self.style.get("flex-direction", "row")
        column = direction.startswith("column")
        reverse = direction.endswith("reverse")
        gap = self.dy if column else self.dx
        limit = (self.layout.height_stack[-1] or 0) if column else self.width
        wrap = self.style.get("flex-wrap", "nowrap") != "nowrap" and limit > 0
        lines = []
        line = []
        used = 0
        for child in self.children:
            s = child.style
            basis = s.get("flex-basis", "auto")
            if basis == "auto":
                basis = s.get("height" if column else "width", "")
            if column:
                cross = self.length(s.get("width", ""), self.width)
                if self.align not in ("stretch", "normal") and "width" not in s:
                    cross = min(cross, self.layout.preferred(child, self.width))
                box = self.measure(child, cross)
                natural = box.height
            else:
                box = None
                natural = self.layout.preferred(child, self.width)
            size = pixels(basis, s["font-size"], limit, natural)
            if column:
                size = max(size, natural)
            grow = max(0, number(s.get("flex-grow", ""), 0))
            shrink = max(0, number(s.get("flex-shrink", ""), 1)) * size
            if line and wrap and used + gap + size > limit:
                lines.append(line)
                line, used = [], 0
            used += size + (gap if line else 0)
            line.append((child, size, grow, shrink, box))
        if line:
            lines.append(line)
        if self.style.get("flex-wrap") == "wrap-reverse":
            lines.reverse()
        offset = 0
        longest = 0
        for line in lines:
            free = limit - sum(entry[1] for entry in line) - gap * (len(line) - 1)
            weight = 2 if free > 0 else 3
            total = sum(entry[weight] for entry in line)
            measured = []
            sizes = [entry[1] for entry in line]
            if total and (not column or free > 0):
                sizes = [e[1] + free * e[weight] / total for e in line]
            if not column:
                # После ограничения минимальной ширины сжимаем только оставшиеся элементы.
                minima = [self.layout.minimum(e[0], limit) for e in line]
                # Не расширять строку из-за суммарных размеров вложенных картинок.
                if sum(minima) + gap * (len(line) - 1) > limit:
                    minima = [self.length(e[0].style.get("min-width", "")) for e in line]
                sizes = [max(v, low) for v, low in zip(sizes, minima)]
                excess = sum(sizes) + gap * (len(line) - 1) - limit
                if excess > 0:
                    capacity = [max(0, v - low) if e[3] else 0
                                for v, low, e in zip(sizes, minima, line)]
                    ratio = min(1, excess / sum(capacity)) if sum(capacity) else 0
                    sizes = [v - ratio * room for v, room in zip(sizes, capacity)]
            for entry, size in zip(line, sizes):
                child, _, _, _, box = entry
                size = max(1, size)
                if not column:
                    size = max(size, self.length(child.style.get("min-width", "")))
                    box = self.measure(child, size)
                measured.append((box, size))
            if reverse:
                measured.reverse()
            extent = sum(size for _, size in measured) + gap * (len(line) - 1)
            longest = max(longest, extent)
            pos, extra = spacing(self.justify, limit - extent, len(line))
            if reverse:
                pos = max(0, limit - extent - pos - extra * (len(line) - 1))
            cross = max(b.width if column else b.height for b, _ in measured)
            if not column and len(lines) == 1:
                cross = max(cross, self.layout.height_stack[-1] or 0)
            for box, size in measured:
                if column:
                    align = box.node.style.get("align-self", self.align)
                    dx = spacing(align, self.width - box.width, 1)[0]
                    box.position(self.left + offset + dx, self.top + pos, size, "stretch")
                else:
                    box.position(self.left + pos, self.top + offset, cross, self.align)
                pos += size + gap + extra
            offset += cross + (self.dx if column else self.dy)
        if column:
            return self.top + max(limit, longest)
        return self.top + max(0, offset - self.dy)

    def tracks(self, pattern):
        """Развернуть repeat с числом повторов или автоматическим заполнением."""
        def repeat(match):
            count, body = match.groups()
            if count in ("auto-fill", "auto-fit"):
                inner = body[len("minmax("):] if body.startswith("minmax(") else body
                minimum = self.length(inner.split(",")[0].strip(), 1)
                n = int((self.width + self.dx) / max(1, minimum + self.dx))
                if count == "auto-fit":
                    n = min(n, len(self.children))
            else:
                n = int(count)
            return " ".join([body] * max(1, min(n, 128)))

        if pattern == "none":
            return []
        pattern = re.sub(r"\[[^]]*\]", "", pattern)
        pattern = re.sub(r"repeat\(\s*(\d{1,5}|auto-fill|auto-fit)\s*,\s*((?:[^()]|\([^()]*\))+)\)",
                         repeat, pattern)
        return re.findall(r"minmax\([^)]*\)|\S+", pattern)[:128]

    def grid(self):
        """Разместить именованные области и свободные ячейки в порядке строк."""
        columns = self.tracks(self.style.get("grid-template-columns", ""))
        rows = self.tracks(self.style.get("grid-template-rows", ""))
        names = re.findall(r"['\"]([^'\"]+)['\"]", self.style.get("grid-template-areas", ""))
        areas = {}
        count = max(1, len(columns))
        for r, line in enumerate(names[:256]):
            for c, name in enumerate(line.split()[:128]):
                count = max(count, c + 1)
                if name.startswith("."):
                    continue
                y, x, _, _ = areas.get(name, (r, c, 0, 0))
                areas[name] = (y, x, r - y + 1, c - x + 1)

        def axis(value, n):
            first, _, last = value.partition("/")
            def index(v):
                if not re.fullmatch(r"-?\d{1,4}", v.strip()):
                    return None
                num = int(v)
                return min(127, num - 1) if num > 0 else min(127, max(0, n + 1 + num))
            start, end = index(first), index(last)
            span = re.search(r"\bspan\s+(\d{1,4})", value)
            if span:
                return start, max(1, min(128, int(span[1])))
            if start is not None and end is not None:
                return start, max(1, end - start)
            return start, 1

        planned = []
        for child in self.children:
            s = child.style
            area = areas.get(s.get("grid-area"))
            if area:
                r, c, h, w = area
            else:
                r, h = axis(s.get("grid-row", ""), len(rows))
                c, w = axis(s.get("grid-column", ""), count)
            w = min(w, 128 - (c or 0))
            count = max(count, (c or 0) + w)
            planned.append((child, r, c, h, w))

        occupied = set()
        placed = []
        cursor = 0
        for child, r, c, h, w in sorted(planned, key=lambda a: (a[1] is None) + (a[2] is None)):
            pos = cursor if r is None and c is None else (r or 0) * count + (c or 0)
            while True:
                y, x = divmod(pos, count)
                if r is not None and c is not None:
                    break
                if x + w <= count and not any((i, j) in occupied
                        for i in range(y, y+h) for j in range(x, x+w)):
                    break
                pos += count if c is not None else 1
            if r is None and c is None:
                cursor = pos + w
            occupied.update((i, j) for i in range(y, y+h) for j in range(x, x+w))
            placed.append((child, y, x, h, w))

        columns += ["1fr"] * (count - len(columns))
        widths, weights = [], []
        flexible = any(t.endswith("fr") or "fr)" in t for t in columns)
        for track in columns:
            match = re.fullmatch(r"minmax\(([^,]+),\s*(.+)\)", track)
            low, high = (match[1].strip(), match[2].strip()) if match else (track, track)
            widths.append(self.length(low))
            if high.endswith("fr"):
                weights.append(max(0, number(high[:-2], 1)))
            elif high in ("auto", "min-content", "max-content"):
                weights.append(int(high == "auto" and not flexible))
            else:
                weights.append(int(self.length(low, -1) == -1))
        for child, _, x, _, w in placed:
            if w == 1 and columns[x] in ("auto", "max-content", "min-content"):
                widths[x] = max(widths[x], self.layout.preferred(child, self.width))
        space = self.width - (count - 1) * self.dx
        remaining = {i for i, w in enumerate(weights) if w}
        while remaining:
            free = space - sum(w for i, w in enumerate(widths) if i not in remaining)
            unit = max(0, free) / sum(weights[i] for i in remaining)
            fixed = {i for i in remaining if widths[i] > unit * weights[i]}
            if not fixed:
                for i in remaining:
                    widths[i] = unit * weights[i]
                break
            remaining -= fixed
        start, extra = spacing(self.justify, space - sum(widths), count)
        dx = self.dx + extra
        heights = [self.length(v) for v in rows]
        boxes = []
        for child, y, x, h, w in placed:
            heights.extend([0] * (y + h - len(heights)))
            width = sum(widths[x:x+w]) + (w - 1) * dx
            box = self.measure(child, width)
            boxes.append((box, y, x, h))
            if h == 1:
                heights[y] = max(heights[y], box.height)
        for box, y, x, h in boxes:
            deficit = box.height - sum(heights[y:y+h]) - self.dy * (h - 1)
            if deficit > 0:
                heights[y+h-1] += deficit
        offsets = [self.top]
        for height in heights:
            offsets.append(offsets[-1] + height + self.dy)
        for box, y, x, h in boxes:
            left = self.left + start + sum(widths[:x]) + x * dx
            box.position(left, offsets[y], offsets[y+h] - offsets[y] - self.dy, self.align)
        return offsets[-1] - (self.dy if heights else 0)
