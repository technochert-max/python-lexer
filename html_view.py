"""Построение модели страницы для графа сцены Qt Quick."""

import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QImage

from css_layout import Container, FloatBox, bounds, integer, marker, number, offset, shift
from css_styles import attributes, compute_style, load_rules, pixels
from svg_view import render_svg


BLOCKS = set("html body main section header footer article aside nav div p pre "
             "h1 h2 h3 h4 h5 h6 blockquote hr figure figcaption ul ol li table "
             "tr td th form address dl dt dd".split())
HIDDEN = {"head", "title", "script", "style", "template", "link", "meta"}
MAX_BYTES = 8 * 1024 * 1024


@dataclass
class Element:
    """Узел с вычисленными стилями и видимыми дочерними элементами."""

    tag: str
    style: dict
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)
    text: str = ""
    marker: str = ""


def _image(url):
    try:
        if urlsplit(url).scheme not in {"file", "http", "https", "data"}:
            return QImage()
        req = Request(url, headers={"User-Agent": "PythonLexerBrowser/1.0"})
        with urlopen(req, timeout=5) as response:
            data = response.read(MAX_BYTES + 1)
        if len(data) <= MAX_BYTES:
            return QImage.fromData(data)
    except (OSError, ValueError, UnicodeError, EOFError):
        pass
    return QImage()


def prepare_page(root, path, rules=None):
    """Рассчитать стили, подготовить SVG и собрать адреса остальных картинок."""
    if rules is None:
        rules = load_rules(root, path)
    base = Path(path).resolve().as_uri()
    images = {}

    def visit(node, parent, ancestors):
        if node.kind == "text":
            return Element("#text", parent, text=node.text or "")
        if node.kind != "element" or node.name in HIDDEN:
            return None
        chain = ancestors + (node,)
        style = compute_style(chain, parent, rules)
        attrs = attributes(node)
        if (style.get("display") == "none" or "hidden" in attrs
                or style.get("visibility") in ("hidden", "collapse")
                or (style.get("position") in ("absolute", "fixed")
                    and number(style.get("opacity", ""), 1) == 0)):

            return None
        element = Element(node.name, style, attrs)
        if node.name == "svg":
            image = render_svg(chain, rules)
            if image.isNull():
                return Element("#text", style, text=attrs.get("aria-label", ""))
            key = f"inline-svg:{id(node)}"
            images[key] = image
            attrs.pop("height", None)
            return Element("img", style, attrs, text=key)
        if node.name == "img":
            source = attrs.get("src", "").strip()
            try:
                url = urljoin(base, source) if source else ""
            except ValueError:
                url = ""
            if not url:
                element.tag = "#text"
                element.text = attrs.get("alt", "Изображение")
            else:
                images.setdefault(url, None)
                element.text = url
        populate(element, node, chain)
        return element

    def populate(element, node, chain):
        reverse = "reversed" in element.attrs
        count = sum(c.name == "li" for c in node.children) if reverse else 1
        number = integer(element.attrs.get("start", ""), count)
        types = {"1": "decimal", "a": "lower-alpha", "A": "upper-alpha",
                 "i": "lower-roman", "I": "upper-roman"}
        for child in node.children:
            item = visit(child, element.style, chain)
            if item is None:
                continue
            if item.tag == "li":
                number = integer(item.attrs.get("value", ""), number)
                kind = item.style.get("list-style-type", "disc")
                if element.tag == "ol" and kind == "decimal":
                    kind = types.get(element.attrs.get("type"), kind)
                if item.style.get("display", "list-item") == "list-item":
                    item.marker = marker(kind, number)
                number += -1 if reverse else 1
            element.children.append(item)

    page = Element("#document", {"font-size": 16, "color": "#171717"})
    populate(page, root, ())
    return page, images


