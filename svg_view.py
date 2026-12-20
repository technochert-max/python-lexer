"""Отрисовка статических встроенных SVG средствами PyQt6."""

import re
from html import escape

from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtSvg import QSvgRenderer

from css_styles import author_style


_TAGS = {tag.lower(): tag for tag in (
    "svg g defs marker path rect line polyline polygon circle ellipse text tspan "
    "linearGradient radialGradient stop clipPath mask symbol use title desc"
).split()}
_PRESENTATION = set((
    "fill fill-opacity fill-rule stroke stroke-opacity stroke-width stroke-linecap "
    "stroke-linejoin stroke-dasharray stroke-dashoffset color opacity font-family "
    "font-size font-weight font-style text-anchor letter-spacing marker-start "
    "marker-mid marker-end display visibility dominant-baseline clip-path"
).split())
_ATTRIBUTES = _PRESENTATION | set((
    "id x y x1 y1 x2 y2 dx dy d cx cy r rx ry fx fy width height viewBox "
    "points transform preserveAspectRatio markerWidth markerHeight markerUnits "
    "refX refY orient offset stop-color stop-opacity gradientUnits gradientTransform "
    "href xlink:href"
).split())


def _serialize(path, rules):
    """Перенести свойства из CSS в атрибуты SVG, сохранив регистр viewBox."""
    node = path[-1]
    if node.kind == "text":
        return escape(node.text or "", quote=False)
    tag = _TAGS.get(node.name)
    if not tag:
        return ""
    attrs = {k: v for k, v in node.attributes.items() if k in _ATTRIBUTES and v}
    attrs.update({k: v for k, v in author_style(path, rules).items()
                  if k in _PRESENTATION})
    if tag == "svg":
        attrs["xmlns"] = "http://www.w3.org/2000/svg"
        attrs["xmlns:xlink"] = "http://www.w3.org/1999/xlink"
    pairs = []
    for key, value in attrs.items():
        if key.endswith("href") and not value.startswith("#"):
            continue
        if "url(" in value.lower() and not re.fullmatch(r"url\(#[\w.:-]+\)", value):
            continue
        pairs.append(f' {key}="{escape(value)}"')
    children = "".join(_serialize(path + (c,), rules) for c in node.children)
    return f"<{tag}{''.join(pairs)}>{children}</{tag}>"


def render_svg(path, rules):
    """Сформировать прозрачное изображение с ограничением размера буфера."""
    source = _serialize(path, rules)
    renderer = QSvgRenderer(QByteArray(source.encode("utf-8")))
    if not renderer.isValid():
        return QImage()
    size = renderer.defaultSize()
    if size.isEmpty():
        size = renderer.viewBoxF().size().toSize()
    if size.isEmpty():
        return QImage()
    size.scale(min(4096, size.width()), min(4096, size.height()),
               Qt.AspectRatioMode.KeepAspectRatio)
    image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    if image.isNull():
        return image
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        renderer.render(painter)
    finally:
        painter.end()
    return image
