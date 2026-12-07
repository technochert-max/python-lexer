"""Подготовка безопасной разметки HTML для текстового окна браузера."""

from html import escape
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from PyQt6.QtGui import QImage

from html_parser import Node


_IGNORED_ELEMENTS = {"head", "script", "style", "template"}
_ALLOWED_ELEMENTS = {
    "p", "div", "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "li", "table", "thead", "tbody", "tfoot",
    "tr", "td", "th", "br", "hr", "blockquote", "pre",
    "code", "b", "strong", "i", "em", "u", "s", "sup", "sub",
}
_CELL_ATTRIBUTES = {"colspan", "rowspan"}
_MAX_IMAGE_BYTES = 8 * 1024 * 1024


def _page_url(page_path: str) -> str:
    """Вернуть URL HTML-файла для разрешения относительных адресов."""
    return Path(page_path).resolve().as_uri()


def _load_image(url: str) -> QImage:
    """Загрузить изображение стандартными средствами Python и Qt."""
    request = Request(url, headers={"User-Agent": "PythonLexerBrowser/1.0"})
    with urlopen(request, timeout=5) as response:
        data = response.read(_MAX_IMAGE_BYTES + 1)
    if len(data) > _MAX_IMAGE_BYTES:
        return QImage()
    return QImage.fromData(data)


def prepare_html_view(root: Node, page_path: str):
    """Преобразовать дерево HTML в разметку с текстом, списками, таблицами и картинками.

    Стили и сценарии страницы не переносятся. Изображения загружаются отдельно,
    а в документ добавляются как ресурсы Qt.
    """
    base_url = _page_url(page_path)
    images = {}
    next_image_id = 0

    def render(node: Node) -> str:
        nonlocal next_image_id

        if node.kind == "text":
            return escape(node.text or "", quote=False)
        if node.kind != "element":
            return "".join(render(child) for child in node.children)

        name = (node.name or "").lower()
        if name in _IGNORED_ELEMENTS:
            return ""
        attributes = {key.lower(): value for key, value in node.attributes.items()}

        if name == "img":
            source = attributes.get("src")
            alt = escape(attributes.get("alt") or "Изображение", quote=False)
            if not source:
                return alt
            image_url = urljoin(base_url, source)
            try:
                image = _load_image(image_url)
            except Exception:
                image = QImage()
            if image.isNull():
                return alt
            resource_url = f"browser-image://local/{next_image_id}"
            next_image_id += 1
            images[resource_url] = image
            return f'<img src="{resource_url}">'

        if name not in _ALLOWED_ELEMENTS:
            return "".join(render(child) for child in node.children)

        safe_attributes = ""
        if name in {"td", "th"}:
            for attribute in _CELL_ATTRIBUTES:
                value = attributes.get(attribute)
                if value and value.isdigit():
                    safe_attributes += f' {attribute}="{value}"'
        if name == "table":
            safe_attributes = ' border="1" cellpadding="5" cellspacing="0"'

        content = "".join(render(child) for child in node.children)
        if name in {"br", "hr"}:
            return f"<{name}>"
        return f"<{name}{safe_attributes}>{content}</{name}>"

    body = "".join(render(child) for child in root.children)
    return f"<html><body>{body}</body></html>", images
