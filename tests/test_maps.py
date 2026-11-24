from collections import Counter
from dataclasses import FrozenInstanceError, fields
from io import BytesIO
import inspect
from pathlib import Path
import tomllib
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw
import pytest

from sherlock_aa360 import maps
from sherlock_aa360 import __version__, generator
from sherlock_aa360.maps import (
    MapItem,
    MapLink,
    MapPage,
    architecture_map_pages,
    workflow_map_pages,
)


def item(index: int, *, kind: str = "stage", long: bool = False) -> MapItem:
    return MapItem(
        key=f"BOT-{index:03d}",
        title=f"Synthetic validation task {index}" + ("_" + "LongSyntheticName" * 16 if long else ""),
        detail=(
            "Read the synthetic fixture, validate required values, and record the result. "
            "Prepare a local status message for the next included operation. "
            "Keep fixture identifiers available for the evidence rows."
        ),
        application="Fixture workbook; Automation Anywhere 360",
        metadata=f"BOT-{index:03d} | 17 actions | evidence rows 1-17",
        kind=kind,
    )


def test_release_metadata_and_readme_workflow_are_consistent() -> None:
    root = Path(__file__).resolve().parents[1]
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    metadata = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    readme = (root / "README.md").read_text(encoding="utf-8")
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert version == __version__ == generator.PARSER_VERSION == metadata["project"]["version"]
    assert f"version-{version}-" in readme
    assert f"## [{version}] - {version.replace('.', '-')}" in changelog
    diagram = ET.parse(root / "docs" / "sherlock-workflow.svg").getroot()
    text = " ".join(diagram.itertext())
    assert "High-level" in text and "Detailed" in text
    assert "Zero action rows" in text
    assert "Unresolved-reference warnings" in text
    assert "every action/configuration" in text
    assert "Cache hit" in text and "cache miss" in text
    assert "No raw JSON or binaries" in text
    assert "never committed to Git" in text
    assert "docs/sherlock-workflow.svg" in readme


def assert_pages(pages: list[MapPage]) -> None:
    assert pages
    assert len({page.caption for page in pages}) == len(pages)
    for page in pages:
        assert isinstance(page.image, BytesIO)
        assert page.image.tell() == 0
        assert page.width == maps.PAGE_WIDTH == 1500
        assert 0 < page.height <= maps.MAX_PAGE_HEIGHT == 1850
        assert page.minimum_font_size >= maps.MIN_FONT_SIZE >= 26
        with Image.open(BytesIO(page.image.getvalue())) as image:
            assert image.format == "PNG"
            assert image.size == (page.width, page.height)
            assert image.info["dpi"][0] == pytest.approx(1500 / 7, abs=0.1)
            image.verify()


