"""Выбор и наследование стилей для дерева HTML."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from css_values import Variables, media_matches
from css_parser import parse_css, parse_declarations


INHERITED = {"color", "font-family", "font-size", "font-weight", "font-style",
             "text-decoration", "text-align", "white-space", "list-style-type", "list-style-position", "line-height"}
DEFAULTS = {
    "body": {"margin": "8px"},
    "p": {"margin": "8px 0"},
    "blockquote": {"margin": "12px 32px"},
    "pre": {"white-space": "pre", "font-family": "monospace"},
    "code": {"font-family": "monospace"},
    "hr": {"height": "1px", "background-color": "#aaaaaa", "margin": "8px 0"},
    "ol": {"list-style-type": "decimal", "padding-left": "32px"},
    "ul": {"list-style-type": "disc", "padding-left": "32px"},
    "th": {"font-weight": "bold", "text-align": "center"},
    "u": {"text-decoration": "underline"},
    "s": {"text-decoration": "line-through"},
}
for index, size in enumerate((32, 24, 20, 18, 16, 14), 1):
    DEFAULTS[f"h{index}"] = {"font-size": f"{size}px", "font-weight": "bold",
                            "margin": "12px 0"}
for tag in ("b", "strong"):
    DEFAULTS[tag] = {"font-weight": "bold"}
for tag in ("em", "i"):
    DEFAULTS[tag] = {"font-style": "italic"}


def attributes(node):
    return {key.lower(): value or "" for key, value in node.attributes.items()}


def load_rules(root, path, width=900, height=650):
    """Собрать стили по порядку документа. Тип локальной ссылки задаёт rel."""
    rules = []
    pending = [root]
    while pending:
        node = pending.pop()
        if node.name in ("script", "template"):
            continue
        media = attributes(node).get("media", "").strip() if node.name in ("link", "style") else ""
        conditions = (media,) if media else ()
        if node.name == "style":
            rules.extend(parse_css("".join(c.text or "" for c in node.children), conditions))
        elif node.name == "link":
            attrs = attributes(node)
            if "stylesheet" not in attrs.get("rel", "").lower().split():
                continue
            try:
                url = urlsplit(attrs.get("href", "").strip())
                if url.scheme or url.netloc or "\\" in url.path:
                    continue
                file = Path(unquote(url.path))
                if file.drive or file.root or not file.name:
                    continue
                # Браузер может сохранить ответ с CSS как load.php или без суффикса.
                local_file = Path(path).parent / file
                if not local_file.is_file():
                    continue
                css = local_file.read_text(encoding="utf-8-sig", errors="replace")
            except (OSError, ValueError):
                continue
            rules.extend(parse_css(css, conditions))
        else:
            pending.extend(reversed(node.children))
    return RuleIndex(rules, width, height)


class RuleIndex:
    """Отобрать кандидатов по последней части селектора до проверки предков."""

    def __init__(self, rules, width=900, height=650):
        self.rules = rules
        self.queries = tuple(dict.fromkeys(q for rule in rules for q in rule.media))
        self.active = self.conditions(width, height)
        self.groups = {}
        for order, rule in enumerate(rules):
            if not self.active.issuperset(rule.media):
                continue
            for selector in rule.selectors:
                key = next((p for p in reversed(selector.parts[-1]) if p[0] != "attr"), ("tag", "*"))
                self.groups.setdefault(key, {})[order] = rule

    def conditions(self, width, height):
        return frozenset(q for q in self.queries if media_matches(q, width, height))

    def candidates(self, node):
        attrs = attributes(node)
        keys = [("tag", "*"), ("tag", node.name), ("id", attrs.get("id"))]
        if node.name == "html":
            keys.append(("root", ""))
        keys.extend(("class", c) for c in attrs.get("class", "").split())
        found = {}
        for key in keys:
            found.update(self.groups.get(key, {}))
        return (found[i] for i in sorted(found))


def _matches(part, node):
    attrs = attributes(node)
    for kind, value in part:
        if kind == "attr":
            key, op, expected = value
            if key not in attrs:
                return False
            if op == "=" and attrs[key] != expected:
                return False
            if op == "~=" and expected not in attrs[key].split():
                return False
        if kind == "root" and node.name != "html":
            return False
        if kind == "tag" and value not in ("*", node.name):
            return False
        if kind == "id" and attrs.get("id") != value:
            return False
        if kind == "class" and value not in attrs.get("class", "").split():
            return False
    return True


def matches(selector, path):
    """Сопоставить цепочку с путём от корневого элемента до текущего."""
    if not _matches(selector.parts[-1], path[-1]):
        return False
    positions = {len(path) - 1}
    for i in reversed(range(len(selector.relations))):
        if selector.relations[i] == ">":
            candidates = {p - 1 for p in positions if p}
        else:
            candidates = range(max(positions))
        positions = {p for p in candidates if _matches(selector.parts[i], path[p])}
        if not positions:
            return False
    return True


def pixels(value, em, reference, default=0):
    """Перевести длину в пиксели относительно шрифта или контейнера."""
    match = re.fullmatch(r"([+-]?(?:\d*\.)?\d+)(px|pt|em|rem|%)?", value.lower())
    if not match:
        return default
    factor = {"pt": 96 / 72, "em": em, "rem": 16, "%": reference / 100}
    return max(0, min(100000, float(match[1]) * factor.get(match[2], 1)))


def _expand(name, value):
    if name == "list-style":
        yield "list-style-type", "disc"
        yield "list-style-position", "outside"
        for part in value.split():
            if part in ("inside", "outside"):
                yield "list-style-position", part
            elif not part.startswith("url("):
                yield "list-style-type", part
    elif name == "overflow":
        parts = value.split()
        if parts:
            yield "overflow-x", parts[0]
            yield "overflow-y", parts[-1]
    elif name == "inset":
        for key, length in _expand("margin", value):
            yield key[7:], length
    elif name in ("gap", "grid-gap"):
        parts = value.split()
        if parts:
            yield "row-gap", parts[0]
            yield "column-gap", parts[-1]
    elif name == "flex-flow":
        for part in value.split():
            yield ("flex-wrap" if part in ("wrap", "nowrap", "wrap-reverse") else "flex-direction"), part
    elif name == "flex":
        parts = {"none": "0 0 auto", "auto": "1 1 auto", "initial": "0 1 auto"}.get(value, value).split()
        nums = [p for p in parts if re.fullmatch(r"[0-9.]+", p)]
        yield "flex-grow", nums[0] if nums else "1"
        yield "flex-shrink", nums[1] if len(nums) > 1 else "1"
        yield "flex-basis", parts[-1] if parts and (len(parts) == 3 or parts[-1] not in nums) else "0%"
    elif name in ("padding", "margin"):
        items = value.split()
        if 1 <= len(items) <= 4:
            top = items[0]
            right = items[1] if len(items) > 1 else top
            bottom = items[2] if len(items) > 2 else top
            left = items[3] if len(items) > 3 else right
            for side, length in zip(("top", "right", "bottom", "left"),
                                    (top, right, bottom, left)):
                yield f"{name}-{side}", length
    else:
        yield ("background-color" if name == "background" else name), value


def compute_style(path, parent, rules):
    """Применить каскад с учётом важности, источника и специфичности."""
    node = path[-1]
    result = {k: v for k, v in parent.items() if k in INHERITED}
    for key, value in DEFAULTS.get(node.name, {}).items():
        result.update(_expand(key, value))
    for name, value in author_style(path, rules, parent).items():
        result[name] = parent.get(name, "") if value == "inherit" else value
    parent_size = parent.get("font-size", 16)
    size = result.get("font-size", parent_size)
    if isinstance(size, str):
        size = pixels(size, parent_size, parent_size, parent_size)
    result["font-size"] = max(1, min(512, round(size)))
    return result


def author_style(path, rules, parent=None):
    """Получить объявленные свойства без стандартных стилей HTML."""
    node = path[-1]
    result = {}
    cascade = []
    candidates = rules.candidates(node) if isinstance(rules, RuleIndex) else rules
    for rule in candidates:
        best = max((s.specificity for s in rule.selectors if matches(s, path)),
                   default=None)
        if best is not None:
            cascade.extend(((d.important, 0, *best), d) for d in rule.declarations)
    inline = attributes(node).get("style", "")
    if inline:
        cascade.extend(((d.important, 1), d) for d in parse_declarations(inline))
    cascade.sort(key=lambda pair: pair[0])

    inherited = (parent or {}).get("_vars", {})
    local = {d.name: d.value for _, d in cascade if d.name.startswith("--")}
    variables = Variables(inherited, local)
    if parent is not None:
        result["_vars"] = inherited if not local else {
            **inherited, **{k: variables.get(k) for k in local}
        }
    for _, decl in cascade:
        if decl.name.startswith("--"):
            continue
        value = variables.resolve(decl.value)
        if value:
            result.update(_expand(decl.name, value.strip()))
    return result
