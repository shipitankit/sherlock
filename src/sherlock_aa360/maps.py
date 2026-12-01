"""Standalone, measured Pillow maps; no export-model or generator dependencies."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from itertools import islice
import os
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFont


PAGE_WIDTH = 1500
MAX_PAGE_HEIGHT = 1850
CANVAS_BOUNDS = (0, 0, PAGE_WIDTH, MAX_PAGE_HEIGHT)
MIN_FONT_SIZE = 26
MIN_BODY_FONT_SIZE = 30
MIN_TITLE_FONT_SIZE = 40
TITLE_FONT_SIZE = 44
CARD_TITLE_FONT_SIZE = 32
BODY_FONT_SIZE = 30
LABEL_FONT_SIZE = 26
MAX_WORKFLOW_ITEMS = 5
MAX_ARCHITECTURE_TARGETS = 3

_MARGIN = 48
_PAD = 22
_GAP = 10
_WORKFLOW_GAP = 52
_TARGET_X = 166
_BUS_X = 102
_INK = "#20334D"
_MUTED = "#4D5C6C"
_BLUE = "#255BA6"
_GREEN = "#227346"
_TEAL = "#087C80"
_RED = "#A32232"
_BACKGROUND = "#F5F7FB"


@dataclass(frozen=True)
class MapItem:
    key: str
    title: str
    detail: str
    application: str = "Automation Anywhere 360"
    metadata: str = ""
    kind: str = "stage"


@dataclass(frozen=True)
class MapLink:
    source: str
    target: str
    label: str


@dataclass
class MapPage:
    image: BytesIO
    caption: str
    item_keys: tuple[str, ...]
    link_indexes: tuple[int, ...]
    minimum_font_size: int
    width: int
    height: int


@lru_cache(maxsize=16)
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    windows = Path(os.environ.get("WINDIR", r"C:\Windows")).joinpath("Fonts")
    root = Path(os.path.abspath(os.sep))
    names = (
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        "arialbd.ttf" if bold else "arial.ttf",
        "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf",
        str(windows.joinpath("arialbd.ttf" if bold else "arial.ttf")),
        str(root.joinpath("usr", "share", "fonts", "truetype", "dejavu",
                          "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")),
        str(root.joinpath("usr", "share", "fonts", "truetype", "liberation2",
                          "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf")),
        str(root.joinpath("System", "Library", "Fonts", "Supplemental",
                          "Arial Bold.ttf" if bold else "Arial.ttf")),
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    raise RuntimeError("Map rendering requires a scalable Arial, DejaVu Sans, or Liberation Sans font.")


def _text_width(text: str, font: ImageFont.FreeTypeFont) -> float:
    left, _, right, _ = font.getbbox(text)
    return max(float(right - left), font.getlength(text))


def _prefix_length(text: str, start: int, font: ImageFont.FreeTypeFont, width: int) -> int:
    """Find a fitting prefix without measuring a potentially enormous suffix."""
    remaining = len(text) - start
    low, high = 0, min(16, remaining)
    while _text_width(text[start:start + high], font) <= width:
        low = high
        if high == remaining:
            return high
        high = min(high * 2, remaining)
    while low + 1 < high:
        mid = (low + high) // 2
        if _text_width(text[start:start + mid], font) <= width:
            low = mid
        else:
            high = mid
    if not low:
        raise ValueError("A single glyph is wider than the available text area.")
    return low


def _wrap(text: str, font: ImageFont.FreeTypeFont, width: int, *,
          max_lines: int | None = None) -> tuple[str, ...]:
    """Wrap by measured ink/advance, splitting even an unbroken repository path."""
    if width <= 0:
        raise ValueError("Text width must be positive.")
    def wrapped() -> Iterator[str]:
        for paragraph in text.splitlines() or [""]:
            current = ""
            for word in paragraph.split():
                # Bound even the speculative word measurement for limited details.
                prefix = _prefix_length(word, 0, font, width)
                if prefix == len(word):
                    candidate = f"{current} {word}" if current else word
                    if _text_width(candidate, font) <= width:
                        current = candidate
                        continue
                if current:
                    yield current
                    current = ""
                start = 0
                while start < len(word):
                    count = prefix if start == 0 else _prefix_length(word, start, font, width)
                    chunk = word[start:start + count]
                    start += count
                    if start < len(word):
                        yield chunk
                    else:
                        current = chunk
            yield current

    return tuple(wrapped() if max_lines is None else islice(wrapped(), max_lines))


def _limited(lines: tuple[str, ...], font: ImageFont.FreeTypeFont,
             width: int, limit: int) -> tuple[str, ...]:
    if len(lines) <= limit:
        return lines
    last = lines[limit - 1].rstrip()
    while last and _text_width(last + "…", font) > width:
        last = last[:-1]
    return (*lines[:limit - 1], last + "…")


@dataclass(frozen=True)
class _Text:
    lines: tuple[str, ...]
    size: int
    bold: bool
    color: str

    @property
    def line_height(self) -> int:
        font = _font(self.size, self.bold)
        ascent, descent = font.getmetrics()
        ink_height = max(
            (font.getbbox(line)[3] - font.getbbox(line)[1] for line in self.lines),
            default=0,
        )
        return max(ascent + descent, ink_height) + 6

    @property
    def height(self) -> int:
        return len(self.lines) * self.line_height


def _text(value: str, width: int, *, size: int = LABEL_FONT_SIZE,
          bold: bool = False, color: str = _INK, limit: int | None = None) -> _Text:
    font = _font(size, bold)
    # One extra line distinguishes exact fits from omitted evidence.
    lines = _wrap(value, font, width, max_lines=None if limit is None else limit + 1)
    if limit is not None:
        lines = _limited(lines, font, width, limit)
    return _Text(lines, size, bold, color)


def _stack_height(blocks: tuple[_Text, ...]) -> int:
    return sum(block.height for block in blocks) + _GAP * max(0, len(blocks) - 1)


def _draw_text(draw: ImageDraw.ImageDraw, x: int, y: int, block: _Text) -> None:
    font = _font(block.size, block.bold)
    for line in block.lines:
        left, top, _, _ = font.getbbox(line, anchor="lt")
        draw.text((x - left, y - top), line, font=font, fill=block.color, anchor="lt")
        y += block.line_height


def _draw_stack(draw: ImageDraw.ImageDraw, x: int, y: int,
                blocks: tuple[_Text, ...]) -> None:
    for block in blocks:
        _draw_text(draw, x, y, block)
        y += block.height + _GAP


def _role(item: MapItem) -> tuple[str, str, str]:
    if item.kind.casefold() == "entry":
        return "Entry bot", _GREEN, "#EDF7F0"
    if item.kind.casefold() == "shared":
        return "Shared subtask", _TEAL, "#EAF7F7"
    return "Subtask", _BLUE, "#EDF3FC"


def _application_color(application: str) -> str:
    value = application.casefold()
    for terms, color in (
        (("sql", "database"), "#674EA7"),
        (("excel", "workbook"), _GREEN),
        (("file", "drive"), "#548235"),
        (("email", "outlook"), "#2F75B5"),
        (("asis",), "#A6520A"),
    ):
        if any(term in value for term in terms):
            return color
    return _BLUE


@dataclass(frozen=True)
class _Card:
    item: MapItem
    width: int
    blocks: tuple[_Text, ...]
    color: str
    fill: str

    @property
    def height(self) -> int:
        return 2 * _PAD + _stack_height(self.blocks)


def _card(item: MapItem, width: int, *, heading: str,
          architecture: bool = False, exception: bool = False) -> _Card:
    text_width = width - 2 * _PAD
    role, color, fill = _role(item) if architecture else ("", _BLUE, "#FFFFFF")
    if not architecture:
        color = _application_color(item.application)
    if exception:
        color, fill = _RED, "#FFF1F2"
    blocks: list[_Text] = []
    if architecture:
        blocks.append(_text(f"{heading} | {role} | ID: {item.key}", text_width,
                            bold=True, color=color))
        name = item.title
    else:
        name = f"{heading} | {item.title}"
    blocks.append(_text(name, text_width, size=CARD_TITLE_FONT_SIZE, bold=True, color=color))
    if item.detail.strip():
        responsibility = f"Purpose: {item.detail}" if architecture else item.detail
        blocks.append(_text(responsibility, text_width, size=BODY_FONT_SIZE, limit=3))
    blocks.append(_text(f"Applications: {item.application}", text_width, color=_MUTED))
    if item.metadata.strip():
        prefix = "Metadata" if architecture else "Evidence"
        blocks.append(_text(f"{prefix}: {item.metadata}", text_width, color=_MUTED))
    return _Card(item, width, tuple(blocks), color, fill)


def _draw_card(draw: ImageDraw.ImageDraw, x: int, y: int, card: _Card) -> None:
    draw.rounded_rectangle((x, y, x + card.width, y + card.height),
                           radius=18, fill=card.fill, outline=card.color, width=3)
    _draw_stack(draw, x + _PAD, y + _PAD, card.blocks)


@dataclass(frozen=True)
class _Frame:
    header: tuple[_Text, ...]
    footer: tuple[_Text, ...]

    @property
    def top(self) -> int:
        return _MARGIN + _stack_height(self.header) + 24

    @property
    def footer_height(self) -> int:
        return _stack_height(self.footer) + 2 * _MARGIN

    @property
    def capacity(self) -> int:
        return MAX_PAGE_HEIGHT - self.top - self.footer_height


def _frame(title: str, scope: str, subtitle: str, footer: tuple[str, ...], *,
           exception: bool = False) -> _Frame:
    width = PAGE_WIDTH - 2 * _MARGIN
    header = [
        _text(title, width, size=TITLE_FONT_SIZE, bold=True, color=_RED if exception else _INK),
        _text(scope, width, size=BODY_FONT_SIZE, bold=True, color=_RED if exception else _BLUE),
    ]
    if subtitle.strip():
        header.append(_text(subtitle, width, size=BODY_FONT_SIZE, color=_MUTED))
    frame = _Frame(tuple(header), tuple(_text(line, width, color=_MUTED) for line in footer))
    if frame.capacity <= 0:
        raise ValueError("The repeated map title, scope, and legend exceed the page height.")
    return frame


def _planning_scope(scope: str, maximum_sheets: int) -> str:
    # Reserve pagination text too: its wrapping must not surprise the renderer.
    font = _font(BODY_FONT_SIZE, True)
    widest_digit = max("0123456789", key=lambda digit: _text_width(digit, font))
    count = widest_digit * len(str(max(1, maximum_sheets)))
    return f"{scope} | Sheet {count} of {count}"


def _finish(frame: _Frame, body_height: int, caption: str, keys: tuple[str, ...],
            links: tuple[int, ...], paint: Callable[[ImageDraw.ImageDraw, int], None]) -> MapPage:
    # Kept separate from drawing so every caller uses the same measured bounds.
    height = frame.top + body_height + frame.footer_height
    if height > MAX_PAGE_HEIGHT:
        raise ValueError("Map content exceeds the fixed page bounds; pagination is required.")
    image = Image.new("RGB", (PAGE_WIDTH, height), _BACKGROUND)
    draw = ImageDraw.Draw(image)
    _draw_stack(draw, _MARGIN, _MARGIN, frame.header)
    paint(draw, frame.top)
    footer_y = frame.top + body_height + _MARGIN
    draw.line((_MARGIN, footer_y - 20, PAGE_WIDTH - _MARGIN, footer_y - 20),
              fill="#CCD5E0", width=2)
    _draw_stack(draw, _MARGIN, footer_y, frame.footer)
    stream = BytesIO()
    image.save(stream, format="PNG", dpi=(PAGE_WIDTH / 7, PAGE_WIDTH / 7))
    stream.seek(0)
    sizes = [block.size for block in (*frame.header, *frame.footer)]
    return MapPage(stream, caption, keys, links, min(sizes), PAGE_WIDTH, height)


def _validate_items(items: list[MapItem]) -> dict[str, MapItem]:
    indexed: dict[str, MapItem] = {}
    for item in items:
        if item.key in indexed:
            raise ValueError(f"Duplicate map item key: {item.key!r}")
        indexed[item.key] = item
    return indexed


def _pack_cards(cards: list[_Card], capacity: int, maximum: int, gap: int) -> list[list[_Card]]:
    sheets: list[list[_Card]] = []
    current: list[_Card] = []
    used = 0
    for card in cards:
        if card.height > capacity:
            raise ValueError(
                f"Map item {card.item.key!r} cannot fit at the minimum font size. "
                "Its full title, applications, or metadata exceed a single page."
            )
        extra = card.height + (gap if current else 0)
        if current and (len(current) == maximum or used + extra > capacity):
            sheets.append(current)
            current, used = [], 0
        used += card.height + (gap if current else 0)
        current.append(card)
    if current:
        sheets.append(current)
    return sheets


def _arrow(draw: ImageDraw.ImageDraw, start: tuple[int, int], end: tuple[int, int], *,
           dashed: bool = False, color: str = _BLUE) -> None:
    x1, y1 = start
    x2, y2 = end
    if x1 != x2 and y1 != y2:
        raise ValueError("Map arrows must be orthogonal.")
    if x2 < x1 or y2 < y1:
        raise ValueError("Map arrows must point down or right.")
    if dashed:
        length = x2 - x1 if y1 == y2 else y2 - y1
        for offset in range(0, max(0, length - 14), 22):
            stop = min(offset + 13, length - 14)
            points = ((x1 + offset, y1), (x1 + stop, y1)) if y1 == y2 else (
                (x1, y1 + offset), (x1, y1 + stop))
            draw.line(points, fill=color, width=4)
    else:
        draw.line((start, end), fill=color, width=4)
    if x1 == x2:
        head = ((x2, y2), (x2 - 9, y2 - 14), (x2 + 9, y2 - 14))
    else:
        head = ((x2, y2), (x2 - 14, y2 - 9), (x2 - 14, y2 + 9))
    draw.polygon(head, fill=color)


def workflow_map_pages(
    title: str,
    subtitle: str,
    items: list[MapItem],
    *,
    exception_items: list[MapItem] | None = None,
) -> list[MapPage]:
    """Render ordered normal-path sheets and separate, unconnected Catch sheets.

    Only detail is abbreviated (three measured body lines). Titles, applications,
    and metadata are retained in full. An individually unpageable card or header
    raises ValueError rather than clipping, shrinking, or silently losing evidence.
    """
    exceptions = exception_items if exception_items is not None else []
    _validate_items([*items, *exceptions])
    token = uuid4().hex[:12]
    pages: list[MapPage] = []
    width = PAGE_WIDTH - 2 * _MARGIN
    for exception, selected in ((False, items), (True, exceptions)):
        if exception and not selected:
            continue
        scope = "Exception path / Catch" if exception else "Normal-path workflow"
        note = (
            "Catch actions are separate evidence, not an automatic next stage. No normal-path arrows."
            if exception else
            "Arrows: next source stage, not unconditional runtime flow. Stage color follows its application label."
        )
        footer = (note, f"Map {token} | {scope}")
        frame = _frame(title, scope, subtitle, footer, exception=exception)
        if not selected:
            message = _text("No normal-path actions included", width,
                            size=BODY_FONT_SIZE, bold=True)
            caption = f"{title} | {scope} | No normal-path actions included | Map {token}"
            pages.append(_finish(
                frame, message.height, caption, (), (),
                lambda draw, y, message=message: _draw_text(draw, _MARGIN, y, message),
            ))
            continue
        cards = [
            _card(item, width, heading=f"{'Catch item' if exception else 'Stage'} {index}",
                  exception=exception)
            for index, item in enumerate(selected, 1)
        ]
        frame = _frame(title, _planning_scope(scope, len(cards)), subtitle, footer,
                       exception=exception)
        # Reserve two boundary labels and their padding on every sheet.
        boundary = _text("Workflow continues", width, size=BODY_FONT_SIZE, bold=True)
        reserve = 2 * (boundary.height + 16)
        groups = _pack_cards(cards, frame.capacity - reserve, MAX_WORKFLOW_ITEMS,
                             24 if exception else _WORKFLOW_GAP)
        for index, group in enumerate(groups):
            number = index + 1
            sheet_text = f"{scope} | Sheet {number} of {len(groups)}"
            page_frame = _frame(title, sheet_text, subtitle, footer, exception=exception)
            leading = (
                "Catch evidence begins" if index == 0 else "Catch evidence continues"
            ) if exception else ("Workflow begins" if index == 0 else "Workflow continues")
            trailing = (
                "Catch evidence continues" if number < len(groups) else "Catch evidence ends"
            ) if exception else (
                "Workflow continues" if number < len(groups) else "Workflow ends"
            )
            first = _text(leading, width, size=BODY_FONT_SIZE, bold=True,
                          color=_RED if exception else _BLUE)
            last = _text(trailing, width, size=BODY_FONT_SIZE, bold=True,
                         color=_RED if exception else _BLUE)
            gap = 24 if exception else _WORKFLOW_GAP
            body_height = (first.height + 16 + sum(card.height for card in group)
                           + gap * (len(group) - 1) + 16 + last.height)

            def paint(draw: ImageDraw.ImageDraw, y: int, group: list[_Card] = group,
                      first: _Text = first, last: _Text = last, gap: int = gap,
                      exception: bool = exception) -> None:
                _draw_text(draw, _MARGIN, y, first)
                y += first.height + 16
                for position, card in enumerate(group):
                    _draw_card(draw, _MARGIN, y, card)
                    y += card.height
                    if position < len(group) - 1:
                        if not exception:
                            _arrow(draw, (PAGE_WIDTH // 2, y + 8),
                                   (PAGE_WIDTH // 2, y + gap - 8))
                        y += gap
                _draw_text(draw, _MARGIN, y + 16, last)

            caption = f"{title} | {sheet_text} | Map {token}"
            pages.append(_finish(page_frame, body_height, caption,
                                 tuple(card.item.key for card in group), (), paint))
    return pages


@dataclass(frozen=True)
class _Target:
    card: _Card
    label: _Text
    link_index: int
    dependency: bool

    @property
    def height(self) -> int:
        return self.label.height + 12 + self.card.height


def _pack_targets(targets: list[_Target], capacity: int) -> list[list[_Target]]:
    sheets: list[list[_Target]] = []
    current: list[_Target] = []
    used = 0
    for target in targets:
        if target.height > capacity:
            raise ValueError(
                f"Architecture link {target.link_index} cannot fit with its full caller and target "
                "at the minimum font size."
            )
        extra = target.height + (24 if current else 0)
        if current and (len(current) == MAX_ARCHITECTURE_TARGETS or used + extra > capacity):
            sheets.append(current)
            current, used = [], 0
        used += target.height + (24 if current else 0)
        current.append(target)
    if current:
        sheets.append(current)
    return sheets


def architecture_map_pages(
    title: str,
    items: list[MapItem],
    links: list[MapLink],
) -> list[MapPage]:
    """Render bounded caller neighborhoods, not a global execution-order graph.

    Link indexes refer to the original input list, including duplicate/self links.
    Repeated nodes retain their supplied key and metadata; cycles never recurse.
    Unknown endpoints and duplicate item keys raise ValueError.
    """
    indexed = _validate_items(items)
    outgoing: dict[str, list[tuple[int, MapLink]]] = defaultdict(list)
    targets: set[str] = set()
    for index, link in enumerate(links):
        if link.source not in indexed or link.target not in indexed:
            raise ValueError(f"Architecture link {index} has an unknown endpoint: {link!r}")
        outgoing[link.source].append((index, link))
        targets.add(link.target)
    token = uuid4().hex[:12]
    pages: list[MapPage] = []
    width = PAGE_WIDTH - 2 * _MARGIN
    target_width = PAGE_WIDTH - _MARGIN - _TARGET_X
    footer = (
        "Legend: Entry bot = green; Shared subtask = teal; Subtask = blue.",
        "Shared caller bus; branches: Calls = solid; Depends on = dashed. Arrows point to targets.",
        f"Map {token} | Architecture links are not execution order.",
    )
    scope = "Architecture atlas | Caller neighborhood"
    for source in items:
        if source.key not in outgoing:
            continue
        frame = _frame(title, _planning_scope(scope, len(outgoing[source.key])), "", footer)
        caller = _card(source, width, heading="Source (caller)", architecture=True)
        relationships = [
            _Target(
                _card(indexed[link.target], target_width, heading="Target reference", architecture=True),
                _text(f"{link.label or 'Included relationship'} | caller to target",
                      target_width, bold=True, color=_BLUE),
                index,
                "depend" in link.label.casefold(),
            )
            for index, link in outgoing[source.key]
        ]
        groups = _pack_targets(relationships, frame.capacity - caller.height - 24)
        for index, group in enumerate(groups):
            sheet_text = f"{scope} | Sheet {index + 1} of {len(groups)}"
            page_frame = _frame(title, sheet_text, "", footer)
            body_height = caller.height + 24 + sum(target.height for target in group)
            body_height += 24 * (len(group) - 1)

            def paint(draw: ImageDraw.ImageDraw, y: int, caller: _Card = caller,
                      group: list[_Target] = group) -> None:
                _draw_card(draw, _MARGIN, y, caller)
                bus_top = y + caller.height
                y = bus_top + 24
                positions: list[tuple[_Target, int]] = []
                for target in group:
                    card_top = y + target.label.height + 12
                    positions.append((target, card_top))
                    y = card_top + target.card.height + 24
                last_target, last_y = positions[-1]
                bus_end = last_y + last_target.card.height // 2
                draw.line((_BUS_X, bus_top, _BUS_X, bus_end), fill=_MUTED, width=4)
                for target, card_top in positions:
                    _draw_text(draw, _TARGET_X, card_top - 12 - target.label.height, target.label)
                    _draw_card(draw, _TARGET_X, card_top, target.card)
                    mid = card_top + target.card.height // 2
                    draw.ellipse((_BUS_X - 5, mid - 5, _BUS_X + 5, mid + 5), fill=_MUTED)
                    _arrow(draw, (_BUS_X + 7, mid), (_TARGET_X - 5, mid),
                           dashed=target.dependency, color=_TEAL if target.dependency else _BLUE)

            caption = f"{title} | Caller {source.key} | {sheet_text} | Map {token}"
            keys = tuple(dict.fromkeys([source.key, *(target.card.item.key for target in group)]))
            pages.append(_finish(page_frame, body_height, caption, keys,
                                 tuple(target.link_index for target in group), paint))
    inventory = [item for item in items if item.key not in outgoing and item.key not in targets]
    if inventory or not items:
        inventory_scope = "Architecture atlas | Bot inventory"
        inventory_note = "No included task relationship detected"
        inventory_frame = _frame(
            title, _planning_scope(inventory_scope, len(inventory)), inventory_note, footer,
        )
        cards = [_card(item, width, heading="Inventory only", architecture=True) for item in inventory]
        groups = _pack_cards(cards, inventory_frame.capacity, MAX_WORKFLOW_ITEMS, 24)
        if not groups:
            groups = [[]]
        for index, group in enumerate(groups):
            sheet_text = f"{inventory_scope} | Sheet {index + 1} of {len(groups)}"
            page_frame = _frame(title, sheet_text, inventory_note, footer)
            empty = _text("No included bots supplied", width, size=BODY_FONT_SIZE, bold=True)
            body_height = (sum(card.height for card in group) + 24 * (len(group) - 1)
                           if group else empty.height)

            def paint_inventory(draw: ImageDraw.ImageDraw, y: int,
                                group: list[_Card] = group, empty: _Text = empty) -> None:
                if not group:
                    _draw_text(draw, _MARGIN, y, empty)
                for card in group:
                    _draw_card(draw, _MARGIN, y, card)
                    y += card.height + 24

            caption = f"{title} | {sheet_text} | {inventory_note} | Map {token}"
            pages.append(_finish(page_frame, body_height, caption,
                                 tuple(card.item.key for card in group), (), paint_inventory))
    return pages


# Compact business-phase flow and system-architecture diagrams.

FLOW_STEP_KINDS = ("process", "decision", "loop", "subtask")
FLOW_TITLE_FONT_SIZE = 30
SYSTEM_KIND_COLORS = {
    "database": "#674EA7",
    "spreadsheet": "#217346",
    "file-store": "#8C6D1F",
    "email": "#2F75B5",
    "desktop-app": "#A6520A",
    "web-app": "#0E7C86",
    "api": "#5B6770",
    "credential-vault": "#9C2F6B",
}
SYSTEM_KIND_LABELS = {
    "database": "Database",
    "spreadsheet": "Spreadsheet",
    "file-store": "File storage",
    "email": "Email",
    "desktop-app": "Desktop application",
    "web-app": "Web application",
    "api": "API / web service",
    "credential-vault": "Credential store",
}
_FLOW_COLUMN_GAP = 88
_FLOW_GAP = 34
_FLOW_PAD = 18
_FLOW_ROUTE = 34
_FLOW_SINGLE_COLUMN_MAX = 4
_STRIPE = 12
_BADGE = 54
_PILL_PAD = 12
_PILL_GAP = 8
_PLATFORM_WIDTH = 470
_SYSTEM_BUS_X = _MARGIN + _PLATFORM_WIDTH + 48
_SYSTEM_X = _SYSTEM_BUS_X + 48


@dataclass(frozen=True)
class FlowStep:
    """One business phase. ``systems`` holds (display name, system kind) pairs."""

    key: str
    label: str
    title: str
    summary: str
    systems: tuple[tuple[str, str], ...] = ()
    metadata: str = ""
    kind: str = "process"


@dataclass(frozen=True)
class PlatformBot:
    key: str
    name: str
    role: str
    detail: str


@dataclass(frozen=True)
class SystemNode:
    key: str
    name: str
    kind: str
    detail: str
    interaction: str
    metadata: str = ""


def _tint(color: str, amount: float = 0.88) -> str:
    channels = (int(color[index:index + 2], 16) for index in (1, 3, 5))
    return "#" + "".join(f"{round(value + (255 - value) * amount):02X}" for value in channels)


def _kind_color(kind: str) -> str:
    return SYSTEM_KIND_COLORS.get(kind, _BLUE)


def _pill_height() -> int:
    return _Text(("Ag",), LABEL_FONT_SIZE, True, _INK).line_height + 6


# (text, colour, width, plain): plain entries are muted evidence text, not system pills.
_PillRows = tuple[tuple[tuple[str, str, int, bool], ...], ...]


def _pill_rows(pills: tuple[tuple[str, str], ...], width: int, metadata: str = "") -> _PillRows:
    font = _font(LABEL_FONT_SIZE, True)
    plain_font = _font(LABEL_FONT_SIZE, False)
    available = width - 2 * _PILL_PAD
    rows: list[tuple[tuple[str, str, int, bool], ...]] = []
    row: list[tuple[str, str, int, bool]] = []
    used = 0
    entries = [(name, kind, False) for name, kind in pills]
    if metadata.strip():
        entries.append((metadata.strip(), "", True))
    for name, kind, plain in entries:
        entry_font = plain_font if plain else font
        limit = width if plain else available
        text = name
        if _text_width(text, entry_font) > limit:
            text = _limited(_wrap(text, entry_font, limit, max_lines=2), entry_font, limit, 1)[0]
        entry_width = int(_text_width(text, entry_font)) + (0 if plain else 2 * _PILL_PAD)
        if row and used + _PILL_GAP + entry_width > width:
            rows.append(tuple(row))
            row, used = [], 0
        used += (_PILL_GAP if row else 0) + entry_width
        row.append((text, _MUTED if plain else _kind_color(kind), entry_width, plain))
    if row:
        rows.append(tuple(row))
    return tuple(rows)


def _pills_height(rows: _PillRows) -> int:
    return len(rows) * _pill_height() + _PILL_GAP * max(0, len(rows) - 1)


def _draw_pills(draw: ImageDraw.ImageDraw, x: int, y: int, rows: _PillRows) -> None:
    height = _pill_height()
    for row in rows:
        left = x
        for text, color, entry_width, plain in row:
            block = _Text((text,), LABEL_FONT_SIZE, not plain, color)
            if not plain:
                draw.rounded_rectangle((left, y, left + entry_width, y + height), radius=height // 2,
                                       fill=_tint(color), outline=color, width=2)
            _draw_text(draw, left + (0 if plain else _PILL_PAD),
                       y + (height - block.line_height + 6) // 2, block)
            left += entry_width + _PILL_GAP
        y += height + _PILL_GAP


@dataclass(frozen=True)
class _FlowCard:
    step: FlowStep
    width: int
    title: _Text
    blocks: tuple[_Text, ...]
    pills: _PillRows
    color: str
    exception: bool

    @property
    def header_height(self) -> int:
        return max(_BADGE, self.title.height)

    @property
    def height(self) -> int:
        content = self.header_height
        if self.blocks:
            content += _GAP + _stack_height(self.blocks)
        if self.pills:
            content += _GAP + _pills_height(self.pills)
        return 2 * _FLOW_PAD + content


def _flow_card(step: FlowStep, width: int, *, exception: bool = False) -> _FlowCard:
    text_width = width - (_STRIPE + 16) - _FLOW_PAD
    title_width = text_width - _BADGE - 14
    color = _RED if exception else (_kind_color(step.systems[0][1]) if step.systems else _BLUE)
    title = _text(step.title, title_width, size=FLOW_TITLE_FONT_SIZE, bold=True,
                  color=_RED if exception else _INK, limit=2)
    blocks = (_text(step.summary, text_width, limit=3),) if step.summary.strip() else ()
    return _FlowCard(step, width, title, blocks, _pill_rows(step.systems, text_width, step.metadata),
                     color, exception)


def _draw_badge(draw: ImageDraw.ImageDraw, x: int, y: int, card: _FlowCard) -> None:
    color, box = card.color, (x, y, x + _BADGE, y + _BADGE)
    middle_x, middle_y = x + _BADGE // 2, y + _BADGE // 2
    if card.step.kind == "decision":
        draw.polygon(((middle_x, y), (x + _BADGE, middle_y), (middle_x, y + _BADGE), (x, middle_y)),
                     fill=color)
    elif card.step.kind == "loop":
        draw.rounded_rectangle(box, radius=12, fill=color)
    elif card.step.kind == "subtask":
        draw.ellipse(box, fill="#FFFFFF", outline=color, width=4)
        draw.ellipse((x + 8, y + 8, x + _BADGE - 8, y + _BADGE - 8), fill=color)
    else:
        draw.ellipse(box, fill=color)
    draw.text((middle_x, middle_y), card.step.label, font=_font(LABEL_FONT_SIZE, True),
              fill="#FFFFFF", anchor="mm")


def _draw_flow_card(draw: ImageDraw.ImageDraw, x: int, y: int, card: _FlowCard) -> None:
    draw.rounded_rectangle((x, y, x + card.width, y + card.height), radius=16,
                           fill="#FFF1F2" if card.exception else "#FFFFFF",
                           outline=card.color, width=3)
    draw.rectangle((x + 3, y + 14, x + 3 + _STRIPE, y + card.height - 14), fill=card.color)
    text_x = x + _STRIPE + 16
    text_y = y + _FLOW_PAD
    _draw_badge(draw, text_x, text_y + (card.header_height - _BADGE) // 2, card)
    _draw_text(draw, text_x + _BADGE + 14, text_y + (card.header_height - card.title.height) // 2,
               card.title)
    text_y += card.header_height
    if card.blocks:
        text_y += _GAP
        _draw_stack(draw, text_x, text_y, card.blocks)
        text_y += _stack_height(card.blocks)
    if card.pills:
        _draw_pills(draw, text_x, text_y + _GAP, card.pills)


@dataclass(frozen=True)
class _Element:
    kind: str  # card | terminal | note
    height: int
    card: _FlowCard | None = None
    text: _Text | None = None

    @property
    def connected(self) -> bool:
        return self.kind != "note"


def _terminal(label: str) -> _Element:
    block = _text(label, PAGE_WIDTH, bold=True, color="#FFFFFF")
    return _Element("terminal", block.height + 20, text=block)


def _note(label: str, width: int) -> _Element:
    block = _text(label, width, bold=True, color=_BLUE)
    return _Element("note", block.height, text=block)


def _column_height(elements: list[_Element]) -> int:
    height = sum(element.height for element in elements)
    for previous, current in zip(elements, elements[1:]):
        height += _FLOW_GAP if previous.connected and current.connected else 16
    return height


def _paint_column(draw: ImageDraw.ImageDraw, x: int, y: int, width: int,
                  elements: list[_Element]) -> tuple[int, int]:
    """Draw a column and return (top of first card, bottom of last card)."""
    center = x + width // 2
    first_card: int | None = None
    last_card = y
    previous: _Element | None = None
    for element in elements:
        if previous is not None:
            connected = previous.connected and element.connected
            gap = _FLOW_GAP if connected else 16
            if connected:
                _arrow(draw, (center, y + 4), (center, y + gap - 4))
            y += gap
        if element.card is not None:
            _draw_flow_card(draw, x, y, element.card)
            first_card = y if first_card is None else first_card
            last_card = y + element.height
        elif element.kind == "terminal" and element.text is not None:
            text_width = int(_text_width(element.text.lines[0], _font(LABEL_FONT_SIZE, True)))
            pill_width = text_width + 56
            draw.rounded_rectangle((center - pill_width // 2, y, center + pill_width // 2,
                                    y + element.height), radius=element.height // 2,
                                   fill=_INK)
            _draw_text(draw, center - text_width // 2, y + 10, element.text)
        elif element.text is not None:
            _draw_text(draw, x, y, element.text)
        y += element.height
        previous = element
    return (y if first_card is None else first_card), last_card


def _flow_layout(cards: list[_FlowCard], first: bool, last: bool, split: int,
                 width: int) -> tuple[list[_Element], list[_Element]]:
    lead = _terminal("Start") if first else _note("Continued from the previous sheet", width)
    trail = _terminal("End") if last else _note("Continues on the next sheet", width)
    elements = [_Element("card", card.height, card=card) for card in cards]
    if split >= len(elements):
        return [lead, *elements, trail], []
    return [lead, *elements[:split]], [*elements[split:], trail]


def _layout_heights(columns: tuple[list[_Element], list[_Element]]) -> tuple[int, int]:
    left, right = columns
    if not right:
        return _column_height(left), 0
    # The right column starts below the routing lane; the left reserves its exit elbow.
    return _column_height(left) + 22, _FLOW_ROUTE + _column_height(right)


def _best_split(cards: list[_FlowCard], first: bool, last: bool, capacity: int,
                width: int, two_columns: bool) -> int | None:
    best: tuple[int, int] | None = None
    splits = range(1, len(cards) + 1) if two_columns else (len(cards),)
    for split in splits:
        heights = _layout_heights(_flow_layout(cards, first, last, split, width))
        if max(heights) > capacity:
            continue
        if best is None or max(heights) <= best[0]:
            best = (max(heights), split)
    return None if best is None else best[1]


def _exception_rows(cards: list[_FlowCard], columns: int) -> list[list[_FlowCard]]:
    return [cards[index:index + columns] for index in range(0, len(cards), columns)]


def _rows_height(rows: list[list[_FlowCard]]) -> int:
    return sum(max(card.height for card in row) for row in rows) + 24 * max(0, len(rows) - 1)


def process_flow_pages(
    title: str,
    subtitle: str,
    steps: list[FlowStep],
    *,
    exception_steps: list[FlowStep] | None = None,
) -> list[MapPage]:
    """Render business phases as a compact numbered flowchart.

    Up to four phases use one full-width column; longer flows snake through two
    columns per sheet with a routed connector. Catch phases are a separate red
    band without sequence arrows, on the last sheet when space allows.
    """
    exceptions = exception_steps or []
    keys = [step.key for step in [*steps, *exceptions]]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate process-flow step key.")
    if any(step.kind not in FLOW_STEP_KINDS for step in [*steps, *exceptions]):
        raise ValueError("Unknown process-flow step kind.")
    token = uuid4().hex[:12]
    full_width = PAGE_WIDTH - 2 * _MARGIN
    half_width = (full_width - _FLOW_COLUMN_GAP) // 2
    two_columns = len(steps) > _FLOW_SINGLE_COLUMN_MAX
    width = half_width if two_columns else full_width
    footer = (
        "Source order. Badge: circle = process, diamond = has decision, square = has loop, ring = subtask.",
        f"Pills = systems used. Red Catch cards run only on error. Map {token}",
    )
    scope = "Business process flow"
    frame = _frame(title, _planning_scope(scope, len(steps) + len(exceptions) + 1), subtitle, footer)
    capacity = frame.capacity
    cards = [_flow_card(step, width) for step in steps]
    for card in cards:
        if card.height + 2 * (_FLOW_GAP + 80) > capacity:
            raise ValueError(f"Process step {card.step.key!r} cannot fit on a page.")

    # Each sheet: (normal cards, split, first, last, exception rows).
    sheets: list[tuple[list[_FlowCard], int, bool, bool, list[list[_FlowCard]]]] = []
    index = 0
    while index < len(cards):
        chosen: tuple[int, int] | None = None
        for end in range(index + 1, len(cards) + 1):
            split = _best_split(cards[index:end], index == 0, end == len(cards), capacity,
                                width, two_columns)
            if split is None:
                break
            chosen = (end, split)
        if chosen is None:
            raise ValueError(f"Process step {cards[index].step.key!r} cannot fit on a page.")
        end, split = chosen
        sheets.append((cards[index:end], split, index == 0, end == len(cards), []))
        index = end

    band_title = _text(
        "Exception handling (Catch): runs only when an error is raised; not part of the normal sequence",
        full_width, size=BODY_FONT_SIZE, bold=True, color=_RED,
    )
    empty = _text("No normal-path actions included", full_width, size=BODY_FONT_SIZE, bold=True)
    exception_cards = [_flow_card(step, half_width, exception=True) for step in exceptions]
    rows = _exception_rows(exception_cards, 2)

    def normal_height(sheet: tuple[list[_FlowCard], int, bool, bool, list[list[_FlowCard]]]) -> int:
        if not sheet[0]:
            return empty.height
        return max(_layout_heights(_flow_layout(sheet[0], sheet[2], sheet[3], sheet[1], width)))

    if not sheets:
        sheets.append(([], 0, True, True, []))
    pending = list(rows)
    last = sheets[-1]
    used = normal_height(last)
    while pending and used + 40 + band_title.height + 16 + _rows_height(last[4] + pending[:1]) <= capacity:
        last[4].append(pending.pop(0))
    while pending:
        sheet_rows: list[list[_FlowCard]] = []
        while pending and band_title.height + 16 + _rows_height(sheet_rows + pending[:1]) <= capacity:
            sheet_rows.append(pending.pop(0))
        if not sheet_rows:
            raise ValueError("A Catch step cannot fit on a page.")
        sheets.append(([], 0, False, False, sheet_rows))

    pages: list[MapPage] = []
    for number, sheet in enumerate(sheets, 1):
        sheet_cards, split, first, final, sheet_rows = sheet
        sheet_text = f"{scope} | Sheet {number} of {len(sheets)}"
        page_frame = _frame(title, sheet_text, subtitle, footer)
        has_normal = bool(sheet_cards) or number == 1
        normal = normal_height(sheet) if has_normal else 0
        band = band_title.height + 16 + _rows_height(sheet_rows) if sheet_rows else 0
        body_height = normal + (40 if normal and band else 0) + band

        def paint(draw: ImageDraw.ImageDraw, y: int, sheet_cards: list[_FlowCard] = sheet_cards,
                  split: int = split, first: bool = first, final: bool = final,
                  sheet_rows: list[list[_FlowCard]] = sheet_rows, has_normal: bool = has_normal,
                  normal: int = normal) -> None:
            top = y
            if has_normal and not sheet_cards:
                _draw_text(draw, _MARGIN, y, empty)
            elif sheet_cards:
                left, right = _flow_layout(sheet_cards, first, final, split, width)
                _, left_bottom = _paint_column(draw, _MARGIN, y, width, left)
                if right:
                    right_x = _MARGIN + width + _FLOW_COLUMN_GAP
                    right_top, _ = _paint_column(draw, right_x, y + _FLOW_ROUTE, width, right)
                    left_center = _MARGIN + width // 2
                    right_center = right_x + width // 2
                    gutter = _MARGIN + width + _FLOW_COLUMN_GAP // 2
                    elbow = left_bottom + 18
                    lane = y + 8
                    draw.line(((left_center, left_bottom), (left_center, elbow), (gutter, elbow),
                               (gutter, lane), (right_center, lane)), fill=_BLUE, width=4, joint="curve")
                    _arrow(draw, (right_center, lane), (right_center, right_top - 4))
            if sheet_rows:
                y = top + normal + (40 if normal else 0)
                if normal:
                    draw.line((_MARGIN, y - 20, PAGE_WIDTH - _MARGIN, y - 20), fill="#E3B5BB", width=2)
                _draw_text(draw, _MARGIN, y, band_title)
                y += band_title.height + 16
                for row in sheet_rows:
                    for position, card in enumerate(row):
                        _draw_flow_card(draw, _MARGIN + position * (half_width + _FLOW_COLUMN_GAP), y, card)
                    y += max(card.height for card in row) + 24

        keys = tuple(card.step.key for card in sheet_cards) + tuple(
            card.step.key for row in sheet_rows for card in row
        )
        caption = f"{title} | {sheet_text} | Map {token}"
        pages.append(_finish(page_frame, body_height, caption, keys, (), paint))
    return pages


@dataclass(frozen=True)
class _SystemCard:
    node: SystemNode
    blocks: tuple[_Text, ...]

    @property
    def height(self) -> int:
        return 2 * _FLOW_PAD + _stack_height(self.blocks)


def _system_card(node: SystemNode, width: int) -> _SystemCard:
    text_width = width - _STRIPE - 18 - _PAD
    color = _kind_color(node.kind)
    label = SYSTEM_KIND_LABELS.get(node.kind, "System").upper()
    if node.metadata.strip():
        label += f" | {node.metadata.strip()}"
    blocks = [
        _text(label, text_width, bold=True, color=color, limit=1),
        _text(node.name, text_width, size=FLOW_TITLE_FONT_SIZE, bold=True, limit=2),
    ]
    if node.interaction.strip():
        blocks.append(_text(node.interaction, text_width, bold=True, color=_BLUE, limit=2))
    if node.detail.strip():
        blocks.append(_text(node.detail, text_width, limit=3))
    return _SystemCard(node, tuple(blocks))


def _bot_blocks(bot: PlatformBot, width: int) -> tuple[_Text, ...]:
    return (
        _text(f"{bot.key} | {bot.role}", width, bold=True,
              color=_GREEN if bot.role.casefold().startswith("entry") else _TEAL),
        _text(bot.name, width, size=FLOW_TITLE_FONT_SIZE, bold=True, limit=2),
        _text(bot.detail, width, limit=4),
    )


def system_architecture_pages(
    title: str,
    subtitle: str,
    bots: list[PlatformBot],
    systems: list[SystemNode],
) -> list[MapPage]:
    """Render the Automation Anywhere platform beside the external systems it uses.

    The left container lists bots (with a "+N more" note when they cannot fit);
    systems stack on the right and paginate. Arrows mean "uses", not order.
    """
    keys = [bot.key for bot in bots] + [system.key for system in systems]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate architecture node key.")
    token = uuid4().hex[:12]
    footer = (
        "Left: bots in this export. Right: systems they use, evidenced by actions. Arrow = uses (C4-style).",
        f"Labels list evidenced operations, not runtime order. Map {token}",
    )
    scope = "Solution architecture | Systems and integrations"
    frame = _frame(title, _planning_scope(scope, len(systems) + 1), subtitle, footer)
    capacity = frame.capacity
    inner = _PLATFORM_WIDTH - 2 * 16
    bot_width = inner - 2 * _PAD
    header = (
        _text("Automation Anywhere 360", inner, size=FLOW_TITLE_FONT_SIZE, bold=True, color=_BLUE),
        _text("Control Room / Bot Runner", inner, color=_MUTED),
    )
    header_height = _stack_height(header)
    bot_cards = [(bot, _bot_blocks(bot, bot_width)) for bot in bots]
    shown: list[tuple[PlatformBot, tuple[_Text, ...]]] = []
    more = _text(f"+{len(bots)} more bots; see Bots and Subtasks", inner, bold=True, color=_MUTED)
    used = 16 + header_height + 16
    for position, (bot, blocks) in enumerate(bot_cards):
        card_height = 2 * _PAD + _stack_height(blocks)
        reserve = 0 if position == len(bot_cards) - 1 else more.height + 16
        if used + card_height + 16 + reserve + 16 > capacity:
            break
        shown.append((bot, blocks))
        used += card_height + 16
    hidden = len(bots) - len(shown)
    more = _text(f"+{hidden} more bots; see Bots and Subtasks", inner, bold=True, color=_MUTED)
    container_height = used + (more.height + 16 if hidden else 0)
    system_width = PAGE_WIDTH - _MARGIN - _SYSTEM_X
    cards = [_system_card(system, system_width) for system in systems]
    sheets: list[list[_SystemCard]] = []
    current: list[_SystemCard] = []
    stacked = 0
    for card in cards:
        if card.height > capacity:
            raise ValueError(f"System {card.node.key!r} cannot fit on a page.")
        extra = card.height + (24 if current else 0)
        if current and stacked + extra > capacity:
            sheets.append(current)
            current, stacked = [], 0
        stacked += card.height + (24 if current else 0)
        current.append(card)
    sheets.append(current)
    empty = _text("No external systems are evidenced; the bots use only Automation Anywhere 360 actions.",
                  system_width, size=BODY_FONT_SIZE, bold=True, color=_MUTED)

    pages: list[MapPage] = []
    for number, group in enumerate(sheets, 1):
        sheet_text = f"{scope} | Sheet {number} of {len(sheets)}"
        page_frame = _frame(title, sheet_text, subtitle, footer)
        systems_height = (sum(card.height for card in group) + 24 * (len(group) - 1)
                          if group else empty.height)
        body_height = max(container_height, systems_height)

        def paint(draw: ImageDraw.ImageDraw, y: int, group: list[_SystemCard] = group) -> None:
            right = _MARGIN + _PLATFORM_WIDTH
            draw.rounded_rectangle((_MARGIN, y, right, y + container_height), radius=20,
                                   fill="#EEF3FB", outline=_BLUE, width=3)
            _draw_stack(draw, _MARGIN + 16, y + 16, header)
            card_y = y + 16 + header_height + 16
            for _, blocks in shown:
                card_height = 2 * _PAD + _stack_height(blocks)
                draw.rounded_rectangle((_MARGIN + 16, card_y, right - 16, card_y + card_height),
                                       radius=14, fill="#FFFFFF", outline=blocks[0].color, width=3)
                _draw_stack(draw, _MARGIN + 16 + _PAD, card_y + _PAD, blocks)
                card_y += card_height + 16
            if hidden:
                _draw_text(draw, _MARGIN + 16, card_y, more)
            if not group:
                _draw_text(draw, _SYSTEM_X, y, empty)
                return
            exit_y = y + 16 + header_height // 2
            mids: list[int] = []
            card_y = y
            for card in group:
                color = _kind_color(card.node.kind)
                draw.rounded_rectangle((_SYSTEM_X, card_y, _SYSTEM_X + system_width, card_y + card.height),
                                       radius=16, fill="#FFFFFF", outline=color, width=3)
                draw.rectangle((_SYSTEM_X + 3, card_y + 14, _SYSTEM_X + 3 + _STRIPE,
                                card_y + card.height - 14), fill=color)
                _draw_stack(draw, _SYSTEM_X + _STRIPE + 18, card_y + _FLOW_PAD, card.blocks)
                mids.append(card_y + card.height // 2)
                card_y += card.height + 24
            draw.line((right, exit_y, _SYSTEM_BUS_X, exit_y), fill=_BLUE, width=4)
            draw.line((_SYSTEM_BUS_X, min(exit_y, *mids), _SYSTEM_BUS_X, max(exit_y, *mids)),
                      fill=_BLUE, width=4)
            for mid in mids:
                draw.ellipse((_SYSTEM_BUS_X - 6, mid - 6, _SYSTEM_BUS_X + 6, mid + 6), fill=_BLUE)
                _arrow(draw, (_SYSTEM_BUS_X + 6, mid), (_SYSTEM_X - 4, mid))

        shown_keys = tuple(bot.key for bot, _ in shown)
        caption = f"{title} | {sheet_text} | Map {token}"
        pages.append(_finish(page_frame, body_height, caption,
                             shown_keys + tuple(card.node.key for card in group), (), paint))
    return pages