def color(value, fallback="transparent"):
    """Преобразовать цвет CSS в формат Qt, включая каналы прозрачности."""
    value = value.strip().lower()
    if re.fullmatch(r"#[a-f0-9]{4}|#[a-f0-9]{8}", value):
        if len(value) == 5:
            value = "#" + "".join(c * 2 for c in value[1:])
        value = "#" + value[-2:] + value[1:-2]
    match = re.fullmatch(r"rgba?\(([^()]*)\)", value)
    if match:
        try:
            parts = match[1].split(",")
            rgb = [int(x) for x in parts[:3]]
            alpha = round(float(parts[3]) * 255) if len(parts) == 4 else 255
            if len(rgb) == 3 and all(0 <= n <= 255 for n in rgb + [alpha]):
                return QColor(*rgb, alpha).name(QColor.NameFormat.HexArgb)
        except (ValueError, OverflowError):
            pass
    return value if QColor(value).isValid() else fallback


@lru_cache(maxsize=256)
def metrics(family, size, bold, italic):
    font = QFont(family)
    font.setPixelSize(size)
    font.setBold(bold)
    font.setItalic(italic)
    return QFontMetricsF(font)


def typography(style):
    family = style.get("font-family", "Segoe UI").split(",")[0].strip(" '\"")
    family = {"monospace": "Consolas", "sans-serif": "Arial",
              "serif": "Times New Roman"}.get(family, family)
    bold = style.get("font-weight") in {"bold", "bolder", "600", "700", "800", "900"}
    italic = style.get("font-style") in {"italic", "oblique"}
    size = style["font-size"]
    decoration = style.get("text-decoration", "")
    return metrics(family, size, bold, italic), dict(
        family=family, size=size, bold=bold, italic=italic,
        underline="underline" in decoration, strike="line-through" in decoration,
        color=color(style.get("color", ""), "black"),
    )


def rectangle(x, y, width, height, fill, stroke=0, edge="transparent", radius=0):
    return dict(kind="box", x=x, y=y, w=width, h=height, color=fill,
                stroke=stroke, edge=edge, radius=radius)


