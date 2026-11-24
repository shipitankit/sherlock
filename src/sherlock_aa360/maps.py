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
