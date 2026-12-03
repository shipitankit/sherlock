import json
import os
import re
import sys
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest
from docx import Document

from sherlock_aa360 import generator


def typed(value: str) -> dict:
    return {"type": "STRING", "string": value}


def recorder_node() -> dict:
    return {
        "uid": "recorder-1",
        "packageName": "Recorder",
        "commandName": "capture",
        "disabled": False,
        "attributes": [
            {
                "name": "uiObject",
                "value": {
                    "type": "UIOBJECT",
                    "uiObject": {
                        "blob": "eyJ" + "A" * 1_000,
                        "controlType": "BUTTON",
                        "technologyType": "MS_ACTIVE_ACCESSIBILITY",
                        "criteria": {
                            "Path": {"enabled": True, "value": typed("4|1|4")},
                            "Name": {"enabled": True, "value": typed("Save [F3]")},
                            "Class Name": {"enabled": False, "value": typed("TSAMSButton")},
                        },
                        "capture": {
                            "thumbnailMetadataPath": "thumbnail.png",
                            "screenshotMetadataPath": "screenshot.png",
                            "screenshotRectangle": {"x": 10, "y": 20, "width": 80, "height": 24},
                            "securelyRecorded": False,
                        },
                    },
                    "uiObjectWindow": {"type": "WINDOW", "expression": "$window-1$"},
                },
            },
            {"name": "buttonAction", "value": typed("LEFTCLICK")},
            {"name": "wait", "value": {"type": "NUMBER", "number": "15"}},
        ],
    }


def test_recorder_is_readable_and_blob_free() -> None:
    node = recorder_node()
    action = generator.Action(1, "1", 0, "Top level", node)
    title = generator.action_title(action)
    rendered = " | ".join(f"{key}: {value}" for key, value in generator.compact_configs(node))

    assert title == 'Recorder: Left click Button "Save [F3]"'
    assert "Enabled selector: Path = 4|1|4; Name = Save [F3]" in rendered
    assert "Screen region: x=10, y=20, width=80, height=24" in rendered
    assert "eyJ" not in rendered
    assert "thumbnail.png" not in rendered


def test_html_is_converted_to_plain_text() -> None:
    result = generator.compact_value(typed("<p>Hello <strong>team</strong>.</p><p>Completed.</p>"))
    assert result == "Hello team. | Completed."


def write_bot(path: Path, nodes: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"triggers": [], "nodes": nodes, "variables": [], "packages": []}),
        encoding="utf-8",
    )


def test_multibot_document_and_maps(tmp_path: Path) -> None:
    root = tmp_path / "export"
    master_repo = "Automation Anywhere\\Bots\\Demo Process\\Main Bot"
    child_repo = "Automation Anywhere\\Bots\\Demo Process\\Email Subtask"
    master_path = root.joinpath(*master_repo.split("\\"))
    child_path = root.joinpath(*child_repo.split("\\"))

    master_nodes = [
        {
            "uid": "stage-1",
            "packageName": "String",
            "commandName": "assign",
            "disabled": False,
            "attributes": [{"name": "sourceString", "value": typed("Validate daily input") }],
            "returnTo": {"type": "VARIABLE", "variableName": "processStage"},
        },
        {
            "uid": "task-1",
            "packageName": "TaskBot",
            "commandName": "runTask",
            "disabled": False,
            "attributes": [{"name": "taskPath", "value": typed("repository:///Automation%20Anywhere/Bots/Demo%20Process/Email%20Subtask")}],
        },
    ]
    child_nodes = [
        {
            "uid": "email-1",
            "packageName": "Email",
            "commandName": "sendMail",
            "disabled": False,
            "attributes": [{"name": "subject", "value": typed("Demo process complete")}],
        }
    ]
    write_bot(master_path, master_nodes)
    write_bot(child_path, child_nodes)
    (root / "manifest.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "path": master_repo,
                        "contentType": "application/vnd.aa.taskbot",
                        "manualDependencies": [],
                        "scannedDependencies": [child_repo],
                    },
                    {
                        "path": child_repo,
                        "contentType": "application/vnd.aa.taskbot",
                        "manualDependencies": [],
                        "scannedDependencies": [],
                    },
                ],
                "packages": [],
            }
        ),
        encoding="utf-8",
    )

    model = generator.load_export(root, generator.PreparedInput(root, None))
    assert len(model.bots) == 2
    assert len(model.task_edges) == 1
    assert model.bot_by_key[model.entries[0]].name == "Main Bot"

    output = tmp_path / "Demo_Process_AA360_Documentation.docx"
    generator.write_document(model, output)
    assert generator.validate_document(model, output) == []

    document = Document(output)
    action_rows = [paragraph for paragraph in document.paragraphs if paragraph.style.name == "AA360 Action"]
    image_count = sum("image" in relation.reltype for relation in document.part.rels.values())
    assert len(action_rows) == 3
    # Solution architecture, bot-relationship atlas and one process map per bot.
    assert image_count == 4
    assert document.tables == []