class Layout:
    """Разместить блоки, строки и ячейки в координатах страницы."""

    def __init__(self, resources, viewport=(900, 650)):
        self.resources = resources
        self.viewport = viewport
        self.contexts = []
        self.height_stack = []
        self.items = []
        # Размеры чисто зависят от узла, доступной ширины и ресурсов этого Layout.
        # Новый Layout при reflow автоматически сбрасывает кеш.
        self._minimum_cache = {}
        self._preferred_cache = {}

    def box_children(self, node):
        """Обернуть непосредственный текст и изображения в анонимные блоки."""
        for child in node.children:
            if child.tag != "#text" and child.style.get("position") in ("absolute", "fixed"):
                self.defer(child, 0, 0)
                continue
            if child.tag == "#text" and not child.text.strip():
                continue
            if child.tag in ("#text", "img"):
                style = {"font-size": child.style["font-size"],
                         "text-align": child.style.get("text-align", "left")}
                if child.tag == "img":
                    for key in ("order", "flex-grow", "flex-shrink", "flex-basis",
                                "grid-column", "grid-row", "grid-area", "align-self"):
                        if key in child.style:
                            style[key] = child.style[key]
                yield Element("#anonymous", style, children=[child])
            else:
                yield child

    def _measure_cached(self, cache, measure, node, width):
        # Листья измеряются быстро; кешируем только составные элементы.
        if not node.children:
            return measure(node, width)
        # Element изменяемый и не хешируемый. Ссылка защищает от повторного
        # использования id временного узла в пределах одного расчёта.
        key = (id(node), width)
        if key not in cache:
            cache[key] = (node, measure(node, width))
        return cache[key][1]

    def minimum(self, node, width):
        return self._measure_cached(self._minimum_cache, self._measure_minimum, node, width)

    def _measure_minimum(self, node, width):
        """Измерить неразрывные фрагменты до сжатия строки Flexbox."""
        style = node.style
        em = style["font-size"]
        if node.tag == "#text":
            fm = typography(style)[0]
            words = [node.text.strip()] if style.get("white-space") == "nowrap" else node.text.split()
            return max((fm.horizontalAdvance(word) for word in words), default=0)
        if node.tag == "img":
            # Картинка с относительной шириной может уменьшаться вместе с колонкой.
            if any(style.get(k, "").endswith("%") for k in ("width", "max-width")):
                return 0
            return min(width, self.preferred(node, width))
        explicit = pixels(style.get("min-width", ""), em, width, -1)
        if explicit >= 0:
            return explicit
        sizes = [self.minimum(c, width) for c in node.children
                 if c.tag == "#text" or c.style.get("position") not in ("absolute", "fixed")]
        row = (style.get("display") in ("flex", "inline-flex")
               and style.get("flex-direction", "row").startswith("row")
               and style.get("flex-wrap", "nowrap") == "nowrap")
        size = sum(sizes) if row else max(sizes, default=0)
        size = min(size, pixels(style.get("width", ""), em, width, size))
        return min(width, size + sum(pixels(style.get(k, ""), em, width)
                                    for k in ("padding-left", "padding-right", "margin-left", "margin-right")))

    def preferred(self, node, width):
        return self._measure_cached(self._preferred_cache, self._measure_preferred, node, width)

    def _measure_preferred(self, node, width):
        """Оценить ширину элемента до распределения места в строке."""
        style = node.style
        em = style["font-size"]
        if node.tag == "#text":
            return typography(style)[0].horizontalAdvance(re.sub(r"\s+", " ", node.text))
        if node.tag == "img":
            image = self.resources.get(node.text)
            default = image[1].width() if image else em
            image_width = pixels(style.get("width", node.attrs.get("width", "")), em, width, default)
            return image_width + sum(pixels(style.get(k, ""), em, width)
                                     for k in ("margin-left", "margin-right"))
        natural = 0
        line = 0
        for child in node.children:
            if child.tag != "#text" and child.style.get("position") in ("absolute", "fixed"):
                continue
            size = self.preferred(child, width)
            if child.tag in BLOCKS and style.get("display") not in ("flex", "inline-flex"):
                natural = max(natural, line, size)
                line = 0
            else:
                line += size
            if max(line, natural) >= width:
                break
        size = pixels(style.get("width", ""), em, width, min(width, max(line, natural)))
        for key in ("margin-left", "margin-right", "padding-left", "padding-right"):
            size += pixels(style.get(key, ""), em, width)
        return max(1, size)

    def defer(self, child, x, y):
        """Отложить позиционирование до измерения содержащего блока."""
        target = self.contexts[0] if child.style.get("position") == "fixed" else self.contexts[-1]
        target.append((child, x, y))

    def positioned(self, task, x, y, width, height):
        child, static_x, static_y = task
        style = child.style
        fixed = style.get("position") == "fixed"
        if fixed:
            x = y = 0
            width, height = self.viewport
        em = style["font-size"]

        def side(key, ref):
            value = style.get(key, "auto")
            return None if value == "auto" else offset(value, em, ref)

        left, right = side("left", width), side("right", width)
        top, bottom = side("top", height), side("bottom", height)
        size = width
        if style.get("width", "auto") == "auto":
            if left is not None and right is not None:
                size = max(1, width - left - right)
            else:
                size = min(width, self.preferred(child, width))
        start = len(self.items)
        box = {}
        h = self.block(child, 0, 0, size, measured=box)
        dx = x + left if left is not None else static_x
        dy = y + top if top is not None else static_y
        if left is None and right is not None:
            dx = x + width - right - box["w"]
        if top is None and bottom is not None:
            dy = y + height - bottom - h
        if top is not None and bottom is not None and "height" not in style:
            box["h"] = max(0, height - top - bottom)
        items = self.items[start:]
        shift(items, dx, dy)
        if fixed:
            for item in items:
                item["fixed"] = True

    def clip_content(self, start, style, x, y, width, height):
        """Собрать область обрезки в собственных координатах для Qt Quick."""
        ox = style.get("overflow-x", "visible")
        oy = style.get("overflow-y", "visible")
        if ox == oy == "visible":
            return
        items = self.items[start:]
        if not items:
            return
        full_w = max(i["x"] + i["w"] - x for i in items)
        full_h = max(i["y"] + i["h"] - y for i in items)
        if full_w <= width and full_h <= height and all(
                i["x"] >= x and i["y"] >= y for i in items):
            return
        shift(items, -x, -y)
        self.items[start:] = [dict(kind="clip", x=x, y=y, w=width, h=height,
                                   fullWidth=full_w, fullHeight=full_h,
                                   scrollX=ox in ("auto", "scroll"),
                                   scrollY=oy in ("auto", "scroll"), children=items)]

    def block(self, node, x, y, width, slot=None, measured=None, floats=None):
        style = node.style
        cell = node.tag in ("td", "th")
        start = len(self.items)
        pos = style.get("position", "static")
        context = not self.contexts or pos != "static"
        if context:
            self.contexts.append([])
        if floats is None:
            floats = []

        def length(key, default=0):
            return pixels(style.get(key, ""), style["font-size"], width, default)

        def sides(key, default=0):
            return [length(key + "-" + s, default)
                    for s in ("top", "right", "bottom", "left")]

        mt, mr, mb, ml = (offset(style.get("margin-" + side, ""), style["font-size"], width)
                          for side in ("top", "right", "bottom", "left"))
        pt, pr, pb, pl = sides("padding", 6 if cell else 0)
        border = style.get("border", "1px solid #aeb8c2" if cell else "")
        parts = border.split()
        stroke = pixels(parts[0], 16, width, 1) if parts else 0
        if "none" in parts:
            stroke = 0
        edge = color(parts[-1], "black") if parts else "transparent"
        inset = pl + pr + 2 * stroke
        available = max(1, width - ml - mr - inset)
        border_box = style.get("box-sizing") == "border-box"
        def dimension(key, extra, default, reference):
            value = style.get(key, "")
            if key.endswith("height") and value.endswith("%"):
                if not self.height_stack or self.height_stack[-1] is None:
                    return default
                reference = self.height_stack[-1]
            size = pixels(value, style["font-size"], reference, -1)
            return default if size < 0 else max(0, size - (extra if border_box else 0))

        target = available if slot is not None else dimension("width", inset, available, width)
        inner = max(0, dimension("min-width", inset, 0, width),
                    min(target, dimension("max-width", inset, target, width)))
        if style.get("margin-left") == "auto":
            ml = (available - inner) / (2 if style.get("margin-right") == "auto" else 1)
        x += ml
        y += mt
        box = rectangle(x, y, inner + inset, 0,
                        color(style.get("background-color", "")), stroke, edge,
                        length("border-radius"))
        if slot is not None:
            slot.update(box)
            box = slot
        if measured is not None:
            measured.update(box)
            box = measured
        if cell or stroke or box["color"] != "transparent":
            self.items.append(box)
        content_start = len(self.items)
        left, top = x + pl + stroke, y + pt + stroke
        if node.marker and style.get("list-style-position") != "inside":
            fm, spec = typography(style)
            w = fm.horizontalAdvance(node.marker)
            self.items.append(dict(kind="text", text=node.marker, x=left-w-7,
                                   y=top, w=w, h=fm.height(), **spec))
        definite = dimension("height", pt + pb + 2 * stroke, None, self.viewport[1])
        self.height_stack.append(self.viewport[1] if node.tag == "#document" else definite)
        display = style.get("display")
        if display in ("flex", "inline-flex", "grid", "inline-grid"):
            container = Container(self, node, left, top, inner)
            bottom = container.flex() if display.endswith("flex") else container.grid()
        elif node.tag == "img":
            image = replace(node, style={**style, "position": "static", "float": "none"})
            bottom = self.flow(Element("#anonymous", style, children=[image]), left, top, inner, [])
        elif node.tag == "table":
            bottom = self.table(node, left, top, inner)
        else:
            bottom = self.flow(node, left, top, inner, floats)
        self.height_stack.pop()
        extra = pt + pb + 2 * stroke
        ref = self.viewport[1]
        height = dimension("height", extra, bottom - top, ref)
        height = max(0, dimension("min-height", extra, 0, ref),
                     min(height, dimension("max-height", extra, height, ref)))
        box["h"] = height + extra
        if context:
            tasks = self.contexts[-1]
            for task in tasks:
                self.positioned(task, x + stroke, y + stroke, inner + pl + pr, height + pt + pb)
            self.contexts.pop()
        for item in self.items[content_start:]:
            if "stick" in item and "stop" not in item:
                item["stop"] = max(item["anchor"], top + height - item["stickyHeight"])
        self.clip_content(content_start, style, x + stroke, y + stroke,
                          inner + pl + pr, height + pt + pb)
        fragment = self.items[start:]
        if pos == "relative":
            em = style["font-size"]
            dx = offset(style.get("left", ""), em, width) if style.get("left", "auto") != "auto" else -offset(style.get("right", ""), em, width)
            dy = offset(style.get("top", ""), em, ref) if style.get("top", "auto") != "auto" else -offset(style.get("bottom", ""), em, ref)
            shift(fragment, dx, dy)
        if pos == "sticky" and style.get("top", "auto") != "auto":
            for item in fragment:
                item.update(stick=length("top"), anchor=y, stickyHeight=box["h"])
        if pos != "static" or "opacity" in style:
            opacity = min(1, max(0, number(style.get("opacity", ""), 1)))
            layer = integer(style.get("z-index", ""), int(pos in ("absolute", "fixed", "sticky")))
            for item in fragment:
                item["layer"] = layer + item.get("layer", 0)
                item["alpha"] = opacity * item.get("alpha", 1)
        return y + box["h"] + mb

    def flow(self, node, left, top, width, floats):
        """Переносить текст и картинки с сохранением строчных стилей."""
        y, used, pending_space = top, 0, False
        line = []
        initial = len(floats)

        def flush(force=False):
            nonlocal y, used, pending_space
            align = node.style.get("text-align")
            origin, space, y = bounds(floats, left, y, width)
            offset = max(0, space - used) * {"center": .5, "right": 1}.get(align, 0)
            height = max((item["h"] for item in line), default=0)
            if force and not height:
                height = typography(node.style)[0].height()
            for item in line:
                item["x"] += origin + offset
                item["y"] = y + height - item["h"]
                fill = item.pop("fill", "transparent")
                if fill != "transparent":
                    self.items.append(rectangle(item["x"], item["y"], item["w"],
                                                item["h"], fill))
                self.items.append(item)
            y += height
            line.clear()
            used, pending_space = 0, False

        def place(item, space, wrap=True):
            nonlocal used, pending_space, y
            _, available, y = bounds(floats, left, y, width)
            gap = space if pending_space and line else 0
            if wrap and line and used + gap + item["w"] > available:
                flush()
                gap = 0
            if not line:
                _, _, y = bounds(floats, left, y, width, item["w"])
            item["x"] = used + gap
            used = item["x"] + item["w"]
            pending_space = False
            line.append(item)

        def floating(child, side):
            nonlocal y
            flush()
            size = max(1, min(width, self.preferred(child, width)))
            lo, free, y = bounds(floats, left, y, width, size)
            x = lo if side == "left" else lo + free - size
            if child.tag == "img":
                wrapped = Element("#anonymous", {"font-size": child.style["font-size"]},
                                  children=[replace(child, style={**child.style, "float": "none"})])
                wrapped.style.update({k: v for k, v in child.style.items() if k.startswith("margin-")})
                child = wrapped
            end = self.block(child, x, y, size, slot={})
            floats.append(FloatBox(side, x, y, x + size, end))

        def inline(child):
            nonlocal y, pending_space, used
            style = child.style
            display = style.get("display")
            if child.tag != "#text":
                if style.get("position") in ("absolute", "fixed"):
                    self.defer(child, left + used, y)
                    return
                clear = style.get("clear")
                if clear in ("left", "right", "both"):
                    flush()
                    y = max([y] + [f.bottom for f in floats if clear in (f.side, "both")])
                if style.get("float") in ("left", "right"):
                    floating(child, style["float"])
                    return
            if child.tag == "br":
                flush(True)
            elif child.tag == "#text":
                fm, spec = typography(style)
                pre = style.get("white-space") == "pre"
                words = child.text.split("\n") if pre else re.findall(r"\s+|\S+", child.text)
                fill = color(style.get("background-color", "")) if style is not node.style else "transparent"
                line_height = style.get("line-height", "normal")
                em = style["font-size"]
                leading = (number(line_height) * em if number(line_height) > 0
                           else pixels(line_height, em, em, fm.height()))
                for index, word in enumerate(words):
                    if pre and index:
                        flush(True)
                    if not pre and word.isspace():
                        pending_space = True
                    elif word:
                        place(dict(kind="text", text=word, w=fm.horizontalAdvance(word),
                                   h=max(fm.height(), leading), fill=fill, **spec),
                              fm.horizontalAdvance(" "), not pre)
            elif child.tag == "img":
                if child.text not in self.resources:
                    alt = child.attrs.get("alt", "Изображение")
                    if alt:
                        inline(Element("#text", style, text=alt))
                    return
                if display == "block":
                    flush()
                key, image = self.resources[child.text]
                w = pixels(style.get("width", child.attrs.get("width", "")),
                           style["font-size"], width, image.width())
                w = min(w, pixels(style.get("max-width", ""), style["font-size"], width, width))
                h = pixels(style.get("height", child.attrs.get("height", "")),
                           style["font-size"], width, w * image.height() / image.width())
                place(dict(kind="image", url=key, w=w, h=h), style["font-size"] / 3)
                if display == "block":
                    if style.get("margin-left") == style.get("margin-right") == "auto":
                        line[-1]["x"] += max(0, width - w) / 2
                        used = width
                    flush()
            elif display == "inline-block" and not child.children:
                w = pixels(style.get("width", ""), style["font-size"], width)
                h = pixels(style.get("height", ""), style["font-size"], width)
                if w and h:
                    place(rectangle(0, 0, w, h, color(style.get("background-color", "")),
                                    radius=pixels(style.get("border-radius", ""), 16, w)), 0)
            elif (style.get("position") == "sticky" or display in ("block", "flex", "grid", "inline-flex", "inline-grid")
                  or (child.tag in BLOCKS and display != "inline")):
                flush()
                if display in ("flex", "grid", "flow-root", "inline-flex", "inline-grid") or child.tag == "table":
                    lo, free, y = bounds(floats, left, y, width)
                    y = self.block(child, lo, y, free)
                else:
                    y = self.block(child, left, y, width, floats=floats)
            else:
                for sub in child.children:
                    inline(sub)

        if node.marker and node.style.get("list-style-position") == "inside":
            inline(Element("#text", node.style, text=node.marker + " "))
        for child in node.children:
            inline(child)
        flush()
        if initial < len(floats):
            y = max(y, max(f.bottom for f in floats[initial:]))
        return y

    def table(self, node, left, top, width):
        """Сначала измерить ячейки, затем выровнять строки и объединённые области."""
        rows = []
        for child in node.children:
            if child.tag == "tr":
                rows.append(child)
            elif child.tag in ("thead", "tbody", "tfoot"):
                rows.extend(row for row in child.children if row.tag == "tr")
            elif child.tag == "caption":
                top = self.block(child, left, top, width)

        def span(cell, key):
            value = cell.attrs.get(key, "")
            return max(1, min(256, int(value))) if re.fullmatch(r"[0-9]{1,4}", value) else 1

        cells = []
        occupied = {}
        columns = 1
        for r, row in enumerate(rows):
            col = 0
            for cell in row.children:
                if cell.tag not in ("th", "td"):
                    continue
                count = span(cell, "colspan")
                end = min(len(rows), r + span(cell, "rowspan"))
                while any(occupied.get(c, 0) > r for c in range(col, col + count)):
                    col += 1
                for c in range(col, col + count):
                    occupied[c] = end
                cells.append((cell, r, end, col, count))
                col += count
                columns = max(columns, col)

        unit = width / columns
        heights = [0] * len(rows)
        measured = []
        for cell, r, end, col, count in cells:
            start = len(self.items)
            height = self.block(cell, left + col * unit, 0, unit * count)
            measured.append((start, len(self.items), r, end, height))
            if end == r + 1:
                heights[r] = max(heights[r], height)
        for _, _, r, end, height in measured:
            heights[end - 1] += max(0, height - sum(heights[r:end]))
        offsets = [top]
        for height in heights:
            offsets.append(offsets[-1] + height)
        backgrounds = []
        for r, row in enumerate(rows):
            fill = color(row.style.get("background-color", ""))
            if fill != "transparent":
                backgrounds.append(rectangle(left, offsets[r], width, heights[r], fill))
        for start, stop, r, end, _ in measured:
            shift(self.items[start:stop], 0, offsets[r])
            self.items[start]["h"] = offsets[end] - offsets[r]
        if measured:
            index = measured[0][0]
            self.items[index:index] = backgrounds
        return offsets[-1]
