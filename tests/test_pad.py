import json
import sys
from pathlib import Path

from docx import Document

from sherlock_aa360 import generator, pad


def typed(value: str) -> dict:
    return {"type": "STRING", "string": value}


def node(package: str, command: str, disabled: bool = False, **attributes: str) -> dict:
    return {
        "uid": f"{package}-{command}",
        "packageName": package,
        "commandName": command,
        "disabled": disabled,
        "attributes": [{"name": name, "value": typed(value)} for name, value in attributes.items()],
    }


def fixture(tmp_path: Path) -> tuple[Path, generator.ExportModel]:
    root = tmp_path / "source"
    path = root / "Automation Anywhere" / "Bots" / "Fixture Process" / "Main Bot"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"triggers": [], "variables": [], "packages": [], "nodes": [
        node("File", "copyFiles", sourceFilePath="C:\\In\\Template.xlsx", destinationPath="C:\\Out"),
        node("MessageBox", "messageBox", content="Copied"),
        node("Database", "connect", server="fixture-db", password="FixtureLiteralSecret"),
        node("MessageBox", "messageBox", disabled=True, content="Debug"),
    ]}), encoding="utf-8")
    return root, generator.load_export(root, generator.PreparedInput(root, None))


def design(model: generator.ExportModel) -> dict:
    return {
        "schema": pad.PAD_DESIGN_SCHEMA, "fingerprint": generator.design_fingerprint(model), "authored_by": "test",
        "overview": "One flow copies the template and opens the database.",
        "flows": [{"bot": "B01", "name": "Fixture_Flow", "description": "Fixture.", "subflows": [
            {"name": "Main", "purpose": "Entry point.", "steps": [
                {"aa": [], "level": 0, "module": "Flow control", "action": "Run subflow",
                 "parameters": {"Call": "Copy_And_Connect"}, "added": "Calls the work subflow"}]},
            {"name": "Copy_And_Connect", "purpose": "Copies and connects.", "steps": [
                {"aa": [[1, 1]], "level": 0, "module": "File", "action": "Copy file(s)",
                 "parameters": {"File(s) to copy": "C:\\In\\Template.xlsx", "Destination folder": "C:\\Out"},
                 "outputs": ["CopiedFiles"]},
                {"aa": [[2, 2]], "level": 0, "module": "Message boxes", "action": "Display message",
                 "parameters": {"Message to display": "Copied"}, "test_only": True},
                {"aa": [[3, 3]], "level": 0, "module": "Database", "action": "Open SQL connection",
                 "parameters": {"Connection string": "Server=fixture-db;Password=%DbPassword%"},
                 "outputs": ["SQLConnection"]}]}]}],
        "variables": [
            {"name": "CopiedFiles", "type": "List", "initial": "", "description": "Copied files"},
            {"name": "SQLConnection", "type": "SQL connection", "initial": "", "description": "Connection"},
            {"name": "DbPassword", "type": "Text", "initial": "{{SET_AT_RUNTIME}}", "sensitive": True,
             "description": "Database password"}],
        "ui_elements": [],
        "skipped": [{"bot": "B01", "actions": [[4, 4]], "reason": "Disabled in AA360"}],
        "prerequisites": [{"title": "SQL driver", "detail": "Install the SQL Server OLE DB driver."}],
        "error_handling": [{"title": "Add On block error", "detail": "Wrap the subflow in On block error."}],
        "cloud_triggers": [{"title": "Schedule", "detail": "Recurrence trigger at 7 AM."}],
        "complexity": [{"flow": "Fixture_Flow", "rating": "Low", "reasons": "Three actions."}],
    }


def test_valid_pad_design_renders_and_validates(tmp_path: Path) -> None:
    _, model = fixture(tmp_path)
    parsed, errors = pad.validate_pad_design(design(model), model)
    assert errors == []
    output = tmp_path / "guide.docx"
    rendered = pad.write_pad_document(model, parsed, output, "fixture.zip")
    assert rendered == 4
    assert pad.validate_pad_document(model, parsed, output, rendered) == []
    text = "\n".join(cell.text for grid in Document(output).tables for row in grid.rows for cell in row.cells)
    assert "Copy file(s)" in text and pad.TEST_ONLY_NOTE in text
    assert pad.DISABLED_LABEL in text
    assert f'w:fill="{pad.DISABLED_FILL}"' in Document(output).element.xml
    assert "FixtureLiteralSecret" not in text