def build_large_test_zip(path: Path) -> None:
    master_repo = "Automation Anywhere\\Bots\\Large Demo\\Main Bot"
    child_repo = "Automation Anywhere\\Bots\\Large Demo\\Email Bot"
    manifest = {
        "files": [
            {
                "path": master_repo,
                "contentType": "application/vnd.aa.taskbot",
                "manualDependencies": [],
                "scannedDependencies": [child_repo],
            },
            {
                "path": child_repo,
                "contentType": "application/vnd.aa.taskbot",
                "manualDependencies": [],
                "scannedDependencies": [],
            },
            {
                "path": "Automation Anywhere\\Bots\\Large Demo\\payload.bin",
                "contentType": "application/octet-stream",
                "manualDependencies": [],
                "scannedDependencies": [],
            },
        ],
        "packages": [],
    }
    master = {
        "triggers": [],
        "nodes": [
            {
                "uid": "task-1",
                "packageName": "TaskBot",
                "commandName": "runTask",
                "disabled": False,
                "attributes": [
                    {
                        "name": "taskPath",
                        "value": typed("repository:///Automation%20Anywhere/Bots/Large%20Demo/Email%20Bot"),
                    }
                ],
            }
        ],
        "variables": [],
        "packages": [],
    }
    child = {
        "triggers": [],
        "nodes": [
            {
                "uid": "email-1",
                "packageName": "Email",
                "commandName": "sendMail",
                "disabled": False,
                "attributes": [
                    {"name": "toAddress", "value": typed("business@example.com")},
                    {"name": "subject", "value": typed("Large demo completed")},
                    {"name": "message", "value": typed("<p>Completed successfully.</p>")},
                ],
            },
            {
                "uid": "db-1",
                "packageName": "Database",
                "commandName": "sqlQuery",
                "disabled": False,
                "attributes": [
                    {"name": "server", "value": typed("internal-db-01")},
                    {"name": "query", "value": typed("select * from private.Table")},
                    {"name": "filePath", "value": typed("P:\\Private\\Output.csv")},
                ],
            },
        ],
        "variables": [],
        "packages": [],
    }
    with zipfile.ZipFile(path, "w", allowZip64=True, compression=zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr("manifest.json", json.dumps(manifest))
        zipped.writestr(master_repo.replace("\\", "/"), json.dumps(master))
        zipped.writestr(child_repo.replace("\\", "/"), json.dumps(child))
        zipped.writestr("Automation Anywhere/Bots/Large Demo/payload.bin", os.urandom(2 * 1024 * 1024))
        zipped.writestr("../../never-extracted.txt", "This entry must never be extracted")


def test_large_zip_streams_selected_json_and_uses_cache(tmp_path: Path) -> None:
    archive = tmp_path / "large-export.zip"
    cache_dir = tmp_path / "cache"
    build_large_test_zip(archive)

    with generator.prepare_input(archive, cache_dir=cache_dir) as prepared:
        first = generator.load_export(archive, prepared)
    assert first.input_mode == "zip-stream"
    assert first.cache_hit is False
    assert len(first.bots) == 2
    assert len(first.task_edges) == 1
    assert first.selected_bytes_read < 50_000
    assert archive.stat().st_size > first.selected_bytes_read
    assert not (tmp_path.parent / "never-extracted.txt").exists()
    assert len(list(cache_dir.glob("*.json"))) == 1

    with generator.prepare_input(archive, cache_dir=cache_dir) as prepared:
        second = generator.load_export(archive, prepared)
    assert second.cache_hit is True
    assert second.selected_bytes_read < first.selected_bytes_read
    assert [bot.name for bot in second.bots] == [bot.name for bot in first.bots]


def test_strict_evidence_bundle_is_small_and_redacted(tmp_path: Path) -> None:
    archive = tmp_path / "large-export.zip"
    build_large_test_zip(archive)
    with generator.prepare_input(archive, cache_dir=tmp_path / "cache") as prepared:
        model = generator.load_export(archive, prepared)

    bundle = tmp_path / "evidence.json"
    generator.write_evidence_bundle(model, bundle, "strict")
    text = bundle.read_text(encoding="utf-8")
    data = json.loads(text)

    assert data["schema"] == generator.EVIDENCE_SCHEMA
    assert bundle.stat().st_size < 100_000
    assert "business@example.com" not in text
    assert "internal-db-01" not in text
    assert "select * from private.Table" not in text
    assert "P:\\Private\\Output.csv" not in text
    assert "payload.bin" in text


def test_selected_json_with_suspicious_compression_ratio_is_rejected(tmp_path: Path) -> None:
    archive = tmp_path / "suspicious.zip"
    repo_path = "Automation Anywhere\\Bots\\Demo\\Highly Compressed Bot"
    manifest = {
        "files": [{"path": repo_path, "contentType": "application/vnd.aa.taskbot"}],
        "packages": [],
    }
    task = {
        "triggers": [],
        "nodes": [
            {
                "uid": "comment-1",
                "packageName": "Comment",
                "commandName": "Comment",
                "disabled": False,
                "attributes": [{"name": "comment", "value": typed("A" * 1_000_000)}],
            }
        ],
        "variables": [],
        "packages": [],
    }
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr("manifest.json", json.dumps(manifest))
        zipped.writestr(repo_path.replace("\\", "/"), json.dumps(task))

    with generator.prepare_input(archive, cache_dir=tmp_path / "cache") as prepared:
        with pytest.raises(ValueError, match="Suspicious compression ratio"):
            generator.load_export(archive, prepared)


def action_node(package: str, command: str, **attributes: str) -> dict:
    return {
        "uid": f"{package}-{command}-{len(attributes)}",
        "packageName": package,
        "commandName": command,
        "disabled": False,
        "attributes": [{"name": name, "value": typed(value)} for name, value in attributes.items()],
    }


def single_bot_model(tmp_path: Path, nodes: list[dict]) -> generator.ExportModel:
    root = tmp_path / "source"
    write_bot(root / "Automation Anywhere" / "Bots" / "Synthetic Process" / "Main Bot", nodes)
    return generator.load_export(root, generator.PreparedInput(root, None))


@pytest.fixture
def reports(tmp_path: Path) -> tuple[generator.ExportModel, dict[str, Path]]:
    archive = tmp_path / "source.zip"
    build_large_test_zip(archive)
    with generator.prepare_input(archive, cache_dir=tmp_path / "cache") as prepared:
        model = generator.load_export(archive, prepared)
    model.resources.append(generator.ResourceEdge(
        model.bots[0].key,
        "Automation Anywhere\\Bots\\Synthetic\\Missing Subtask",
        "Unresolved task/subtask reference",
    ))
    outputs = {}
    for level in generator.REPORT_LEVELS:
        output = tmp_path / f"{level}.docx"
        generator.write_document(model, output, level)
        outputs[level] = output
    return model, outputs


def test_report_modes_share_overview_but_only_detailed_renders_actions_and_resources(reports) -> None:
    model, outputs = reports
    high = Document(outputs["high-level"])
    detailed = Document(outputs["detailed"])
    high_text = "\n".join(paragraph.text for paragraph in high.paragraphs)
    detailed_text = "\n".join(paragraph.text for paragraph in detailed.paragraphs)
    overview = high_text.split("3. Solution Architecture")[0].split("1. Process Overview")[1]
    assert overview in detailed_text
    assert "payload.bin" not in high_text
    assert "payload.bin" in detailed_text
    assert "source.zip" not in high_text
    assert "SHA-256" not in high_text
    assert "Unresolved task/subtask reference" in high_text
    assert "Missing Subtask" in high_text
    assert all(bot.name in high_text for bot in model.bots)
    assert not [p for p in high.paragraphs if p.style.name == "AA360 Action"]
    assert len([p for p in detailed.paragraphs if p.style.name == "AA360 Action"]) == 3
    for level in generator.REPORT_LEVELS:
        assert generator.validate_document(model, outputs[level], level) == []
        assert f"report-level={level}" in Document(outputs[level]).core_properties.keywords


@pytest.mark.parametrize("level", generator.REPORT_LEVELS)
def test_single_bot_report_has_page_bounded_maps_and_mode_correct_rows(tmp_path: Path, level: str) -> None:
    model = single_bot_model(tmp_path, [
        action_node("File", "copy", filePath="SyntheticTemplate.xlsx"),
        action_node("Excel_MS", "OpenSpreadsheet", filePath="SyntheticReport.xlsx"),
        action_node("Email", "sendMail", subject="<p>Synthetic report completed</p>"),
    ])
    output = tmp_path / f"single-{level}.docx"
    generator.write_document(model, output, level)
    assert generator.validate_document(model, output, level) == []
    document = Document(output)
    assert document.inline_shapes
    scopes = set()
    for shape in document.inline_shapes:
        metadata = json.loads(shape._inline.docPr.get("descr"))
        scopes.add(metadata["scope"])
        assert metadata["min_font"] >= 26
        assert shape.width == generator.Inches(7)
    assert scopes == {"system-architecture", f"workflow:{model.bots[0].key}"}
    rows = [p for p in document.paragraphs if p.style.name == "AA360 Action"]
    assert len(rows) == (3 if level == "detailed" else 0)


def test_more_than_sixteen_stages_are_not_merged_or_relabelled_as_conditional(tmp_path: Path) -> None:
    nodes = [
        action_node("File", "copy", filePath=f"SyntheticInput{index}.csv")
        if index % 2 == 0 else action_node("Email", "sendMail", subject=f"Fixture notification {index}")
        for index in range(24)
    ]
    model = single_bot_model(tmp_path, nodes)
    stages = generator.build_detailed_process_stages(model.bots[0], model)
    assert len(stages) == 24
    assert [sequence for stage in stages for sequence in stage.action_sequences] == list(range(1, 25))
    assert all("Conditional path" not in stage.detail for stage in stages)
    design = generator.deterministic_design(model)
    phases = design.phases[model.bots[0].key]
    assert Counter(sequence for phase in phases for sequence in phase.sequences) == Counter(range(1, 25))
    assert all(phase.kind != "decision" for phase in phases)
    pages = generator.process_pages(model.bots[0], model, design)
    assert Counter(key for page in pages for key in page.item_keys) == Counter(phase.key for phase in phases)


def test_step_boundaries_and_titles_are_preserved(tmp_path: Path) -> None:
    first = action_node("Step", "step", title="Validate fixture inputs")
    first["children"] = [action_node("File", "read", filePath="Fixture.csv")]
    second = action_node("Step", "step", title="Archive fixture results")
    second["children"] = [action_node("File", "move", filePath="Fixture.csv")]
    model = single_bot_model(tmp_path, [first, second])
    stages = generator.build_detailed_process_stages(model.bots[0], model)
    assert [stage.title for stage in stages] == ["Validate fixture inputs", "Archive fixture results"]
    assert [stage.action_sequences for stage in stages] == [(1, 2), (3, 4)]


def test_catch_and_disabled_evidence_are_partitioned_without_fabricated_steps(tmp_path: Path) -> None:
    normal = action_node("ErrorHandler", "try")
    disabled = action_node("File", "copy", filePath="DisabledFixture.csv")
    disabled["disabled"] = True
    normal["children"] = [
        action_node("File", "read", filePath="Fixture.csv"),
        disabled,
        action_node("Email", "sendMail", subject="Fixture completed"),
    ]
    catch = action_node("ErrorHandler", "catch", exceptionType="BotException")
    catch["children"] = [action_node("Email", "sendMail", subject="Fixture failure")]
    normal["branches"] = [catch]
    model = single_bot_model(tmp_path, [normal])
    bot = model.bots[0]
    main = generator.build_detailed_process_stages(bot, model)
    errors = generator.build_detailed_process_stages(bot, model, exception=True)
    assert Counter(n for stage in main + errors for n in stage.action_sequences) == Counter(range(1, 7))
    assert all(5 not in stage.action_sequences and 6 not in stage.action_sequences for stage in main)
    assert any("Disabled (not executed)" in stage.context for stage in main)
    assert any("Fixture failure" in stage.title for stage in errors)
    assert all("Capture error step and message" not in stage.title for stage in errors)
    output = tmp_path / "catch.docx"
    generator.write_document(model, output)
    assert generator.validate_document(model, output) == []
    assert any("[DISABLED]" in p.text for p in Document(output).paragraphs)


@pytest.mark.parametrize("nodes", [[], [action_node("ErrorHandler", "catch")]])
def test_empty_and_all_catch_bots_do_not_invent_normal_stages(tmp_path: Path, nodes: list[dict]) -> None:
    model = single_bot_model(tmp_path, nodes)
    assert generator.build_detailed_process_stages(model.bots[0], model) == []
    output = tmp_path / "empty.docx"
    generator.write_document(model, output)
    assert generator.validate_document(model, output) == []


def test_unresolved_call_is_not_guessed_as_the_only_dependency(tmp_path: Path) -> None:
    model = single_bot_model(tmp_path, [
        action_node("TaskBot", "runTask", taskPath="repository:///Automation%20Anywhere/Bots/Fixture/Absent"),
    ])
    child_path = tmp_path / "child"
    write_bot(child_path, [action_node("Email", "sendMail", subject="Other child")])
    child = generator.Bot(child_path, "Automation Anywhere\\Bots\\Fixture\\Unrelated", {}, [])
    model.bots.append(child)
    model.task_edges = [generator.TaskEdge(model.bots[0].key, child.key, "Depends on")]
    action = model.bots[0].actions[0]
    assert generator.called_bot_for_action(action, model.bots[0], model) is None
    stage = generator.build_detailed_process_stages(model.bots[0], model)[0]
    assert "Unrelated" not in stage.title
    assert "not resolved" in stage.detail


def test_consecutive_calls_to_different_bots_remain_distinct(tmp_path: Path) -> None:
    model = single_bot_model(tmp_path, [
        action_node("TaskBot", "runTask", taskPath="repository:///Automation%20Anywhere/Bots/Fixture/First"),
        action_node("TaskBot", "runTask", taskPath="repository:///Automation%20Anywhere/Bots/Fixture/Second"),
    ])
    stages = generator.build_detailed_process_stages(model.bots[0], model)
    assert len(stages) == 2
    assert "First" in stages[0].title
    assert "Second" in stages[1].title


def test_secret_typed_values_are_redacted_but_vault_and_variable_references_survive() -> None:
    assert generator.compact_value(typed("FixtureLiteralSecret"), "password") == "[REDACTED]"
    credential = {"type": "CREDENTIAL", "credential": {
        "name": "Fixture Credential", "lockerName": "Fixture Locker", "attributeName": "password",
    }}
    assert 'Credential "Fixture Credential"' in generator.compact_value(credential, "password")
    assert 'attribute: "password"' in generator.compact_value(credential, "password")
    assert generator.compact_value({"type": "VARIABLE", "variableName": "FixturePassword"}, "password") == "$FixturePassword$"


def test_map_text_and_action_rows_are_sanitized(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    model = single_bot_model(tmp_path, [
        action_node("Email", "sendMail", subject="<p>Fixture password=LiteralFixtureSecret</p>"),
        action_node("Database", "connect", password="AnotherFixtureSecret"),
    ])
    captured = []
    original = generator.process_flow_pages

    def capture(title, subtitle, steps, *, exception_steps=None):
        captured.extend([title, subtitle, *steps, *(exception_steps or [])])
        return original(title, subtitle, steps, exception_steps=exception_steps)

    monkeypatch.setattr(generator, "process_flow_pages", capture)
    output = tmp_path / "redacted.docx"
    generator.write_document(model, output)
    text = "\n".join(p.text for p in Document(output).paragraphs)
    map_text = repr(captured)
    assert "LiteralFixtureSecret" not in text + map_text
    assert "AnotherFixtureSecret" not in text + map_text
    assert "<p>" not in text + map_text
    assert "[REDACTED]" in text
    assert generator.validate_document(model, output) == []


def test_validator_detects_missing_map_coverage_and_wrong_mode(reports) -> None:
    model, outputs = reports
    output = outputs["high-level"]
    document = Document(output)
    shape = next(
        shape for shape in document.inline_shapes
        if json.loads(shape._inline.docPr.get("descr"))["scope"] == "architecture"
    )
    metadata = json.loads(shape._inline.docPr.get("descr"))
    metadata["links"] = []
    metadata["items"] = []
    shape._inline.docPr.set("descr", json.dumps(metadata))
    document.save(output)
    assert any("each task relationship" in error for error in generator.validate_document(model, output, "high-level"))
    assert any("report-level metadata" in error for error in generator.validate_document(model, output, "detailed"))


def test_report_level_argument_defaults_and_rejects_unknown_mode(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "argv", ["sherlock", "fixture.zip"])
    assert generator.parse_args().report_level == "detailed"
    monkeypatch.setattr(sys, "argv", ["sherlock", "fixture.zip", "--report-level", "high-level"])
    assert generator.parse_args().report_level == "high-level"
    monkeypatch.setattr(sys, "argv", ["sherlock", "fixture.zip", "--report-level", "invalid"])
    with pytest.raises(SystemExit) as exc:
        generator.parse_args()
    assert exc.value.code == 2
    model = single_bot_model(tmp_path, [])
    with pytest.raises(ValueError, match="Unknown report level"):
        generator.write_document(model, tmp_path / "invalid.docx", "invalid")


def test_cli_high_level_reports_discovered_and_rendered_counts(tmp_path: Path, monkeypatch, capsys) -> None:
    source = tmp_path / "fixture.zip"
    build_large_test_zip(source)
    output = tmp_path / "overview.docx"
    monkeypatch.setattr(sys, "argv", [
        "sherlock", str(source), "--output", str(output), "--report-level", "high-level", "--no-cache",
    ])
    assert generator.main() == 0
    summary = capsys.readouterr().out
    assert "Actions: 3" in summary
    assert "Action rows rendered: 0" in summary
    assert "Report level: high-level" in summary
    assert "Full extraction: avoided" in summary
    assert "Normalized cache: disabled" in summary


def test_high_level_bundle_only_keeps_full_action_evidence(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "fixture.zip"
    build_large_test_zip(source)
    output = tmp_path / "not-created.docx"
    bundle = tmp_path / "strict.json"
    monkeypatch.setattr(sys, "argv", [
        "sherlock", str(source), "--output", str(output), "--report-level", "high-level",
        "--bundle-only", "--evidence-bundle", str(bundle), "--no-cache",
    ])
    assert generator.main() == 0
    assert not output.exists()
    payload = json.loads(bundle.read_text(encoding="utf-8"))
    assert sum(len(bot["actions"]) for bot in payload["bots"]) == 3
    assert "business@example.com" not in bundle.read_text(encoding="utf-8")


def test_output_dir_names_dated_versioned_mode_specific_reports(tmp_path: Path) -> None:
    root = tmp_path / "source"
    write_bot(root / "Automation Anywhere" / "Bots" / "Pay Run (AU)" / "Main Bot", [])
    model = generator.load_export(root, generator.PreparedInput(root, None))
    model.generated_at = datetime(2026, 1, 2, 9, 30)
    workspace = tmp_path / "Projects"
    stem = f"Pay_Run_AU_AA360_Documentation_20260102_v{generator.PARSER_VERSION}"
    folder = workspace / "Pay_Run_AU_Documentation"
    assert generator.documentation_output(model, workspace, "high-level") == folder / f"{stem}_High_Level.docx"
    assert generator.documentation_output(model, workspace, "detailed") == folder / f"{stem}_Detailed.docx"


def test_cli_output_dir_writes_validated_report_in_process_folder(tmp_path: Path, monkeypatch, capsys) -> None:
    source = tmp_path / "Export.20261124_120000.tester.zip"
    build_large_test_zip(source)
    workspace = tmp_path / "Projects"
    monkeypatch.setattr(sys, "argv", [
        "sherlock", str(source), "--report-level", "detailed", "--output-dir", str(workspace), "--no-cache",
    ])
    assert generator.main() == 0
    summary = capsys.readouterr().out
    reports = list(workspace.glob("*/*.docx"))
    assert len(reports) == 1
    assert reports[0].parent.name == "Large_Demo_Documentation"
    version = re.escape(generator.PARSER_VERSION)
    assert re.fullmatch(rf"Large_Demo_AA360_Documentation_\d{{8}}_v{version}_Detailed\.docx", reports[0].name)
    assert "Action rows rendered: 3" in summary
    assert "Validation: passed" in summary
    assert f"Word: {reports[0].resolve()} (" in summary


def test_output_and_output_dir_cannot_be_combined(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["sherlock", "fixture.zip", "--output", "a.docx", "--output-dir", "reports"])
    with pytest.raises(SystemExit) as exc:
        generator.parse_args()
    assert exc.value.code == 2


def test_agent_command_matches_only_the_documented_auto_approval_rule() -> None:
    root = Path(__file__).resolve().parents[1]
    readme = (root / "README.md").read_text(encoding="utf-8")
    snippet = next(block for block in re.findall(r"```json\n(.*?)```", readme, re.S) if "autoApprove" in block)
    rules = json.loads(snippet)["chat.tools.terminal.autoApprove"]
    assert len(rules) == 1
    key, rule = next(iter(rules.items()))
    assert rule == {"approve": True, "matchCommandLine": True}
    assert key.startswith("/^") and key.endswith("$/")
    # VS Code evaluates the rule as a JavaScript regex without flags, so \w is ASCII-only.
    pattern = re.compile(key[1:-1], re.ASCII)

    template = 'python -m sherlock_aa360 "<export>" --report-level <high-level|detailed|pad> --output-dir "<shared workspace>"'
    agent = (root / ".github" / "agents" / "sherlock.agent.md").read_text(encoding="utf-8")
    skill = (root / ".github" / "skills" / "aa360-bot-documentation" / "SKILL.md").read_text(encoding="utf-8")
    assert f"`{template}`" in agent
    assert f"`{template.replace('<high-level|detailed|pad>', 'high-level')}`" in skill
    assert f"`{template.replace('<high-level|detailed|pad>', 'pad')}`" in skill
    brief = 'python -m sherlock_aa360 "<export>" --design-brief --output-dir "<shared workspace>"'
    assert f"`{brief}`" in agent
    assert f"`{brief}`" in skill

    export = r"C:\Users\analyst\Downloads\Export.20261028_105316.bxr019 (1).zip"
    workspace = r"P:\PRD\Robo Program\Bot Sharefiles\AS\Projects"
    commands = {
        level: template.replace("<export>", export).replace("<high-level|detailed|pad>", level).replace("<shared workspace>", workspace)
        for level in (*generator.REPORT_LEVELS, "pad")
    }
    for command in commands.values():
        assert pattern.search(command), command
    assert pattern.search(brief.replace("<export>", export).replace("<shared workspace>", workspace))
    command = commands["high-level"]
    for unsafe in (
        command.replace("--report-level high-level", "--design-brief --report-level high-level"),
        command + '; "EXIT=$LASTEXITCODE"',
        command + " | Out-File log.txt",
        "cd C:\\Temp; " + command,
        command.replace(workspace, workspace + '"; Remove-Item -Recurse C:\\Data; "'),
        command.replace(workspace, "$(Remove-Item C:\\Data)"),
        command.replace(workspace, "`$env:TEMP"),
        command.replace(workspace, "\u201d; Remove-Item C:\\Data; \u201c"),
        command.replace(workspace, "\\\\server\\share/../other"),
        command.replace("--output-dir", "--output"),
        command.replace("high-level", "summary"),
    ):
        assert not pattern.search(unsafe), unsafe


def menu_node(value: str) -> dict:
    node = recorder_node()
    node["attributes"] = [
        node["attributes"][0],
        {"name": "menuAction", "value": typed("SELECTITEMBYTEXT")},
        {"name": "value", "value": typed(value)},
    ]
    return node


def test_opposing_menu_branches_do_not_become_one_navigation_path(tmp_path: Path) -> None:
    condition = action_node("If", "if")
    condition["children"] = [menu_node("Add")]
    alternate = action_node("If", "else")
    alternate["children"] = [menu_node("Modify")]
    condition["branches"] = [alternate]
    model = single_bot_model(tmp_path, [condition])
    stages = generator.build_detailed_process_stages(model.bots[0], model)
    assert len(stages) == 2
    assert "Add" in stages[0].detail
    assert "Modify" not in stages[0].detail
    assert "Modify" in stages[1].detail
    assert "Add" not in stages[1].detail
    assert "deposit" not in generator.bot_purpose(model.bots[0], model).casefold()
    assert any("Else" in stage.context for stage in stages)


def test_email_address_control_does_not_invent_deposit_business_intent(tmp_path: Path) -> None:
    node = recorder_node()
    node["attributes"][0]["value"]["uiObject"]["criteria"]["Name"]["value"] = typed("Email Address")
    model = single_bot_model(tmp_path, [node])
    action = model.bots[0].actions[0]
    assert generator.recorder_semantic_category(action) == "desktop-continuation"
    assert "deposit" not in generator.bot_purpose(model.bots[0], model).casefold()
    assert "Email Address" in generator.build_detailed_process_stages(model.bots[0], model)[0].title


def test_applications_are_identified_per_action_without_merging_system_handoffs(tmp_path: Path) -> None:
    model = single_bot_model(tmp_path, [
        action_node("Application", "runApp", filePath="C:\\SAP\\sap.exe"),
        action_node("Application", "runApp", filePath="C:\\Chrome\\chrome.exe"),
    ])
    bot = model.bots[0]
    assert [generator.action_application(action, bot) for action in bot.actions] == ["SAP", "Google Chrome"]
    stages = generator.build_detailed_process_stages(bot, model)
    assert [stage.application for stage in stages] == ["SAP", "Google Chrome"]
    assert len(stages) == 2
    assert generator.known_desktop_applications("Email Address escaped shape") == []


def test_recorder_selector_window_and_sensitive_criterion_values_are_redacted() -> None:
    node = recorder_node()
    wrapper = node["attributes"][0]["value"]
    wrapper["uiObjectWindow"] = typed("password=WindowFixtureSecret")
    wrapper["uiObject"]["criteria"]["Name"]["value"] = typed("password=SelectorFixtureSecret")
    wrapper["uiObject"]["criteria"]["Password"] = {"enabled": True, "value": typed("TypedFixtureSecret")}
    rendered = repr(generator.compact_configs(node))
    assert "WindowFixtureSecret" not in rendered
    assert "SelectorFixtureSecret" not in rendered
    assert "TypedFixtureSecret" not in rendered
    assert "Password=[REDACTED]" in rendered
    assert "$window-1$" not in rendered


def test_exact_task_path_wins_over_duplicate_basename(tmp_path: Path) -> None:
    bots = [
        generator.Bot(tmp_path / name, f"Automation Anywhere\\Bots\\{folder}\\Child", {}, [])
        for folder, name in (("First", "first"), ("Second", "second"))
    ]
    assert generator.match_bot_reference(bots[0].repo_path, bots, allow_basename=True) is bots[0]
    assert generator.match_bot_reference("Child", bots, allow_basename=True) is None


def test_manifest_renames_resolve_to_the_included_bot(tmp_path: Path) -> None:
    master = generator.Bot(
        tmp_path / "master", "Automation Anywhere\\Bots\\Fixture\\Master", {}, [],
    )
    child = generator.Bot(
        tmp_path / "child", "Automation Anywhere\\Bots\\Fixture\\NewChild", {}, [],
    )
    previous_name = "Automation Anywhere\\Bots\\Fixture\\OldChild"
    manifest = {"files": [
        {"path": master.repo_path, "contentType": "application/vnd.aa.taskbot", "scannedDependencies": [previous_name]},
        {"path": previous_name, "newPath": child.repo_path, "contentType": "application/vnd.aa.taskbot"},
    ]}
    edges, resources = generator.build_dependencies([master, child], manifest)
    assert edges == [generator.TaskEdge(master.key, child.key, "Depends on")]
    assert resources == []


def test_task_input_bindings_do_not_fabricate_extra_calls(tmp_path: Path) -> None:
    parent = single_bot_model(tmp_path, [
        action_node("TaskBot", "runTask", taskPath="Child", inputValue="Other"),
    ]).bots[0]
    child = generator.Bot(tmp_path / "child", "Automation Anywhere\\Bots\\Fixture\\Child", {}, [])
    other = generator.Bot(tmp_path / "other", "Automation Anywhere\\Bots\\Fixture\\Other", {}, [])
    edges, _ = generator.build_dependencies([parent, child, other], {})
    assert [(edge.source, edge.target) for edge in edges] == [(parent.key, child.key)]
    nested = action_node("TaskBot", "runTask")
    nested["attributes"] = [{
        "name": "taskbot",
        "value": {
            "type": "TASKBOT", "taskbotFile": typed(child.repo_path),
            "taskbotInput": {"type": "DICTIONARY", "dictionary": [{"key": "inputValue", "value": typed("Other")}]},
        },
    }]
    parent.actions = generator.flatten_actions([nested])
    edges, _ = generator.build_dependencies([parent, child, other], {})
    assert [(edge.source, edge.target) for edge in edges] == [(parent.key, child.key)]


@pytest.mark.parametrize("package,command", [
    ("Application", "runApp"),
    ("Application", "run"),
    ("Script", "execute"),
    ("File", "read"),
])
def test_generic_file_paths_do_not_prove_task_calls(package: str, command: str) -> None:
    node = action_node(package, command, filePath="repository:///Automation%20Anywhere/Bots/Fixture/Child")
    action = generator.flatten_actions([node])[0]
    assert generator.task_reference_values(action) == []


@pytest.mark.parametrize("field", [
    "taskbot", "taskPath", "botPath", "taskbotFile", "taskFile", "botFile", "taskName", "botName",
])
def test_task_specific_fields_remain_task_references(field: str) -> None:
    node = action_node("Extension", "invoke", **{field: "AbsentByName"})
    action = generator.flatten_actions([node])[0]
    assert generator.task_reference_values(action) == ["AbsentByName"]


@pytest.mark.parametrize("package,command", [
    ("TaskBot", "runTask"),
    ("Bot", "execute"),
    ("Extension", "executeTask"),
    ("Extension", "runBot"),
])
def test_file_path_on_task_specific_commands_remains_supported(package: str, command: str) -> None:
    node = action_node(package, command, filePath="AbsentByName")
    action = generator.flatten_actions([node])[0]
    assert generator.task_reference_values(action) == ["AbsentByName"]


@pytest.mark.parametrize("field", ["taskbotFile", "taskFile", "botFile", "taskPath", "botPath"])
def test_explicit_taskbot_values_do_not_require_call_command_names(field: str) -> None:
    node = action_node("Extension", "invoke")
    node["attributes"] = [{
        "name": "taskbot",
        "value": {
            "type": "TASKBOT",
            field: typed("AbsentByName"),
            "taskbotInput": {
                "type": "DICTIONARY",
                "dictionary": [{"key": "taskPath", "value": typed("NotACall")}],
            },
            "taskbotOutput": {"taskPath": typed("NotAnOutputCall")},
        },
    }, {
        "name": "parameters",
        "value": {"taskPath": typed("NotAParameterCall")},
    }]
    action = generator.flatten_actions([node])[0]
    assert generator.task_reference_values(action) == ["AbsentByName"]


def test_disabled_catch_and_else_task_references_remain_dependencies(tmp_path: Path) -> None:
    disabled = action_node("TaskBot", "runTask", taskPath="Child")
    disabled["disabled"] = True
    catch = action_node("ErrorHandler", "catch")
    catch["children"] = [action_node("TaskBot", "runTask", taskPath="MissingCatchTask")]
    alternate = action_node("If", "else")
    alternate["children"] = [action_node("TaskBot", "runTask", taskPath="MissingElseTask")]
    condition = action_node("If", "if")
    condition["branches"] = [alternate]
    parent = single_bot_model(tmp_path, [disabled, catch, condition]).bots[0]
    child = generator.Bot(tmp_path / "child", "Automation Anywhere\\Bots\\Fixture\\Child", {}, [])

    edges, resources = generator.build_dependencies([parent, child], {})

    assert edges == [generator.TaskEdge(parent.key, child.key, "Calls")]
    assert set(resources) == {
        generator.ResourceEdge(parent.key, name, "Unresolved task/subtask reference")
        for name in ("MissingCatchTask", "MissingElseTask")
    }


@pytest.mark.parametrize("level", generator.REPORT_LEVELS)
def test_program_launches_do_not_create_task_edges_or_warnings(tmp_path: Path, level: str) -> None:
    root = tmp_path / "source"
    repo_root = "Automation Anywhere\\Bots\\Fixture"
    parent_repo = f"{repo_root}\\Main"
    child_repo = f"{repo_root}\\Current Child"
    old_child_repo = f"{repo_root}\\Old Child"
    missing = "MissingRealTask"
    program_paths = [
        "file://taskkill",
        "file:///P:/PRD/ASIS/Menu-Cache/Master%20Trusts%20-%20menu-cache/IDP",
    ]
    nodes = []
    for path in program_paths:
        node = action_node("Application", "runApp")
        node["attributes"] = [{"name": "filePath", "value": {"type": "FILE", "string": path}}]
        nodes.append(node)
    nodes.extend([
        action_node("TaskBot", "runTask", taskPath=missing),
        action_node("TaskBot", "runTask", taskPath="repository:///Automation%20Anywhere/Bots/Fixture/Old%20Child"),
    ])
    write_bot(root / parent_repo, nodes)
    included = [child_repo, f"{repo_root}\\Other\\Current Child", f"{repo_root}\\taskkill", f"{repo_root}\\IDP"]
    for repo_path in included:
        write_bot(root / repo_path, [])
    resource = f"{repo_root}\\FixtureSettings.json"
    (root / "manifest.json").write_text(json.dumps({"files": [
        {"path": parent_repo, "contentType": "application/vnd.aa.taskbot", "manualDependencies": [resource]},
        {"path": old_child_repo, "newPath": child_repo, "contentType": "application/vnd.aa.taskbot"},
        {"path": resource, "contentType": "application/json"},
    ]}), encoding="utf-8")
    original_bytes = (root / parent_repo).read_bytes()

    model = generator.load_export(root, generator.PreparedInput(root, None))
    parent = model.bot_by_key[generator.normalize_reference(parent_repo)]
    assert model.task_edges == [generator.TaskEdge(parent.key, generator.normalize_reference(child_repo), "Calls")]
    assert set(model.resources) == {
        generator.ResourceEdge(parent.key, missing, "Unresolved task/subtask reference"),
        generator.ResourceEdge(parent.key, resource, "Manual dependency"),
    }
    assert all(generator.task_reference_values(action) == [] for action in parent.actions[:2])
    assert (root / parent_repo).read_bytes() == original_bytes
    output = tmp_path / f"launch-{level}.docx"
    generator.write_document(model, output, level)
    assert generator.validate_document(model, output, level) == []
    document = Document(output)
    warnings = [p.text for p in document.paragraphs if p.text.startswith("Unresolved task/subtask reference:")]
    assert warnings == [
        f"Unresolved task/subtask reference: {missing}. "
        "This bot was not resolved in the export; no actions have been invented."
    ]
    if level == "detailed":
        rows = "\n".join(p.text for p in document.paragraphs if p.style.name == "AA360 Action")
        assert all(path in rows for path in program_paths)


def test_cached_raw_bots_recompute_program_launch_and_missing_task_classification(tmp_path: Path) -> None:
    archive = tmp_path / "fixture.zip"
    repo_path = "Automation Anywhere\\Bots\\Fixture\\Main"
    launch = action_node("Application", "runApp")
    launch["attributes"] = [{"name": "filePath", "value": {"type": "FILE", "string": "file://taskkill"}}]
    call = action_node("TaskBot", "runTask")
    call["attributes"] = [{
        "name": "taskbot",
        "value": {"type": "TASKBOT", "taskbotFile": typed("MissingRealTask")},
    }]
    data = {"nodes": [launch, call], "variables": []}
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("manifest.json", json.dumps({
            "files": [{"path": repo_path, "contentType": "application/vnd.aa.taskbot"}],
        }))
        zipped.writestr(repo_path.replace("\\", "/"), json.dumps(data, indent=2))
    original_bytes = archive.read_bytes()
    models = []
    for cache_hit in (False, True):
        with generator.prepare_input(archive, cache_dir=tmp_path / "cache") as prepared:
            model = generator.load_export(archive, prepared)
        assert model.cache_hit is cache_hit
        assert model.bots[0].data == data
        assert model.task_edges == []
        assert model.resources == [
            generator.ResourceEdge(model.bots[0].key, "MissingRealTask", "Unresolved task/subtask reference"),
        ]
        assert archive.read_bytes() == original_bytes
        models.append(model)
    assert models[0].fingerprint == models[1].fingerprint
    assert models[1].selected_bytes_read < models[0].selected_bytes_read
    assert models[0].bots[0].definition_bytes() == models[1].bots[0].definition_bytes()


def test_missing_manifest_tasks_and_short_action_targets_are_unresolved(tmp_path: Path) -> None:
    parent = single_bot_model(tmp_path, [
        action_node("TaskBot", "runTask", taskPath="AbsentByName"),
    ]).bots[0]
    missing = "Automation Anywhere\\Bots\\Fixture\\AbsentByManifest"
    manifest = {"files": [
        {"path": parent.repo_path, "contentType": "application/vnd.aa.taskbot", "manualDependencies": [missing]},
        {"path": missing, "contentType": "application/vnd.aa.taskbot"},
    ]}
    edges, resources = generator.build_dependencies([parent], manifest)
    assert edges == []
    assert {(resource.target, resource.kind) for resource in resources} == {
        ("AbsentByName", "Unresolved task/subtask reference"),
        (missing, "Unresolved task/subtask reference"),
    }


def test_self_calls_and_cycles_are_retained_without_recursive_expansion(tmp_path: Path) -> None:
    parent = single_bot_model(tmp_path, [action_node("TaskBot", "runTask", taskPath="Main Bot")]).bots[0]
    edges, resources = generator.build_dependencies([parent], {})
    assert edges == [generator.TaskEdge(parent.key, parent.key, "Calls")]
    assert resources == []
