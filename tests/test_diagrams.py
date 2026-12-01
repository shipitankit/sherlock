import json
import sys
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from PIL import Image

from sherlock_aa360 import generator
from sherlock_aa360.diagrams import inspect_svg


def typed(value: str) -> dict:
    return {"type": "STRING", "string": value}


def node(package: str, command: str, **attributes: str) -> dict:
    return {
        "uid": f"{package}-{command}",
        "packageName": package,
        "commandName": command,
        "disabled": False,
        "attributes": [{"name": name, "value": typed(value)} for name, value in attributes.items()],
    }


def fixture_model(tmp_path: Path) -> generator.ExportModel:
    root = tmp_path / "source"
    path = root / "Automation Anywhere" / "Bots" / "Fixture Process" / "Main Bot"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"triggers": [], "variables": [], "packages": [], "nodes": [
        node("File", "copy", filePath="FixtureTemplate.xlsx"),
        node("Email", "sendMail", toAddress="business@example.com", subject="Fixture report complete"),
    ]}), encoding="utf-8")
    return generator.load_export(root, generator.PreparedInput(root, None))


def svg(body: str, height: int = 400, extra: str = "") -> bytes:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="{height}" '
        f'viewBox="0 0 1500 {height}" font-family="Segoe UI"{extra}>{body}</svg>'
    ).encode("utf-8")


def card(key: str, title: str, y: int) -> str:
    return (f'<g data-sherlock="{key}"><rect x="40" y="{y}" width="600" height="60" fill="#eee"/>'
            f'<text x="60" y="{y + 40}" font-size="28">{title}</text></g>')


def test_static_svg_is_measured_and_keys_collected() -> None:
    inspection, errors = inspect_svg(svg(
        '<g font-size="30">' + card("B01:phase:1", "Copy <tspan>the</tspan> template", 20)
        + '<text x="40" y="200">Legend</text></g>'
    ))
    assert errors == []
    assert (inspection.width, inspection.height, inspection.minimum_font_size) == (1500, 400, 28)
    assert inspection.keys == ("B01:phase:1",)
    assert inspection.key_text["B01:phase:1"] == "Copy the template"


@pytest.mark.parametrize(("body", "extra", "message"), [
    ('<script>alert(1)</script><text font-size="30">x</text>', "", "<script>"),
    ('<foreignObject><div>x</div></foreignObject><text font-size="30">x</text>', "", "<foreignObject>"),
    ('<use href="https://example.com/a.svg#x"/><text font-size="30">x</text>', "", "internal"),
    ('<rect fill="url(https://example.com/x)"/><text font-size="30">x</text>', "", "url()"),
    ('<text font-size="30" onclick="x()">x</text>', "", "Event-handler"),
    ('<text font-size="12">tiny</text>', "", "Smallest font"),
    ('<text font-size="2em">x</text>', "", "font-size"),
    ('<rect width="10" height="10"/>', "", "no text"),
])
def test_unsafe_or_illegible_svg_is_rejected(body: str, extra: str, message: str) -> None:
    inspection, errors = inspect_svg(svg(body, extra=extra))
    assert inspection is None
    assert any(message in error for error in errors), errors


def test_svg_with_doctype_or_wrong_page_size_is_rejected() -> None:
    doctype = b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x "y">]>' + svg('<text font-size="30">&x;</text>')
    assert inspect_svg(doctype)[0] is None
    wide = svg('<text font-size="30">x</text>').replace(b'width="1500"', b'width="1600"')
    assert any("1500 px wide" in error for error in inspect_svg(wide)[1])


def test_design_validation_rejects_fabricated_systems_and_gaps(tmp_path: Path) -> None:
    model = fixture_model(tmp_path)
    raw = generator.design_to_json(generator.deterministic_design(model), model)
    assert generator.validate_design(raw, model)[1] == []
    raw["architecture"]["systems"].append({"id": "S9", "name": "Mainframe", "kind": "desktop-app", "detail": "Invented"})
    raw["bots"][0]["phases"] = raw["bots"][0]["phases"][:1]
    raw["bots"][0]["phases"][0]["actions"] = [[1, 1]]
    design, errors = generator.validate_design(raw, model)
    assert design is None
    assert any("S9" in error and "no supporting action evidence" in error for error in errors)
    assert any("not owned by any normal phase" in error for error in errors)