def test_pad_design_rejects_coverage_names_variables_subflows_and_secrets(tmp_path: Path) -> None:
    _, model = fixture(tmp_path)
    raw = design(model)
    steps = raw["flows"][0]["subflows"][1]["steps"]
    steps[0]["action"] = "Copy files please"
    steps[2]["aa"] = [[3, 4]]
    steps[2]["parameters"]["Query"] = "%UndeclaredVar%"
    raw["flows"][0]["subflows"][0]["steps"][0]["parameters"]["Call"] = "Missing"
    raw["variables"][2]["initial"] = "hunter2"
    raw["skipped"] = []
    _, errors = pad.validate_pad_design(raw, model)
    joined = "\n".join(errors)
    assert "not a known PAD action" in joined
    assert "disabled AA360 actions 4" in joined
    assert "'UndeclaredVar' is used but not declared" in joined
    assert "existing subflow" in joined
    assert "PLACEHOLDER" in joined
    assert "'skipped' must list" in joined


def test_missing_enabled_action_and_gap_without_note_fail(tmp_path: Path) -> None:
    _, model = fixture(tmp_path)
    raw = design(model)
    steps = raw["flows"][0]["subflows"][1]["steps"]
    steps[0] = {"aa": [[1, 1]], "module": pad.GAP, "action": pad.GAP}
    del steps[1]
    _, errors = pad.validate_pad_design(raw, model)
    assert any("needs a 'note'" in error for error in errors)
    assert any("does not translate enabled AA360 actions 2" in error for error in errors)


def test_part_files_merge_by_flow_and_subflow(tmp_path: Path) -> None:
    _, model = fixture(tmp_path)
    raw = design(model)
    second = raw["flows"][0]["subflows"][1]["steps"].pop()
    part = {"flows": [{"bot": "B01", "subflows": [{"name": "Copy_And_Connect", "steps": [second]}]}]}
    merged = pad.merge_parts([raw, part])
    assert pad.validate_pad_design(merged, model)[1] == []


def test_pad_command_without_token_hands_over_to_chat_model(tmp_path: Path, monkeypatch, capsys) -> None:
    root, model = fixture(tmp_path)
    workspace = tmp_path / "Projects"
    monkeypatch.delenv(pad.TOKEN_ENV, raising=False)
    monkeypatch.setattr(sys, "argv", ["sherlock", str(root), "--report-level", "pad", "--output-dir", str(workspace), "--no-cache"])
    assert generator.main() == pad.EXIT_NEEDS_CHAT_MODEL
    out = capsys.readouterr().out
    assert "PAD design target:" in out and "GITHUB_TOKEN is not set" in out
    brief = next(workspace.glob("*/*_PAD_Brief.json")).read_text(encoding="utf-8")
    assert "FixtureLiteralSecret" not in brief and "Copy file(s)" in brief
    assert not list(workspace.glob("*/*.docx"))

    design_path = next(workspace.glob("*/*_PAD_Brief.json")).with_name(
        next(workspace.glob("*/*_PAD_Brief.json")).name.replace("_PAD_Brief", "_PAD_Design"))
    design_path.write_text(json.dumps(design(model)), encoding="utf-8")
    assert generator.main() == 0
    out = capsys.readouterr().out
    assert "Validation: passed" in out
    assert len(list(workspace.glob("*/*_PAD_Migration_*.docx"))) == 1


def test_api_single_call_then_chunk_fallback(tmp_path: Path, monkeypatch) -> None:
    _, model = fixture(tmp_path)
    monkeypatch.setenv(pad.TOKEN_ENV, "test-token")
    calls = []
    full = design(model)

    def fake(messages, token, model_id, max_tokens):
        calls.append(messages[-1]["content"])
        if len(calls) == 1:
            raise pad.PadApiError("GitHub Models stopped at the output token limit.")
        request = json.loads(messages[-1]["content"])
        if "chunk_actions" in request:
            return json.dumps({key: full[key] for key in ("flows", "variables", "ui_elements", "skipped")})
        if "translation_summary" in request:
            return json.dumps({key: full[key] for key in ("overview", "prerequisites", "error_handling",
                                                          "cloud_triggers", "complexity")})
        return json.dumps({"svg": "<svg/>"})

    monkeypatch.setattr(pad, "call_models", fake)
    target = tmp_path / "X_PAD_Design.json"
    brief = pad.build_brief(model, target, tmp_path / "none.json")
    assert pad.author_with_api(model, brief, target, lambda _: None) == (True, f"GitHub Models ({pad.DEFAULT_MODEL})")
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["diagrams"] == []
    assert pad.validate_pad_design(saved, model)[1] == []
    assert len(calls) >= 3


def test_token_is_never_written(tmp_path: Path, monkeypatch) -> None:
    _, model = fixture(tmp_path)
    monkeypatch.setenv(pad.TOKEN_ENV, "secret-token-value")
    monkeypatch.setattr(pad, "call_models", lambda *args: (_ for _ in ()).throw(pad.PadApiError("offline")))
    target = tmp_path / "X_PAD_Design.json"
    authored, detail = pad.author_with_api(model, pad.build_brief(model, target, tmp_path / "n.json"), target, lambda _: None)
    assert not authored and "secret-token-value" not in detail
    assert not target.exists()