@pytest.fixture
def drawing_audit(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    """Audit the actual Pillow calls, not just self-reported page dimensions."""
    audit: dict[str, list] = {"text": [], "cards": [], "lines": [], "arrows": []}
    original_text = ImageDraw.ImageDraw.text
    original_rectangle = ImageDraw.ImageDraw.rounded_rectangle
    original_line = ImageDraw.ImageDraw.line
    original_arrow = maps._arrow

    def checked_text(draw, xy, text, *args, **kwargs):
        font = kwargs["font"]
        size = font.size
        anchor = kwargs.get("anchor")
        box = draw.textbbox(xy, text, font=font, anchor=anchor)
        width, height = draw._image.size
        assert size >= maps.MIN_FONT_SIZE
        assert 0 <= box[0] <= box[2] <= width
        assert 0 <= box[1] <= box[3] <= height
        audit["text"].append((text, size, box, draw._image))
        return original_text(draw, xy, text, *args, **kwargs)

    def checked_rectangle(draw, xy, *args, **kwargs):
        width, height = draw._image.size
        assert 0 <= xy[0] < xy[2] < width
        assert 0 <= xy[1] < xy[3] < height
        audit["cards"].append((tuple(xy), draw._image))
        return original_rectangle(draw, xy, *args, **kwargs)

    def checked_line(draw, xy, *args, **kwargs):
        audit["lines"].append((tuple(xy), draw._image))
        return original_line(draw, xy, *args, **kwargs)

    def checked_arrow(draw, start, end, **kwargs):
        assert start[0] == end[0] or start[1] == end[1]
        audit["arrows"].append((start, end, kwargs))
        return original_arrow(draw, start, end, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", checked_text)
    monkeypatch.setattr(ImageDraw.ImageDraw, "rounded_rectangle", checked_rectangle)
    monkeypatch.setattr(ImageDraw.ImageDraw, "line", checked_line)
    monkeypatch.setattr(maps, "_arrow", checked_arrow)
    return audit


def drawn_text(audit: dict[str, list]) -> str:
    return "\n".join(record[0] for record in audit["text"])


def test_public_api_and_immutable_inputs() -> None:
    assert [field.name for field in fields(MapItem)] == [
        "key", "title", "detail", "application", "metadata", "kind",
    ]
    assert [field.name for field in fields(MapLink)] == ["source", "target", "label"]
    assert [field.name for field in fields(MapPage)] == [
        "image", "caption", "item_keys", "link_indexes", "minimum_font_size", "width", "height",
    ]
    assert MapItem("a", "Title", "Detail").application == "Automation Anywhere 360"
    assert MapItem("a", "Title", "Detail").kind == "stage"
    with pytest.raises(FrozenInstanceError):
        item(1).title = "Changed"
    with pytest.raises(FrozenInstanceError):
        MapLink("a", "b", "Calls").label = "Changed"
    assert inspect.signature(workflow_map_pages).parameters["exception_items"].kind == (
        inspect.Parameter.KEYWORD_ONLY
    )
    assert maps.CANVAS_BOUNDS == (0, 0, 1500, 1850)
    assert maps.BODY_FONT_SIZE >= maps.MIN_BODY_FONT_SIZE >= 30
    assert maps.TITLE_FONT_SIZE >= maps.MIN_TITLE_FONT_SIZE >= 40


def test_measured_wrapping_handles_unbroken_names_and_paths() -> None:
    font = maps._font(maps.BODY_FONT_SIZE)
    path = "SyntheticRoot\\" + "UnbrokenSyntheticComponent" * 90
    lines = maps._wrap(path, font, 520)
    assert "".join(lines) == path
    assert len(lines) > 20
    assert all(maps._text_width(line, font) <= 520 for line in lines)
    assert maps._wrap("first line\n\nlast line", font, 500) == ("first line", "", "last line")
    with pytest.raises(ValueError, match="positive"):
        maps._wrap("label", font, 0)
    with pytest.raises(ValueError, match="glyph"):
        maps._wrap("W", font, 1)


def test_workflow_paginates_in_one_column_without_losing_items(drawing_audit) -> None:
    items = [item(index, long=index % 7 == 0) for index in range(1, 25)]
    pages = workflow_map_pages("Synthetic fixture workflow", "Scope: included fixture actions", items)
    assert_pages(pages)
    assert len(pages) >= 5
    assert [key for page in pages for key in page.item_keys] == [value.key for value in items]
    assert all(not page.link_indexes for page in pages)
    assert all(len(page.item_keys) <= maps.MAX_WORKFLOW_ITEMS for page in pages)
    cards_by_image: dict[int, list[tuple]] = {}
    for box, image in drawing_audit["cards"]:
        cards_by_image.setdefault(id(image), []).append(box)
    for cards in cards_by_image.values():
        assert len({box[0] for box in cards}) == 1
        assert all(first[3] < second[1] for first, second in zip(cards, cards[1:]))
    assert len(drawing_audit["arrows"]) == sum(max(0, len(page.item_keys) - 1) for page in pages)
    for start, end, _ in drawing_audit["arrows"]:
        assert start[0] == end[0] == 750
        assert start[1] < end[1]
    text = drawn_text(drawing_audit)
    assert "Workflow begins" in text
    assert "Workflow continues" in text
    assert "Workflow ends" in text
    assert "success" not in text.casefold()


def test_short_stages_use_five_per_sheet_and_repeat_readable_headers(drawing_audit) -> None:
    items = [MapItem(f"stage-{index}", f"Stage name {index}", "Validate synthetic input.")
             for index in range(11)]
    pages = workflow_map_pages("Repeated workflow heading", "", items)
    assert_pages(pages)
    assert [len(page.item_keys) for page in pages] == [5, 5, 1]
    headers = [record for record in drawing_audit["text"]
               if record[0] == "Repeated workflow heading"]
    assert len(headers) == len(pages)
    assert all(record[1] >= 40 for record in headers)


def test_titles_metadata_and_applications_are_not_truncated(drawing_audit) -> None:
    value = MapItem(
        "long-name",
        "FullSyntheticTaskName" * 28,
        "A concise responsibility.",
        "SyntheticApplication" * 15,
        "ActionCoverageReference" * 18,
    )
    pages = workflow_map_pages("A fully measured title " * 4, "Included actions only", [value])
    assert_pages(pages)
    text = "".join(record[0] for record in drawing_audit["text"])
    assert value.title in text
    assert value.application in text
    assert value.metadata in text
    assert all("…" not in record[0] for record in drawing_audit["text"])
    application_boxes = [record[2] for record in drawing_audit["text"]
                         if record[0].startswith("Applications:")]
    evidence_boxes = [record[2] for record in drawing_audit["text"]
                      if record[0].startswith("Evidence:")]
    assert application_boxes[0][3] < evidence_boxes[0][1]


def test_details_keep_three_readable_lines_and_measured_ellipsis(drawing_audit) -> None:
    detail = "SyntheticOperation" * 250
    pages = workflow_map_pages("Detail limit", "", [MapItem("detail", "Title", detail)])
    assert_pages(pages)
    body = [record for record in drawing_audit["text"]
            if record[1] == maps.BODY_FONT_SIZE and record[2][0] == maps._MARGIN + maps._PAD]
    assert len(body) == 3
    assert body[-1][0].endswith("…")
    assert all(record[1] >= 30 for record in body)
    assert not body[0][0].endswith("…")


def test_detail_limit_bounds_measurement_work_for_huge_unbroken_input(monkeypatch) -> None:
    measured_lengths: list[int] = []
    original = maps._text_width

    def measure(text, font):
        measured_lengths.append(len(text))
        return original(text, font)

    monkeypatch.setattr(maps, "_text_width", measure)
    block = maps._text("SyntheticOperation" * 10_000, 1200, size=30, limit=3)
    assert len(block.lines) == 3
    assert block.lines[-1].endswith("…")
    assert max(measured_lengths) < 512
    assert sum(measured_lengths) < 20_000


def test_catch_pages_are_separate_red_and_preserve_order(drawing_audit) -> None:
    normal = [item(1), item(2)]
    catches = [item(index) for index in range(101, 109)]
    pages = workflow_map_pages("Fixture workflow", "", normal, exception_items=catches)
    assert_pages(pages)
    normal_pages = [page for page in pages if "Exception path / Catch" not in page.caption]
    catch_pages = [page for page in pages if "Exception path / Catch" in page.caption]
    assert catch_pages
    assert [key for page in normal_pages for key in page.item_keys] == [value.key for value in normal]
    assert [key for page in catch_pages for key in page.item_keys] == [value.key for value in catches]
    assert Counter(key for page in pages for key in page.item_keys) == Counter(
        value.key for value in [*normal, *catches]
    )
    assert len(drawing_audit["arrows"]) == sum(max(0, len(page.item_keys) - 1) for page in normal_pages)
    assert "not an automatic next stage" in drawn_text(drawing_audit)
    assert any(image.getpixel((box[0], (box[1] + box[3]) // 2)) == (163, 34, 50)
               for box, image in drawing_audit["cards"])


@pytest.mark.parametrize("catch_count", [0, 3])
def test_empty_and_all_catch_workflows_do_not_invent_stages(catch_count, drawing_audit) -> None:
    catches = [item(index) for index in range(catch_count)]
    pages = workflow_map_pages("Empty normal path", "", [], exception_items=catches)
    assert_pages(pages)
    assert pages[0].item_keys == ()
    assert "No normal-path actions included" in pages[0].caption
    assert "No normal-path actions included" in drawn_text(drawing_audit)
    assert "Workflow begins" not in drawn_text(drawing_audit)
    assert "Workflow ends" not in drawn_text(drawing_audit)
    assert not drawing_audit["arrows"]
    assert [key for page in pages for key in page.item_keys] == [value.key for value in catches]


def test_identical_workflow_calls_have_distinct_captions_and_pngs() -> None:
    first = workflow_map_pages("Same title", "", [item(1)])
    second = workflow_map_pages("Same title", "", [item(1)])
    assert first[0].caption != second[0].caption
    assert first[0].image.getvalue() != second[0].image.getvalue()


def test_architecture_atlas_covers_fanout_shared_cycles_duplicates_and_isolates(drawing_audit) -> None:
    items = [item(index, kind="entry" if index in (0, 1) else "shared" if index == 2 else "subtask")
             for index in range(13)]
    links = [MapLink(items[0].key, items[index].key, "Calls") for index in range(2, 10)]
    links += [
        MapLink(items[1].key, items[2].key, "Calls"),
        MapLink(items[2].key, items[0].key, "Calls"),
        MapLink(items[0].key, items[2].key, "Calls"),
        MapLink(items[2].key, items[2].key, "Depends on"),
        MapLink(items[10].key, items[11].key, "Depends on"),
    ]
    pages = architecture_map_pages("Synthetic architecture", items, links)
    assert_pages(pages)
    assert Counter(index for page in pages for index in page.link_indexes) == Counter(range(len(links)))
    assert {key for page in pages for key in page.item_keys} == {value.key for value in items}
    assert all(len(page.link_indexes) <= maps.MAX_ARCHITECTURE_TARGETS for page in pages)
    for page in pages:
        callers = {links[index].source for index in page.link_indexes}
        assert len(callers) <= 1
        if callers:
            assert page.item_keys[0] == next(iter(callers))
            assert page.item_keys[0] in page.caption
    inventory = [page for page in pages if not page.link_indexes]
    assert len(inventory) == 1
    assert inventory[0].item_keys == (items[12].key,)
    assert "No included task relationship detected" in inventory[0].caption
    assert sum(arrow[2].get("dashed", False) for arrow in drawing_audit["arrows"]) == 2
    assert len(drawing_audit["arrows"]) == len(links)
    text = drawn_text(drawing_audit)
    assert "Architecture links are not execution order." in text
    assert "Entry bot = green" in text
    assert "Shared subtask = teal" in text
    assert "Depends on = dashed" in text
    assert "Calls = solid" in text
    assert "ID: BOT-002" in text


def test_short_architecture_cards_use_three_targets_and_repeat_source(drawing_audit) -> None:
    items = [MapItem(f"bot-{index}", f"Synthetic bot {index}", "Validate fixture.",
                     kind="entry" if index == 0 else "subtask")
             for index in range(8)]
    links = [MapLink(items[0].key, target.key, "Calls") for target in items[1:]]
    pages = architecture_map_pages("Bounded synthetic fanout", items, links)
    assert_pages(pages)
    assert [len(page.link_indexes) for page in pages] == [3, 3, 1]
    assert [page.item_keys[0] for page in pages] == [items[0].key] * 3
    assert drawn_text(drawing_audit).count(items[0].title) == 3
    colors = {image.getpixel((box[0], (box[1] + box[3]) // 2))
              for box, image in drawing_audit["cards"]}
    assert (34, 115, 70) in colors
    assert (37, 91, 166) in colors


def test_relationship_labels_stay_above_cards_and_connectors_stay_in_gutter(drawing_audit) -> None:
    items = [item(1, kind="entry", long=True), item(2, long=True), item(3, kind="shared")]
    label = "Depends on: " + "LongSyntheticDependencyLabel" * 12
    pages = architecture_map_pages(
        "Atlas with full names",
        items,
        [MapLink(items[0].key, items[1].key, label),
         MapLink(items[0].key, items[2].key, "Calls")],
    )
    assert_pages(pages)
    text = "".join(record[0] for record in drawing_audit["text"])
    assert items[0].title.replace(" ", "") in text.replace(" ", "")
    assert items[1].title.replace(" ", "") in text.replace(" ", "")
    assert label.replace(" ", "") in text.replace(" ", "")
    for text, _, text_box, image in drawing_audit["text"]:
        if text.startswith("Depends on:") or "caller to target" in text:
            for card_box, card_image in drawing_audit["cards"]:
                if image is card_image:
                    assert not (
                        text_box[0] < card_box[2] and text_box[2] > card_box[0]
                        and text_box[1] < card_box[3] and text_box[3] > card_box[1]
                    )
    for start, end, _ in drawing_audit["arrows"]:
        assert start[1] == end[1]
        assert start[0] < end[0] < maps._TARGET_X
    for _, _, text_box, image in drawing_audit["text"]:
        for _, _, other_box, other_image in drawing_audit["text"]:
            if image is other_image and text_box != other_box:
                assert not (
                    text_box[0] < other_box[2] and text_box[2] > other_box[0]
                    and text_box[1] < other_box[3] and text_box[3] > other_box[1]
                )


def test_architecture_no_outgoing_and_empty_inventory_have_no_arrows(drawing_audit) -> None:
    items = [item(index, kind="entry") for index in range(8)]
    pages = architecture_map_pages("Disconnected fixtures", items, [])
    assert_pages(pages)
    assert [key for page in pages for key in page.item_keys] == [value.key for value in items]
    assert all(not page.link_indexes for page in pages)
    assert not drawing_audit["arrows"]
    assert all("No included task relationship detected" in page.caption for page in pages)
    empty = architecture_map_pages("Empty fixture atlas", [], [])
    assert_pages(empty)
    assert empty[0].item_keys == ()
    assert "No included bots supplied" in drawn_text(drawing_audit)


def test_architecture_same_neighborhoods_do_not_deduplicate_images() -> None:
    items = [item(1), item(2)]
    links = [MapLink(items[0].key, items[1].key, "Calls")]
    first = architecture_map_pages("Same atlas", items, links)[0]
    second = architecture_map_pages("Same atlas", items, links)[0]
    assert first.caption != second.caption
    assert first.image.getvalue() != second.image.getvalue()


def test_invalid_identity_is_rejected_not_silently_dropped() -> None:
    duplicate = item(1)
    with pytest.raises(ValueError, match="Duplicate map item key"):
        workflow_map_pages("Duplicate", "", [duplicate], exception_items=[duplicate])
    with pytest.raises(ValueError, match="Duplicate map item key"):
        architecture_map_pages("Duplicate", [duplicate, duplicate], [])
    with pytest.raises(ValueError, match="unknown endpoint"):
        architecture_map_pages("Missing", [duplicate], [MapLink(duplicate.key, "missing", "Calls")])


def test_unpageable_text_fails_explicitly_instead_of_shrinking_or_clipping() -> None:
    enormous = MapItem("oversized", "SyntheticTitle" * 2_000, "Detail")
    with pytest.raises(ValueError, match="minimum font size"):
        workflow_map_pages("Oversized card", "", [enormous])
    with pytest.raises(ValueError, match="page height"):
        workflow_map_pages("Oversized header " * 1_000, "", [])
    with pytest.raises(ValueError, match="minimum font size"):
        architecture_map_pages(
            "Oversized atlas", [enormous, item(1)], [MapLink(enormous.key, item(1).key, "Calls")],
        )
