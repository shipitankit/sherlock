import json
import os
import zipfile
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
    assert image_count == 3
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