def test_missing_or_foreign_design_falls_back_and_invalid_design_fails(tmp_path: Path) -> None:
    model = fixture_model(tmp_path)
    assert generator.load_map_design(model, tmp_path / "absent.json")[1] == "deterministic"
    foreign = tmp_path / "foreign.json"
    foreign.write_text(json.dumps({"fingerprint": "0000"}), encoding="utf-8")
    assert "ignored" in generator.load_map_design(model, foreign)[1]
    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps({"fingerprint": generator.design_fingerprint(model)}), encoding="utf-8")
    with pytest.raises(generator.MapDesignError):
        generator.load_map_design(model, invalid)


def fake_png(data: bytes, width: int, height: int) -> bytes:
    buffer = BytesIO()
    image = Image.new("RGB", (width, height), "white")
    image.putpixel((1, 1), (0, 0, 0))
    image.save(buffer, "PNG")
    return buffer.getvalue()


def write_model_design(tmp_path: Path, model: generator.ExportModel, *, drop_phase: bool = False) -> Path:
    design = generator.deterministic_design(model)
    raw = generator.design_to_json(design, model)
    phases = design.phases[model.bots[0].key]
    process = "".join(card(phase.key, phase.title, 20 + 80 * index) for index, phase in enumerate(phases))
    if drop_phase:
        process = card(phases[0].key, phases[0].title, 20)
    architecture = card("B01", model.bots[0].name, 20) + "".join(
        card(spec.key, spec.name, 100 + 80 * index) for index, spec in enumerate(design.systems)
    )
    (tmp_path / "process.svg").write_bytes(svg(process, 1000))
    (tmp_path / "architecture.svg").write_bytes(svg(architecture, 1000))
    raw["diagrams"] = [
        {"scope": "architecture", "file": "architecture.svg"},
        {"scope": "process", "bot": "B01", "file": "process.svg"},
    ]
    path = tmp_path / "design.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


def test_model_drawn_svgs_are_coverage_checked_and_embedded(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(generator, "rasterize_svg", fake_png)
    model = fixture_model(tmp_path)
    design, origin = generator.load_map_design(model, write_model_design(tmp_path, model))
    assert origin == "model-authored (validated), 2 model-drawn SVG diagram page(s)"
    output = tmp_path / "report.docx"
    assert generator.write_document(model, output, "detailed", design) == 2
    assert generator.validate_document(model, output, "detailed", design) == []
    assert "diagrams=model-svg" in Document(output).core_properties.keywords


def test_model_drawn_svg_must_tag_every_phase(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(generator, "rasterize_svg", fake_png)
    model = fixture_model(tmp_path)
    if len(generator.deterministic_design(model).phases[model.bots[0].key]) < 2:
        pytest.skip("fixture produced a single phase")
    with pytest.raises(generator.MapDesignError) as exc:
        generator.load_map_design(model, write_model_design(tmp_path, model, drop_phase=True))
    assert any("exactly once" in error for error in exc.value.errors)


def test_design_brief_cli_writes_strictly_redacted_brief(tmp_path: Path, monkeypatch, capsys) -> None:
    model = fixture_model(tmp_path)
    workspace = tmp_path / "Projects"
    monkeypatch.setattr(sys, "argv", [
        "sherlock", str(tmp_path / "source"), "--design-brief", "--output-dir", str(workspace), "--no-cache",
    ])
    assert generator.main() == 0
    summary = capsys.readouterr().out
    assert f"Design fingerprint: {generator.design_fingerprint(model)}" in summary
    briefs = list(workspace.glob("*/*_Map_Design_Brief.json"))
    assert len(briefs) == 1
    text = briefs[0].read_text(encoding="utf-8")
    assert "business@example.com" not in text
    assert json.loads(text)["fingerprint"] == generator.design_fingerprint(model)
    assert not list(workspace.glob("*/*.docx"))
