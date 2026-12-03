#!/usr/bin/env python3
"""Generate one compact Word document for a single- or multi-bot AA360 export."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import html as html_lib
import json
import math
import os
import re
import sys
import urllib.parse
import zipfile
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Iterator

from sherlock_aa360.diagrams import DiagramPage, inspect_svg, rasterize_svg
from sherlock_aa360.maps import (
    MAX_PAGE_HEIGHT,
    MIN_FONT_SIZE,
    PAGE_WIDTH,
    SYSTEM_KIND_LABELS,
    FlowStep,
    MapItem,
    MapLink,
    MapPage,
    PlatformBot,
    SystemNode,
    architecture_map_pages,
    process_flow_pages,
    system_architecture_pages,
)

try:
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:
    print(
        "Missing dependency. Install with: python -m pip install --user python-docx pillow\n"
        f"Details: {exc}",
        file=sys.stderr,
    )
    raise SystemExit(3) from exc

INVALID_XML_CHARS = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")
SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(password|passwd|pwd|client_secret|access_token|refresh_token|api[_-]?key)\s*([=:])\s*([^;\s,&]+)"
)
SENSITIVE_KEYS = {
    "password",
    "passwd",
    "pwd",
    "secret",
    "clientsecret",
    "accesstoken",
    "refreshtoken",
    "apikey",
    "privatekey",
}
CORE_NODE_KEYS = {
    "uid",
    "commandName",
    "packageName",
    "disabled",
    "children",
    "branches",
    "attributes",
    "returnTo",
    "returns",
}
BINARY_SUFFIXES = {
    ".jar",
    ".zip",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".xlsm",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".dll",
    ".exe",
}
CALL_PATTERN = re.compile(r"(?i)(run|execute|task|subtask|bot)")
PARSER_VERSION = "2026.12.03"
REPORT_LEVELS = ("high-level", "detailed")
CACHE_SCHEMA = "sherlock-aa360-cache/v1"
EVIDENCE_SCHEMA = "sherlock-aa360-evidence/v1"
DEFAULT_MAX_JSON_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_ZIP_ENTRIES = 100_000
DEFAULT_MAX_COMPRESSION_RATIO = 500.0
DESIGN_SCHEMA = "sherlock-map-design/v1"
DESIGN_BRIEF_SCHEMA = "sherlock-map-brief/v1"
PHASE_KINDS = ("process", "decision", "loop", "subtask")
MAX_PHASE_TITLE = 70
MAX_PHASE_SUMMARY = 160
MAX_SYSTEM_NAME = 48
MAX_SYSTEM_DETAIL = 200
MAX_FLOW_LABEL = 90
MAX_EXECUTIVE_SUMMARY = 1400
MAX_PROCESS_OVERVIEW = 2400
MAX_BOT_PURPOSE = 600
MAX_PHASE_NARRATIVE = 700
MAX_FINDING_TITLE = 90
MAX_FINDING_DETAIL = 600
MAX_FINDINGS = 12
# narrative key -> (sub-heading, evidence required)
NARRATIVE_LISTS = {
    "inputs": ("Inputs", True),
    "outputs": ("Outputs", True),
    "business_rules": ("Business rules", True),
    "controls": ("Controls", True),
    "risks": ("Risks and failure points", True),
    "improvements": ("Improvement suggestions", False),
    "ai_opportunities": ("Where AI can improve this automation", False),
}
NARRATIVE_SECTIONS = (
    ("Inputs, Outputs and Business Rules", ("inputs", "outputs", "business_rules")),
    ("Controls, Risks and Improvements", ("controls", "risks", "improvements")),
    ("AI Opportunities", ("ai_opportunities",)),
)
BRIEF_REDACTIONS = ("secrets", "strict")
GENERIC_STAGE_TITLES = frozenset({
    "Execute business rules",
    "Initialise runtime values",
    "Read or update database",
    "Send notifications",
    "Handle exceptions",
})
STRUCTURAL_PACKAGES = frozenset({"If", "Loop", "ErrorHandler", "Step", "Comment"})


@dataclass
class Action:
    sequence: int
    hierarchy: str
    depth: int
    relation: str
    node: dict[str, Any]

    @property
    def package(self) -> str:
        return clean_text(self.node.get("packageName", "Unknown"))

    @property
    def command(self) -> str:
        return clean_text(self.node.get("commandName", "Unknown"))

    @property
    def enabled(self) -> bool:
        return not bool(self.node.get("disabled", False))


@dataclass
class Bot:
    path: Path
    repo_path: str
    data: dict[str, Any]
    actions: list[Action]
    source_bytes: bytes | None = field(default=None, repr=False)

    @property
    def name(self) -> str:
        return Path(self.repo_path.replace("\\", "/")).name or self.path.name

    @property
    def key(self) -> str:
        return normalize_reference(self.repo_path)

    def definition_bytes(self) -> bytes:
        return self.source_bytes if self.source_bytes is not None else self.path.read_bytes()


@dataclass(frozen=True)
class TaskEdge:
    source: str
    target: str
    kind: str
    evidence: str = field(compare=False, default="")


@dataclass(frozen=True)
class ResourceEdge:
    source: str
    target: str
    kind: str


@dataclass
class ExportModel:
    source: Path
    root: Path
    manifest_path: Path | None
    manifest: dict[str, Any]
    bots: list[Bot]
    task_edges: list[TaskEdge]
    resources: list[ResourceEdge]
    entries: list[str]
    generated_at: datetime
    input_mode: str = "folder"
    input_entries: int = 0
    selected_bytes_read: int = 0
    archive_uncompressed_bytes: int = 0
    fingerprint: str = ""
    cache_hit: bool = False

    @property
    def bot_by_key(self) -> dict[str, Bot]:
        return {bot.key: bot for bot in self.bots}


@dataclass
class PreparedInput:
    root: Path
    explicit_task: Path | None
    archive: Path | None = None
    cache_dir: Path | None = None
    use_cache: bool = True
    max_json_bytes: int = DEFAULT_MAX_JSON_BYTES


@dataclass
class ProcessStage:
    title: str
    detail: str
    application: str
    action_count: int
    category: str
    action_sequences: tuple[int, ...] = ()
    context: str = ""


def clean_text(value: Any) -> str:
    text = "" if value is None else str(value)
    return INVALID_XML_CHARS.sub("", text).replace("\r\n", "\n").replace("\r", "\n")


def humanize(value: Any) -> str:
    text = clean_text(value).replace("_", " ").replace(".", " ")
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:1].upper() + text[1:] if text else "Value"


def normalize_reference(value: Any) -> str:
    text = urllib.parse.unquote(clean_text(value)).strip().strip('"\'')
    text = text.replace("\\", "/")
    text = re.sub(r"(?i)^(repository|file):/+", "", text)
    text = re.sub(r"^[A-Za-z]:/", "", text)
    text = re.sub(r"/+", "/", text).strip("/")
    return text.casefold()


def is_sensitive_key(key: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", key.casefold())
    return normalized in SENSITIVE_KEYS


def is_encoded_blob(value: str, key_hint: str = "") -> bool:
    normalized_key = re.sub(r"[^a-z0-9]", "", key_hint.casefold())
    if normalized_key in {"blob", "htmlblob", "uiblob", "binarydata", "encodedobject"}:
        return True
    compact = re.sub(r"\s+", "", value)
    return len(compact) >= 500 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", compact) is not None


def html_to_plain_text(value: str) -> str:
    text = clean_text(value)
    text = re.sub(r"(?is)<(br|hr)\s*/?>", "\n", text)
    text = re.sub(r"(?is)</(p|div|li|tr|h[1-6])\s*>", "\n", text)
    text = re.sub(r"(?is)</(td|th)\s*>", " | ", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    lines = [re.sub(r"\s+", " ", line).strip(" |") for line in text.splitlines()]
    return " | ".join(line for line in lines if line)


def has_html_markup(value: str) -> bool:
    return re.search(r"(?is)<(?:html|body|div|p|table|tr|td|th|br|span|strong|b|i|ul|ol|li)\b", value) is not None


def sanitize(value: Any, key_hint: str = "") -> Any:
    reference = isinstance(value, dict) and value.get("type") in {"CREDENTIAL", "VARIABLE", "SESSION"}
    if is_sensitive_key(key_hint) and value not in (None, "", [], {}) and not reference:
        return "[REDACTED]"
    if isinstance(value, dict):
        # AA360 Credential Vault objects contain references, not secret values.
        return {key: sanitize(item, key) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize(item, key_hint) for item in value]
    if isinstance(value, str):
        if is_sensitive_key(key_hint) and value:
            return "[REDACTED]"
        if is_encoded_blob(value, key_hint):
            return "[binary UI metadata omitted]"
        readable = html_to_plain_text(value) if has_html_markup(value) else clean_text(value)
        return SECRET_ASSIGNMENT.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", readable)
    return value


def compact_value(value: Any, key_hint: str = "") -> str:
    value = sanitize(value, key_hint)
    if value is None:
        return "(not set)"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        text = re.sub(r"\s+", " ", value).strip()
        return text if text else '""'
    if isinstance(value, list):
        return "[" + "; ".join(compact_value(item, key_hint) for item in value) + "]"
    if not isinstance(value, dict):
        return clean_text(value)

    value_type = clean_text(value.get("type")).upper()
    if value_type == "CREDENTIAL" and isinstance(value.get("credential"), dict):
        credential = value["credential"]
        return (
            f'Credential "{clean_text(credential.get("name"))}" '
            f'(locker: "{clean_text(credential.get("lockerName"))}", '
            f'attribute: "{clean_text(credential.get("attributeName"))}")'
        )
    if value_type == "VARIABLE":
        return f'${clean_text(value.get("variableName"))}$'
    if value_type == "SESSION":
        session = compact_value(value.get("sessionName"), "sessionName")
        target = clean_text(value.get("sessionTarget"))
        return f"Session {session}" + (f" ({target})" if target else "")
    if value_type == "EXCEPTION":
        return clean_text(value.get("exceptionName")) or "Exception"
    if value_type == "ITERATOR":
        iterator = clean_text(value.get("iteratorName"))
        package = clean_text(value.get("packageName"))
        return f"{package} / {iterator}" if package else iterator
    for key in ("expression", "string", "number", "boolean", "variableName"):
        if key in value:
            return compact_value(value[key], key)

    parts = []
    for key, item in value.items():
        if key == "type" and len(value) > 1:
            continue
        parts.append(f"{humanize(key)}: {compact_value(item, key)}")
    return "{ " + "; ".join(parts) + " }"


def get_attribute(node: dict[str, Any], name: str) -> Any:
    for attribute in node.get("attributes", []) or []:
        if isinstance(attribute, dict) and attribute.get("name") == name:
            return attribute.get("value")
    return None


def action_attribute_map(node: dict[str, Any]) -> dict[str, Any]:
    return {
        clean_text(attribute.get("name")): attribute.get("value")
        for attribute in node.get("attributes", []) or []
        if isinstance(attribute, dict) and attribute.get("name")
    }


def typed_scalar(value: Any) -> str:
    if isinstance(value, dict):
        for key in ("expression", "string", "number", "boolean", "variableName"):
            item = value.get(key)
            if item not in (None, ""):
                if key == "boolean":
                    return "True" if bool(item) else "False"
                return re.sub(r"\s+", " ", clean_text(item)).strip()
    if value not in (None, "") and not isinstance(value, (dict, list)):
        return re.sub(r"\s+", " ", clean_text(value)).strip()
    return ""


def recorder_parts(node: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    attributes = action_attribute_map(node)
    wrapper = attributes.get("uiObject") if isinstance(attributes.get("uiObject"), dict) else {}
    ui_object = wrapper.get("uiObject") if isinstance(wrapper.get("uiObject"), dict) else {}
    criteria = ui_object.get("criteria") if isinstance(ui_object.get("criteria"), dict) else {}
    return attributes, wrapper, ui_object, criteria


def recorder_criterion(criteria: dict[str, Any], name: str) -> tuple[str, bool]:
    criterion = criteria.get(name)
    if not isinstance(criterion, dict):
        return "", False
    return typed_scalar(sanitize(criterion.get("value"), name)), bool(criterion.get("enabled"))


def recorder_target(criteria: dict[str, Any]) -> str:
    for name in ("Name", "ItemName", "Description", "ID", "Value", "Parent", "Class Name"):
        value, _ = recorder_criterion(criteria, name)
        if value:
            return value
    return ""


def recorder_action_code(attributes: dict[str, Any]) -> tuple[str, str]:
    for name in ("buttonAction", "menuAction", "textboxAction", "labelAction", "comboboxAction", "tableAction"):
        if name in attributes:
            return name, typed_scalar(attributes[name])
    return "action", "CAPTURE"


def readable_action_code(value: str) -> str:
    labels = {
        "LEFTCLICK": "Left click",
        "RIGHTCLICK": "Right click",
        "DOUBLECLICK": "Double click",
        "CLICK": "Click",
        "SETTEXT": "Set text",
        "GETPROPERTY": "Get property",
        "SELECTITEMBYTEXT": "Select item by text",
        "SELECTITEMBYINDEX": "Select item by index",
        "PRESS": "Press",
        "CAPTURE": "Capture",
    }
    return labels.get(value.upper(), humanize(value))


def recorder_control_label(value: Any) -> str:
    labels = {
        "BUTTON": "Button",
        "CHECKBOX": "Check box",
        "COMBOBOX": "Combo box",
        "LABEL": "Label",
        "LINK": "Link",
        "LISTBOX": "List box",
        "MENUBAR": "Menu bar",
        "RADIOBUTTON": "Radio button",
        "TABLE": "Table",
        "TEXTBOX": "Text box",
        "WINDOW": "Window",
    }
    text = clean_text(value).upper()
    return labels.get(text, humanize(value or "UI control"))


def recorder_action_summary(node: dict[str, Any]) -> str:
    attributes, _, ui_object, criteria = recorder_parts(node)
    control_type = recorder_control_label(ui_object.get("controlType"))
    target = recorder_target(criteria)
    action_name, action_code = recorder_action_code(attributes)
    action = readable_action_code(action_code)
    value = typed_scalar(sanitize(attributes.get("value")))
    quoted_target = f' "{target}"' if target else ""
    if action_name == "menuAction" and value:
        return f'Recorder: {action} "{value}" from {control_type}{quoted_target}'
    if action_name in ("textboxAction", "labelAction") and action_code.upper() == "GETPROPERTY" and value:
        return f'Recorder: Get property "{value}" from {control_type}{quoted_target}'
    return f"Recorder: {action} {control_type}{quoted_target}"


def recorder_configs(node: dict[str, Any]) -> list[tuple[str, str]]:
    attributes, wrapper, ui_object, criteria = recorder_parts(node)
    configs: list[tuple[str, str]] = []
    control_type = recorder_control_label(ui_object.get("controlType"))
    target = recorder_target(criteria)
    configs.append(("Control", control_type + (f' — "{target}"' if target else "")))

    window = typed_scalar(sanitize(wrapper.get("uiObjectWindow")))
    if window:
        configs.append(("Window", window))
    technology = clean_text(ui_object.get("technologyType"))
    if technology:
        technology_label = technology.replace("MS_ACTIVE_ACCESSIBILITY", "MS Active Accessibility")
        technology_label = technology_label.replace("UI_AUTOMATION", "UI Automation")
        configs.append(("Technology", humanize(technology_label)))
    browser = clean_text(ui_object.get("browserType"))
    if browser and browser not in ("UNKNOWN_BROWSER", "NONE"):
        configs.append(("Browser", humanize(browser)))

    enabled_selectors: list[str] = []
    metadata: list[str] = []
    metadata_names = ("Name", "ItemName", "Description", "ID", "Class Name", "Parent", "Value", "States", "Default Action", "Index")
    for name, criterion in criteria.items():
        if not isinstance(criterion, dict):
            continue
        value = typed_scalar(sanitize(criterion.get("value"), name))
        if value and criterion.get("enabled"):
            enabled_selectors.append(f"{name} = {value}")
    for name in metadata_names:
        value, enabled = recorder_criterion(criteria, name)
        if value and not enabled:
            metadata.append(f"{name} = {value}")
    if enabled_selectors:
        configs.append(("Enabled selector", "; ".join(enabled_selectors)))
    elif recorder_criterion(criteria, "Path")[0]:
        configs.append(("Selector path", recorder_criterion(criteria, "Path")[0]))
    if metadata:
        configs.append(("Additional target details", "; ".join(metadata)))

    action_name, action_code = recorder_action_code(attributes)
    configs.append(("Action", readable_action_code(action_code)))
    value = typed_scalar(attributes.get("value"))
    if value:
        value_label = "Value"
        if action_name == "menuAction":
            value_label = "Menu item"
        elif action_code.upper() == "SETTEXT":
            value_label = "Input text"
        elif action_code.upper() == "GETPROPERTY":
            value_label = "Property"
        configs.append((value_label, sanitize(value, value_label)))

    handled = {"uiObject", action_name, "value"}
    option_labels = {
        "runInBackground": "Run in background",
        "typeOfInput": "Input type",
        "wait": "Wait",
        "delay": "Input delay",
    }
    for name, value_object in attributes.items():
        if name in handled:
            continue
        rendered = compact_value(value_object, name)
        if name == "wait" and rendered not in ('""', "(not set)"):
            rendered += " seconds"
        configs.append((option_labels.get(name, humanize(name)), rendered))

    capture = ui_object.get("capture") if isinstance(ui_object.get("capture"), dict) else {}
    rectangle = capture.get("screenshotRectangle") if isinstance(capture.get("screenshotRectangle"), dict) else {}
    if rectangle:
        configs.append(
            (
                "Screen region",
                f'x={rectangle.get("x")}, y={rectangle.get("y")}, '
                f'width={rectangle.get("width")}, height={rectangle.get("height")}',
            )
        )
    if ui_object.get("isElevated"):
        configs.append(("Elevated application", "True"))
    if capture.get("securelyRecorded"):
        configs.append(("Secure recording", "True"))

    if "returnTo" in node:
        configs.append(("Assign result to", compact_value(node["returnTo"], "returnTo")))
    returns = node.get("returns")
    if isinstance(returns, dict):
        for name, value_object in returns.items():
            configs.append((f"Return {humanize(name)}", compact_value(value_object, name)))
    elif returns is not None:
        configs.append(("Returns", compact_value(returns, "returns")))
    for key, value_object in node.items():
        if key not in CORE_NODE_KEYS:
            configs.append((humanize(key), compact_value(value_object, key)))
    return [(name, str(sanitize(value, name))) for name, value in configs]


def compact_configs(node: dict[str, Any]) -> list[tuple[str, str]]:
    if node.get("packageName") == "Recorder" and get_attribute(node, "uiObject") is not None:
        return recorder_configs(node)
    configs: list[tuple[str, str]] = []
    for index, attribute in enumerate(node.get("attributes", []) or [], start=1):
        if isinstance(attribute, dict):
            name = clean_text(attribute.get("name", f"attribute{index}"))
            configs.append((humanize(name), compact_value(attribute.get("value"), name)))
        else:
            configs.append((f"Attribute {index}", compact_value(attribute)))
    if "returnTo" in node:
        configs.append(("Assign result to", compact_value(node["returnTo"], "returnTo")))
    returns = node.get("returns")
    if isinstance(returns, dict):
        for name, value in returns.items():
            configs.append((f"Return {humanize(name)}", compact_value(value, name)))
    elif returns is not None:
        configs.append(("Returns", compact_value(returns, "returns")))
    for key, value in node.items():
        if key not in CORE_NODE_KEYS:
            configs.append((humanize(key), compact_value(value, key)))
    return configs


def flatten_actions(nodes: Any) -> list[Action]:
    actions: list[Action] = []

    def visit(node: Any, hierarchy: str, depth: int, relation: str) -> None:
        if not isinstance(node, dict):
            return
        if not all(key in node for key in ("uid", "commandName", "packageName")):
            return
        actions.append(Action(len(actions) + 1, hierarchy, depth, relation, node))
        children = node.get("children", [])
        if isinstance(children, list):
            for index, child in enumerate(children, start=1):
                visit(child, f"{hierarchy}.{index}", depth + 1, "Child")
        branches = node.get("branches", [])
        if isinstance(branches, list):
            for index, branch in enumerate(branches, start=1):
                branch_name = branch.get("commandName", "Branch") if isinstance(branch, dict) else "Branch"
                visit(branch, f"{hierarchy}.B{index}", depth + 1, f"Branch: {branch_name}")

    if isinstance(nodes, list):
        for index, node in enumerate(nodes, start=1):
            visit(node, str(index), 0, "Top level")
    return actions


def repo_to_path(root: Path, repo_path: str) -> Path:
    decoded = urllib.parse.unquote(repo_path).replace("\\", "/")
    parts = [part for part in PurePosixPath(decoded).parts if part not in ("", ".", "..")]
    return root.joinpath(*parts)


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        if path.stat().st_size > 50_000_000:
            return None
        with path.open("r", encoding="utf-8-sig") as stream:
            value = json.load(stream)
        return value if isinstance(value, dict) else None
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def is_task_data(data: dict[str, Any] | None) -> bool:
    return bool(data is not None and isinstance(data.get("nodes"), list) and isinstance(data.get("variables", []), list))


def find_manifest(root: Path) -> Path | None:
    direct = root / "manifest.json"
    if direct.is_file():
        return direct
    candidates = sorted(root.rglob("manifest.json"), key=lambda path: len(path.parts))
    return candidates[0] if candidates else None


def default_cache_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "Sherlock" / "cache" if local else Path.home() / ".cache" / "sherlock"


def normalized_zip_name(value: str) -> str:
    decoded = urllib.parse.unquote(clean_text(value)).replace("\\", "/")
    return re.sub(r"/+", "/", decoded).lstrip("./").strip("/")


def zip_member_index(infos: list[zipfile.ZipInfo]) -> dict[str, zipfile.ZipInfo]:
    index: dict[str, zipfile.ZipInfo] = {}
    for info in infos:
        key = normalized_zip_name(info.filename).casefold()
        if key and key not in index:
            index[key] = info
    return index


def find_zip_manifest(infos: list[zipfile.ZipInfo]) -> zipfile.ZipInfo | None:
    candidates = [
        info
        for info in infos
        if not info.is_dir() and normalized_zip_name(info.filename).casefold().endswith("manifest.json")
    ]
    return min(candidates, key=lambda info: (len(PurePosixPath(normalized_zip_name(info.filename)).parts), len(info.filename))) if candidates else None


def validate_selected_zip_entry(info: zipfile.ZipInfo, max_bytes: int) -> None:
    if info.flag_bits & 0x1:
        raise ValueError(f"Selected archive entry is encrypted and cannot be read: {info.filename}")
    if info.file_size > max_bytes:
        raise ValueError(
            f"Selected JSON entry exceeds the {max_bytes / 1024 / 1024:.0f} MB safety limit: {info.filename}"
        )
    ratio = info.file_size / max(info.compress_size, 1)
    if ratio > DEFAULT_MAX_COMPRESSION_RATIO:
        raise ValueError(f"Suspicious compression ratio ({ratio:.0f}:1) for selected entry: {info.filename}")


def read_zip_bytes(zipped: zipfile.ZipFile, info: zipfile.ZipInfo, max_bytes: int) -> bytes:
    validate_selected_zip_entry(info, max_bytes)
    with zipped.open(info, "r") as stream:
        raw = stream.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"Selected archive entry exceeded its read limit: {info.filename}")
    return raw


def parse_json_bytes(raw: bytes, label: str) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON in selected archive entry: {label}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Selected JSON entry is not an object: {label}")
    return value


def resolve_zip_member(
    repo_path: str,
    member_index: dict[str, zipfile.ZipInfo],
    manifest_info: zipfile.ZipInfo | None,
) -> zipfile.ZipInfo | None:
    normalized = normalized_zip_name(repo_path).casefold()
    if not normalized:
        return None
    prefixes = [""]
    if manifest_info:
        parent = str(PurePosixPath(normalized_zip_name(manifest_info.filename)).parent)
        if parent not in ("", "."):
            prefixes.insert(0, parent + "/")
    for prefix in prefixes:
        candidate = (prefix + normalized).casefold()
        if candidate in member_index:
            return member_index[candidate]
    matches = [info for key, info in member_index.items() if key == normalized or key.endswith("/" + normalized)]
    return matches[0] if len(matches) == 1 else None


def potential_task_infos(
    infos: list[zipfile.ZipInfo],
    manifest: dict[str, Any],
    member_index: dict[str, zipfile.ZipInfo],
    manifest_info: zipfile.ZipInfo | None,
    max_json_bytes: int,
) -> list[zipfile.ZipInfo]:
    selected: dict[str, zipfile.ZipInfo] = {}
    for record in manifest_file_map(manifest).values():
        if record.get("contentType") != "application/vnd.aa.taskbot":
            continue
        for field_name in ("newPath", "path"):
            info = resolve_zip_member(clean_text(record.get(field_name)), member_index, manifest_info)
            if info:
                selected[normalized_zip_name(info.filename).casefold()] = info
                break
    for info in infos:
        name = normalized_zip_name(info.filename)
        suffix = PurePosixPath(name).suffix.casefold()
        if (
            not info.is_dir()
            and "automation anywhere/bots/" in name.casefold()
            and suffix in {"", ".json", ".atmx", ".bot"}
            and info.file_size <= max_json_bytes
        ):
            selected.setdefault(name.casefold(), info)
    return sorted(selected.values(), key=lambda item: normalized_zip_name(item.filename).casefold())


def archive_fingerprint(
    archive: Path,
    manifest_info: zipfile.ZipInfo | None,
    task_infos: list[zipfile.ZipInfo],
) -> str:
    stat = archive.stat()
    evidence = {
        "parser": PARSER_VERSION,
        "archive_name": archive.name,
        "archive_size": stat.st_size,
        "archive_mtime_ns": stat.st_mtime_ns,
        "manifest": (
            [manifest_info.filename, manifest_info.CRC, manifest_info.file_size, manifest_info.compress_size]
            if manifest_info
            else None
        ),
        "tasks": [
            [info.filename, info.CRC, info.file_size, info.compress_size]
            for info in task_infos
        ],
    }
    return hashlib.sha256(json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def load_cached_bots(cache_path: Path, fingerprint: str) -> list[tuple[str, dict[str, Any]]] | None:
    try:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if cached.get("schema") != CACHE_SCHEMA or cached.get("parser_version") != PARSER_VERSION:
        return None
    if cached.get("fingerprint") != fingerprint or not isinstance(cached.get("bots"), list):
        return None
    result = []
    for bot in cached["bots"]:
        if isinstance(bot, dict) and isinstance(bot.get("repo_path"), str) and is_task_data(bot.get("data")):
            result.append((bot["repo_path"], bot["data"]))
    return result or None


def save_cached_bots(
    cache_path: Path,
    fingerprint: str,
    bots: list[tuple[str, dict[str, Any]]],
) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": CACHE_SCHEMA,
        "parser_version": PARSER_VERSION,
        "fingerprint": fingerprint,
        "created": datetime.now().astimezone().isoformat(),
        "bots": [{"repo_path": repo_path, "data": data} for repo_path, data in bots],
    }
    temporary = cache_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(cache_path)


@contextlib.contextmanager
def prepare_input(
    source: Path,
    cache_dir: Path | None = None,
    use_cache: bool = True,
    max_json_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> Iterator[PreparedInput]:
    source = source.expanduser().resolve()
    if not source.exists():
        raise FileNotFoundError(f"AA360 export not found: {source}")
    if source.is_file() and zipfile.is_zipfile(source):
        yield PreparedInput(
            source,
            None,
            archive=source,
            cache_dir=(cache_dir or default_cache_dir()).expanduser().resolve(),
            use_cache=use_cache,
            max_json_bytes=max_json_bytes,
        )
        return
    if source.is_dir():
        manifest = find_manifest(source)
        yield PreparedInput(manifest.parent if manifest else source, None, cache_dir=cache_dir, use_cache=use_cache, max_json_bytes=max_json_bytes)
        return
    manifest = next((parent / "manifest.json" for parent in source.parents if (parent / "manifest.json").is_file()), None)
    yield PreparedInput(manifest.parent if manifest else source.parent, source, cache_dir=cache_dir, use_cache=use_cache, max_json_bytes=max_json_bytes)


def manifest_file_map(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for record in manifest.get("files", []) or []:
        if not isinstance(record, dict):
            continue
        for field_name in ("path", "newPath"):
            if record.get(field_name):
                result[normalize_reference(record[field_name])] = record
    return result


def discover_bots(root: Path, manifest: dict[str, Any], explicit_task: Path | None) -> list[Bot]:
    candidates: dict[Path, str] = {}
    records = manifest_file_map(manifest)
    for record in records.values():
        if record.get("contentType") == "application/vnd.aa.taskbot":
            for field_name in ("path", "newPath"):
                repo_path = clean_text(record.get(field_name))
                path = repo_to_path(root, repo_path)
                if repo_path and path.is_file():
                    candidates[path.resolve()] = repo_path
                    break
    if explicit_task and explicit_task.is_file():
        try:
            repo_path = str(explicit_task.relative_to(root))
        except ValueError:
            repo_path = explicit_task.name
        candidates[explicit_task.resolve()] = repo_path

    bots_root = root / "Automation Anywhere" / "Bots"
    search_root = bots_root if bots_root.is_dir() else root
    for path in search_root.rglob("*"):
        if not path.is_file() or path.suffix.casefold() in BINARY_SUFFIXES:
            continue
        if path.resolve() in candidates:
            continue
        data = read_json(path)
        if is_task_data(data):
            candidates[path.resolve()] = str(path.relative_to(root))

    bots: list[Bot] = []
    for path, repo_path in sorted(candidates.items(), key=lambda item: normalize_reference(item[1])):
        data = read_json(path)
        if is_task_data(data):
            bots.append(Bot(path, repo_path, data or {}, flatten_actions((data or {}).get("nodes", []))))
    if not bots:
        raise ValueError("No AA360 task-bot JSON definitions were found in the supplied export.")
    return bots


def iter_strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in ("children", "branches"):
                yield from iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_strings(item)


def match_bot_reference(
    value: str, bots: list[Bot], allow_basename: bool = False, *, aliases: dict[str, str] | None = None
) -> Bot | None:
    reference = normalize_reference(value)
    if not reference:
        return None
    by_key = {bot.key: bot for bot in bots}
    targets = {bot.key: bot.key for bot in bots}
    if aliases:
        targets.update(aliases)
    if reference in targets:
        return by_key.get(targets[reference])
    matches = {
        target for alias, target in targets.items()
        if reference.endswith("/" + alias) or alias.endswith("/" + reference)
    }
    if len(matches) == 1:
        return by_key[next(iter(matches))]
    if matches or not allow_basename:
        return None
    basename = reference.rsplit("/", 1)[-1]
    matches = {target for alias, target in targets.items() if basename == alias.rsplit("/", 1)[-1]}
    return by_key[next(iter(matches))] if len(matches) == 1 else None


def manifest_bot_aliases(bots: list[Bot], manifest: dict[str, Any]) -> dict[str, str]:
    aliases = {}
    for record in manifest.get("files", []) or []:
        if not isinstance(record, dict) or record.get("contentType") != "application/vnd.aa.taskbot":
            continue
        references = [clean_text(record.get(name)) for name in ("newPath", "path") if record.get(name)]
        target = next(
            (bot for reference in references if (bot := match_bot_reference(reference, bots)) is not None),
            None,
        )
        if target:
            for reference in references:
                aliases[normalize_reference(reference)] = target.key
    return aliases


def task_reference_values(action: Action) -> list[str]:
    names = {"taskbot", "taskpath", "botpath", "taskbotfile", "taskfile", "botfile", "taskname", "botname", "filepath"}
    task_command = re.search(r"(?i)(task|bot)", f"{action.package} {action.command}")
    references = []
    for name, value in action_attribute_map(action.node).items():
        normalized_name = re.sub(r"[^a-z]", "", name.casefold())
        if normalized_name not in names:
            continue
        if isinstance(value, dict) and value.get("type") == "TASKBOT":
            # Input/output bindings can contain arbitrary bot-like text; they are not calls.
            for field_name in ("taskbotFile", "taskFile", "botFile", "taskPath", "botPath"):
                reference = typed_scalar(value.get(field_name))
                if reference:
                    references.append(reference)
        elif normalized_name != "filepath" or task_command:
            # A generic file path (including Application: runApp) is not evidence of a task call.
            reference = typed_scalar(value)
            if reference:
                references.append(reference)
    return list(dict.fromkeys(references))


def build_dependencies(
    bots: list[Bot], manifest: dict[str, Any]
) -> tuple[list[TaskEdge], list[ResourceEdge]]:
    task_edges: dict[tuple[str, str], TaskEdge] = {}
    resources: set[ResourceEdge] = set()
    record_map = manifest_file_map(manifest)
    aliases = manifest_bot_aliases(bots, manifest)

    for bot in bots:
        record = record_map.get(bot.key, {})
        for field_name, kind in (
            ("manualDependencies", "Manual dependency"),
            ("manualDependenciesNewPaths", "Manual dependency"),
            ("scannedDependencies", "Scanned dependency"),
            ("scannedDependenciesNewPaths", "Scanned dependency"),
        ):
            for dependency in record.get(field_name, []) or []:
                target = match_bot_reference(clean_text(dependency), bots, allow_basename=True, aliases=aliases)
                if target:
                    task_edges[(bot.key, target.key)] = TaskEdge(bot.key, target.key, "Depends on", clean_text(dependency))
                else:
                    target_record = record_map.get(normalize_reference(dependency), {})
                    missing_task = target_record.get("contentType") == "application/vnd.aa.taskbot"
                    resources.add(ResourceEdge(
                        bot.key, clean_text(dependency),
                        "Unresolved task/subtask reference" if missing_task else kind,
                    ))

    for bot in bots:
        for action in bot.actions:
            for value in task_reference_values(action):
                target = match_bot_reference(value, bots, allow_basename=True, aliases=aliases)
                if target:
                    task_edges[(bot.key, target.key)] = TaskEdge(bot.key, target.key, "Calls", value)
                else:
                    resources.add(ResourceEdge(bot.key, clean_text(value), "Unresolved task/subtask reference"))

    # Include non-task files explicitly packaged with the export, excluding AA command-package JARs.
    task_keys = {bot.key for bot in bots}
    for key, record in record_map.items():
        if key not in task_keys and record.get("contentType") != "application/vnd.aa.taskbot":
            path = clean_text(record.get("path"))
            if not any(resource.target == path for resource in resources):
                resources.add(ResourceEdge("", path, "Included export file"))

    return sorted(task_edges.values(), key=lambda edge: (edge.source, edge.target)), sorted(
        resources, key=lambda edge: (edge.source, edge.target)
    )


def find_entries(bots: list[Bot], edges: list[TaskEdge]) -> list[str]:
    incoming = {edge.target for edge in edges}
    roots = [bot for bot in bots if bot.key not in incoming]
    if not roots:
        roots = bots[:1]
    roots.sort(
        key=lambda bot: (
            0 if re.search(r"(?i)(master|main|parent|orchestrator)", bot.name) else 1,
            bot.name.casefold(),
        )
    )
    return [bot.key for bot in roots]


def virtual_repo_path(info: zipfile.ZipInfo, manifest_info: zipfile.ZipInfo | None) -> str:
    name = normalized_zip_name(info.filename)
    marker = "automation anywhere/"
    index = name.casefold().find(marker)
    if index >= 0:
        name = name[index:]
    elif manifest_info:
        parent = str(PurePosixPath(normalized_zip_name(manifest_info.filename)).parent)
        if parent not in ("", ".") and name.casefold().startswith((parent + "/").casefold()):
            name = name[len(parent) + 1 :]
    return name.replace("/", "\\")


def load_zip_export(source: Path, prepared: PreparedInput) -> ExportModel:
    selected_bytes = 0
    with zipfile.ZipFile(source, "r", allowZip64=True) as zipped:
        infos = zipped.infolist()
        if len(infos) > DEFAULT_MAX_ZIP_ENTRIES:
            raise ValueError(
                f"Archive contains {len(infos):,} entries, above the {DEFAULT_MAX_ZIP_ENTRIES:,} safety limit."
            )
        member_index = zip_member_index(infos)
        manifest_info = find_zip_manifest(infos)
        manifest: dict[str, Any] = {}
        if manifest_info:
            raw_manifest = read_zip_bytes(zipped, manifest_info, prepared.max_json_bytes)
            selected_bytes += len(raw_manifest)
            manifest = parse_json_bytes(raw_manifest, manifest_info.filename)

        task_infos = potential_task_infos(
            infos,
            manifest,
            member_index,
            manifest_info,
            prepared.max_json_bytes,
        )
        if not task_infos:
            raise ValueError("No task-bot candidates were found in the AA360 archive.")
        fingerprint = archive_fingerprint(source, manifest_info, task_infos)
        cache_path = (prepared.cache_dir or default_cache_dir()) / f"{fingerprint}.json"
        cached = load_cached_bots(cache_path, fingerprint) if prepared.use_cache else None
        cache_hit = cached is not None
        loaded: list[tuple[str, dict[str, Any], bytes]] = []

        if cached:
            for repo_path, data in cached:
                canonical = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                loaded.append((repo_path, data, canonical))
        else:
            declared_paths = {
                normalize_reference(record.get("newPath") or record.get("path"))
                for record in manifest_file_map(manifest).values()
                if record.get("contentType") == "application/vnd.aa.taskbot"
            }
            for info in task_infos:
                raw = read_zip_bytes(zipped, info, prepared.max_json_bytes)
                selected_bytes += len(raw)
                try:
                    data = parse_json_bytes(raw, info.filename)
                except ValueError:
                    candidate_path = virtual_repo_path(info, manifest_info)
                    if normalize_reference(candidate_path) in declared_paths:
                        raise
                    continue
                if is_task_data(data):
                    canonical = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                    loaded.append((virtual_repo_path(info, manifest_info), data, canonical))
            if not loaded:
                raise ValueError("No valid AA360 task-bot JSON definitions were found in the archive.")
            if prepared.use_cache:
                save_cached_bots(cache_path, fingerprint, [(repo_path, data) for repo_path, data, _ in loaded])

        bots = [
            Bot(
                Path(repo_path),
                repo_path,
                data,
                flatten_actions(data.get("nodes", [])),
                source_bytes=raw,
            )
            for repo_path, data, raw in sorted(loaded, key=lambda item: normalize_reference(item[0]))
        ]
        task_edges, resources = build_dependencies(bots, manifest)
        return ExportModel(
            source=source,
            root=source,
            manifest_path=Path(manifest_info.filename) if manifest_info else None,
            manifest=manifest,
            bots=bots,
            task_edges=task_edges,
            resources=resources,
            entries=find_entries(bots, task_edges),
            generated_at=datetime.now().astimezone(),
            input_mode="zip-stream",
            input_entries=len(infos),
            selected_bytes_read=selected_bytes,
            archive_uncompressed_bytes=sum(info.file_size for info in infos),
            fingerprint=fingerprint,
            cache_hit=cache_hit,
        )


def load_export(source: Path, prepared: PreparedInput) -> ExportModel:
    if prepared.archive:
        return load_zip_export(source, prepared)
    manifest_path = find_manifest(prepared.root)
    manifest = read_json(manifest_path) if manifest_path else {}
    manifest = manifest or {}
    bots = discover_bots(prepared.root, manifest, prepared.explicit_task)
    task_edges, resources = build_dependencies(bots, manifest)
    return ExportModel(
        source=source,
        root=prepared.root,
        manifest_path=manifest_path,
        manifest=manifest,
        bots=bots,
        task_edges=task_edges,
        resources=resources,
        entries=find_entries(bots, task_edges),
        generated_at=datetime.now().astimezone(),
        input_mode="task-file" if prepared.explicit_task else "folder",
        fingerprint=hashlib.sha256(
            "|".join(f"{bot.repo_path}:{hashlib.sha256(bot.definition_bytes()).hexdigest()}" for bot in bots).encode("utf-8")
        ).hexdigest(),
    )


PACKAGE_LABELS = {
    "DataTable": "Data table",
    "Database": "Database",
    "Datetime": "Datetime",
    "Email": "Email",
    "ErrorHandler": "Error handler",
    "Excel_MS": "Excel advanced",
    "LogToFile": "Log to file",
    "MessageBox": "Message box",
}
COMMAND_LABELS = {
    "assignToNumber": "Assign",
    "emailConnect": "Connect",
    "SendMailV2": "Send email",
    "closeEmail": "Disconnect",
    "insertUpdateDelete": "Insert/Update/Delete",
    "sqlQuery": "Read using SQL query",
    "OpenSpreadsheet": "Open spreadsheet",
    "CloseSpreadsheet": "Close spreadsheet",
    "GetMultipleCells": "Get multiple cells",
    "GetSingleCell": "Get single cell",
    "GetSingleCellAddress": "Get cell address",
    "SetCell": "Set cell",
    "SetCellFormula": "Set cell formula",
    "SwitchToSheet": "Switch to worksheet",
    "CreateWorksheet": "Create worksheet",
    "DeleteSpreadsheet": "Delete spreadsheet",
    "DeleteCells": "Delete cells",
    "SaveAs": "Save as",
    "GoToCell": "Go to cell",
    "getWorksheetNames": "Get worksheet names",
    "getNumberOfRows": "Get number of rows",
    "writeDataTableToWorksheet": "Write data table to worksheet",
    "loop.commands.start": "For each / Loop",
    "loop.commands.break": "Break",
    "loop.commands.continue": "Continue",
    "logToFile": "Log to file",
    "messageBox": "Display message box",
}


def action_title(action: Action) -> str:
    package = PACKAGE_LABELS.get(action.package, humanize(action.package))
    command = COMMAND_LABELS.get(action.command, humanize(action.command))
    if action.package == "Recorder":
        return recorder_action_summary(action.node)
    if action.package == "Step" and action.command == "step":
        return f"Step {compact_value(get_attribute(action.node, 'title'), 'title')}"
    if action.package == "Comment":
        return f"Comment {compact_value(get_attribute(action.node, 'comment'), 'comment')}"
    if action.package == "ErrorHandler" and action.command == "catch":
        return f"Error handler: Catch {compact_value(get_attribute(action.node, 'exceptionType'), 'exceptionType')}"
    if action.package == "If" and action.command == "else":
        return "Else"
    return f"{package}: {command}"


def simple_typed_value(value: Any) -> str:
    if isinstance(value, dict):
        for key in ("string", "expression", "number", "variableName"):
            if key in value:
                return re.sub(r"\s+", " ", clean_text(value[key])).strip()
    return ""


def derive_phases(bot: Bot, edges: list[TaskEdge]) -> list[str]:
    phases: list[str] = []
    outgoing = {edge.target for edge in edges if edge.source == bot.key}
    bot_by_target = {target: target.rsplit("/", 1)[-1] for target in outgoing}

    for action in bot.actions:
        return_text = json.dumps(action.node.get("returnTo", {}), ensure_ascii=False).casefold()
        if "stage" in return_text:
            for attribute_name in ("sourceString", "source", "value"):
                phase = simple_typed_value(get_attribute(action.node, attribute_name))
                if phase and phase not in phases:
                    phases.append(phase)
                    break
        if action.package == "Step":
            title = simple_typed_value(get_attribute(action.node, "title"))
            if title and title not in phases:
                phases.append(title)
        if CALL_PATTERN.search(f"{action.package} {action.command}"):
            for value in iter_strings(action.node):
                reference = normalize_reference(value)
                for target, target_name in bot_by_target.items():
                    if (
                        reference == target
                        or reference.endswith("/" + target)
                        or target.endswith("/" + reference)
                        or reference.rsplit("/", 1)[-1] == target.rsplit("/", 1)[-1]
                    ):
                        call_phase = f"Run subtask: {target_name}"
                        if call_phase not in phases:
                            phases.append(call_phase)

    if len(phases) < 3:
        category_map = {
            "Datetime": "Initialise runtime values",
            "String": "Initialise runtime values",
            "Number": "Execute calculations",
            "Boolean": "Execute business rules",
            "Folder": "Prepare files and folders",
            "File": "Prepare files and folders",
            "Excel_MS": "Process workbook data",
            "DataTable": "Transform tabular data",
            "Database": "Read or update database",
            "Email": "Send notifications",
            "ErrorHandler": "Handle exceptions",
        }
        for action in bot.actions:
            category = category_map.get(action.package, "Execute business rules")
            if not phases or phases[-1] != category:
                phases.append(category)

    deduplicated: list[str] = []
    for phase in phases:
        phase = re.sub(r"\s+", " ", phase).strip()
        if phase and phase not in deduplicated:
            deduplicated.append(phase)
    if len(deduplicated) > 18:
        hidden = len(deduplicated) - 17
        deduplicated = deduplicated[:16] + [f"Additional processing stages ({hidden})"] + [deduplicated[-1]]
    return ["Start"] + deduplicated + ["End"]


def load_font(size: int, bold: bool = False) -> Any:
    candidates = [
        Path("C:/Windows/Fonts/seguisb.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()


def wrap_text(draw: Any, text: str, font: Any, max_width: int) -> list[str]:
    lines: list[str] = []
    words = clean_text(text).replace("_", "_ ").split()
    current = ""
    for word in words:
        if draw.textbbox((0, 0), word, font=font)[2] > max_width:
            chunks: list[str] = []
            chunk = ""
            for character in word:
                candidate_chunk = chunk + character
                if chunk and draw.textbbox((0, 0), candidate_chunk, font=font)[2] > max_width:
                    chunks.append(chunk)
                    chunk = character
                else:
                    chunk = candidate_chunk
            if chunk:
                chunks.append(chunk)
            if current:
                lines.append(current)
                current = ""
            lines.extend(chunks[:-1])
            word = chunks[-1]
        candidate = f"{current} {word}".strip()
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [""]


def draw_arrow(draw: Any, start: tuple[int, int], end: tuple[int, int], color: str = "#7F8C8D", width: int = 7) -> None:
    draw.line((start, end), fill=color, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    size = 17
    left = (end[0] - size * math.cos(angle - math.pi / 6), end[1] - size * math.sin(angle - math.pi / 6))
    right = (end[0] - size * math.cos(angle + math.pi / 6), end[1] - size * math.sin(angle + math.pi / 6))
    draw.polygon((end, left, right), fill=color)


def process_map_image(bot: Bot, edges: list[TaskEdge]) -> BytesIO:
    phases = derive_phases(bot, edges)
    columns = 4
    rows = math.ceil(len(phases) / columns)
    width = 1800
    top, box_width, box_height, gap_x, gap_y = 140, 360, 115, 70, 70
    exception_present = any(action.package == "ErrorHandler" and action.command == "catch" for action in bot.actions)
    height = top + rows * (box_height + gap_y) + (300 if exception_present else 90)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    title_font, box_font, small_font = load_font(43, True), load_font(26, True), load_font(22)
    title = f"{bot.name} — PROCESS MAP"
    title_width = draw.textbbox((0, 0), title, font=title_font)[2]
    draw.text(((width - title_width) / 2, 35), title, font=title_font, fill="#17365D")

    positions: list[tuple[int, int]] = []
    for row in range(rows):
        indexes = list(range(row * columns, min((row + 1) * columns, len(phases))))
        columns_for_row = range(len(indexes)) if row % 2 == 0 else range(len(indexes) - 1, -1, -1)
        for local_column in columns_for_row:
            positions.append((75 + local_column * (box_width + gap_x), top + row * (box_height + gap_y)))

    for index, (phase, (x, y)) in enumerate(zip(phases, positions), start=1):
        terminal = phase in ("Start", "End")
        fill, outline = ("#D9EAD3", "#70AD47") if terminal else ("#D9EAF7", "#5B9BD5")
        draw.rounded_rectangle((x, y, x + box_width, y + box_height), radius=18, fill=fill, outline=outline, width=4)
        draw.ellipse((x + 12, y + 12, x + 60, y + 60), fill=outline)
        draw.text((x + 36, y + 36), str(index), font=small_font, fill="white", anchor="mm")
        lines = wrap_text(draw, phase, box_font, box_width - 90)
        text_y = y + (box_height - len(lines) * 32) / 2
        for line in lines:
            draw.text((x + 72, text_y), line, font=box_font, fill="#1F1F1F")
            text_y += 32

    for index in range(len(positions) - 1):
        x1, y1 = positions[index]
        x2, y2 = positions[index + 1]
        if y1 == y2:
            start = (x1 + box_width, y1 + box_height // 2) if x2 > x1 else (x1, y1 + box_height // 2)
            end = (x2, y2 + box_height // 2) if x2 > x1 else (x2 + box_width, y2 + box_height // 2)
        else:
            start = (x1 + box_width // 2, y1 + box_height)
            end = (x2 + box_width // 2, y2)
        draw_arrow(draw, start, end)

    if exception_present:
        panel_y = top + rows * (box_height + gap_y) + 10
        draw.rounded_rectangle((70, panel_y, width - 70, panel_y + 210), radius=20, fill="#FFF5F5", outline="#C00000", width=4)
        draw.text((95, panel_y + 18), "EXCEPTION PATH", font=load_font(29, True), fill="#A61C00")
        error_phases = ["Catch exception", "Write error log", "Send failure notification", "Update failure status / rethrow"]
        error_width, error_gap = 360, 55
        for index, label in enumerate(error_phases):
            x = 95 + index * (error_width + error_gap)
            y = panel_y + 70
            draw.rounded_rectangle((x, y, x + error_width, y + 105), radius=15, fill="#FCE8E6", outline="#C00000", width=3)
            lines = wrap_text(draw, label, box_font, error_width - 25)
            text_y = y + (105 - len(lines) * 32) / 2
            for line in lines:
                line_width = draw.textbbox((0, 0), line, font=box_font)[2]
                draw.text((x + (error_width - line_width) / 2, text_y), line, font=box_font, fill="#7F0000")
                text_y += 32
            if index < len(error_phases) - 1:
                draw_arrow(draw, (x + error_width, y + 52), (x + error_width + error_gap, y + 52), "#C00000", 6)

    stream = BytesIO()
    image.save(stream, "PNG", optimize=True)
    stream.seek(0)
    return stream


def task_graph_image(model: ExportModel) -> BytesIO:
    bot_by_key = model.bot_by_key
    outgoing: dict[str, list[str]] = defaultdict(list)
    for edge in model.task_edges:
        outgoing[edge.source].append(edge.target)
    levels: dict[str, int] = {key: 0 for key in model.entries}
    queue = deque(model.entries)
    while queue:
        source = queue.popleft()
        for target in outgoing.get(source, []):
            if target not in levels:
                levels[target] = levels[source] + 1
                queue.append(target)
    fallback_level = max(levels.values(), default=0) + 1
    for bot in model.bots:
        levels.setdefault(bot.key, fallback_level)
    grouped: dict[int, list[str]] = defaultdict(list)
    for key, level in levels.items():
        grouped[level].append(key)
    for values in grouped.values():
        values.sort(key=lambda key: bot_by_key[key].name.casefold())

    max_level = max(grouped, default=0)
    max_rows = max((len(values) for values in grouped.values()), default=1)
    box_width, box_height, x_gap, y_gap = 330, 105, 110, 65
    width = max(1800, 180 + (max_level + 1) * (box_width + x_gap))
    height = max(700, 190 + max_rows * (box_height + y_gap))
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    title_font, box_font, small_font = load_font(44, True), load_font(26, True), load_font(21)
    title = "AA360 END-TO-END BOT / SUBTASK MAP"
    title_width = draw.textbbox((0, 0), title, font=title_font)[2]
    draw.text(((width - title_width) / 2, 35), title, font=title_font, fill="#17365D")
    positions: dict[str, tuple[int, int]] = {}
    for level in range(max_level + 1):
        keys = grouped.get(level, [])
        total_height = len(keys) * box_height + max(0, len(keys) - 1) * y_gap
        start_y = 145 + max(0, (height - 190 - total_height) // 2)
        x = 80 + level * (box_width + x_gap)
        for row, key in enumerate(keys):
            positions[key] = (x, start_y + row * (box_height + y_gap))

    for edge in model.task_edges:
        if edge.source not in positions or edge.target not in positions:
            continue
        x1, y1 = positions[edge.source]
        x2, y2 = positions[edge.target]
        color = "#2F5597" if edge.kind == "Calls" else "#7F8C8D"
        draw_arrow(draw, (x1 + box_width, y1 + box_height // 2), (x2, y2 + box_height // 2), color, 6)
        midpoint = ((x1 + box_width + x2) // 2, (y1 + y2 + box_height) // 2 - 20)
        draw.text(midpoint, edge.kind, font=small_font, fill=color, anchor="mm")

    entry_set = set(model.entries)
    for key, (x, y) in positions.items():
        bot = bot_by_key[key]
        is_entry = key in entry_set
        fill, outline = ("#D9EAD3", "#70AD47") if is_entry else ("#D9EAF7", "#5B9BD5")
        draw.rounded_rectangle((x, y, x + box_width, y + box_height), radius=18, fill=fill, outline=outline, width=4)
        label = ("ENTRY BOT\n" if is_entry else "SUBTASK / BOT\n") + bot.name
        lines = []
        for raw in label.splitlines():
            lines.extend(wrap_text(draw, raw, box_font, box_width - 30))
        text_y = y + (box_height - len(lines) * 30) / 2
        for line in lines:
            line_width = draw.textbbox((0, 0), line, font=box_font)[2]
            draw.text((x + (box_width - line_width) / 2, text_y), line, font=box_font, fill="#1F1F1F")
            text_y += 30

    stream = BytesIO()
    image.save(stream, "PNG", optimize=True)
    stream.seek(0)
    return stream


KNOWN_ACRONYMS = {
    "aa360": "AA360",
    "asis": "ASIS",
    "bpay": "BPAY",
    "csv": "CSV",
    "idps": "IDPS",
    "pdf": "PDF",
    "sql": "SQL",
}


def clean_business_label(value: str) -> str:
    text = urllib.parse.unquote(clean_text(value)).replace("_", " ").replace("-", " ")
    text = re.sub(r"(?i)\b(?:ver(?:sion)?|v)?\s*\d+(?:\.\d+)+\b", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    words = [KNOWN_ACRONYMS.get(word.casefold(), word) for word in text.split()]
    return " ".join(words)


def business_process_name(model: ExportModel) -> str:
    entry = model.bot_by_key[model.entries[0]] if model.entries else model.bots[0]
    parts = [part for part in entry.repo_path.replace("\\", "/").split("/") if part]
    candidate = parts[-2] if len(parts) > 1 else entry.name
    if candidate.casefold() in {"bots", "automation anywhere"}:
        candidate = entry.name
    label = clean_business_label(candidate)
    return label or clean_business_label(model.source.stem)


def bot_role(bot: Bot, model: ExportModel) -> str:
    if bot.key in model.entries:
        return "Entry / orchestration bot"
    incoming = sum(edge.target == bot.key for edge in model.task_edges)
    return "Shared subtask" if incoming > 1 else "Processing subtask"


def bot_purpose(bot: Bot, model: ExportModel) -> str:
    calls = [
        model.bot_by_key[edge.target].name
        for edge in model.task_edges
        if edge.source == bot.key and edge.kind == "Calls"
    ]
    evidence: list[str] = []
    if calls:
        evidence.append("Coordinate " + ", ".join(clean_business_label(name) for name in calls[:3]))
        if len(calls) > 3:
            evidence[-1] += f" and {len(calls) - 3} other included subtask(s)"
    active = [action for action in bot.actions if action.enabled]
    categories = {action_category(action) for action in active}
    for category, operation in (
        ("deposit-processing", "create or modify deposit records"),
        ("allocation", "allocate amounts to member accounts"),
        ("reporting", "generate or save application reports"),
    ):
        if category in categories:
            evidence.append(operation + " in " + desktop_application_for_bot(bot))
    tables = unique_ordered(
        match.group(1).strip("[]")
        for action in active if action.package == "Database"
        for match in re.finditer(
            r"(?i)\b(?:from|into|update)\s+([\w.\[\]]+)",
            typed_scalar(get_attribute(action.node, "query")),
        )
    )
    if tables:
        evidence.append("query or maintain " + ", ".join(tables[:2]))
    packages = {action.package for action in active}
    for package, operation in (
        ("CsvTxt", "process CSV input"),
        ("Excel_MS", "read or update workbook data"),
        ("Email", "handle configured email messages"),
        ("File", "manage process files"),
    ):
        if package in packages:
            evidence.append(operation)
    if "Recorder" in packages and not categories.intersection({"deposit-processing", "allocation", "reporting"}):
        evidence.append("interact with " + desktop_application_for_bot(bot))
    titles = unique_ordered(
        typed_scalar(get_attribute(action.node, "title"))
        for action in active if action.package == "Step"
    )
    if titles and not evidence:
        evidence.append("Perform " + "; ".join(titles[:2]))
    if evidence:
        return "; ".join(evidence[:4]).rstrip(".") + "."
    if not bot.actions:
        return f"No actions are included in {clean_business_label(bot.name)}."
    return f"Run the configured actions for {clean_business_label(bot.name)}; no more specific business purpose is evidenced."


def action_strings(action: Action) -> list[str]:
    return [clean_text(value) for value in iter_strings(action.node) if clean_text(value)]


def known_desktop_applications(text: str) -> list[str]:
    patterns = (
        (r"\basis(?:window|application|app)?\b", "ASIS"),
        (r"\bsap(?:logon)?\b", "SAP"),
        (r"\bsalesforce\b", "Salesforce"),
        (r"\bservice\s?now\b", "ServiceNow"),
        (r"\boracle\b", "Oracle"),
        (r"\b(?:chrome|googlechrome)\b", "Google Chrome"),
        (r"\b(?:msedge|edge|microsoftedge)\b", "Microsoft Edge"),
    )
    return [label for pattern, label in patterns if re.search(pattern, text, re.IGNORECASE)]


def desktop_application_for_bot(bot: Bot) -> str:
    desktop = [
        action for action in bot.actions
        if action.package in {"Recorder", "Application", "Window", "Keystrokes", "Screen"}
    ]
    applications = unique_ordered(
        app for action in desktop for app in known_desktop_applications(" ".join(action_strings(action)))
    )
    return "; ".join(applications) if applications else "Desktop business application"


def desktop_application_for_action(action: Action, bot: Bot) -> str:
    applications = known_desktop_applications(" ".join(action_strings(action)))
    if applications:
        return "; ".join(applications)
    window = ""
    if action.package == "Recorder":
        _, wrapper, _, _ = recorder_parts(action.node)
        window = typed_scalar(wrapper.get("uiObjectWindow"))
    if window:
        for candidate in reversed(bot.actions[:action.sequence - 1]):
            returned = typed_scalar(candidate.node.get("returnTo"))
            if returned and returned.strip("$") in window:
                applications = known_desktop_applications(" ".join(action_strings(candidate)))
                if applications:
                    return "; ".join(applications)
    inferred = desktop_application_for_bot(bot)
    return inferred if ";" not in inferred else "Desktop application (window not resolved)"


def recorder_semantic_category(action: Action) -> str:
    if action.package != "Recorder":
        return "desktop-continuation"
    attributes, _, _, criteria = recorder_parts(action.node)
    _, action_code = recorder_action_code(attributes)
    value = typed_scalar(attributes.get("value")).casefold()
    target = recorder_target(criteria).casefold()
    combined = f"{value} {target} {action_code.casefold()}"
    if any(term in combined for term in ("detailed allocation", ".pdf", "print report", "save report")):
        return "reporting"
    if "member allocation" in combined:
        return "allocation"
    if re.search(r"\bdeposits?\b", combined):
        return "deposit-processing"
    return "desktop-continuation"


def action_category(action: Action) -> str:
    package = action.package
    if package == "TaskBot" and "run" in action.command.casefold():
        return "subtask"
    if package == "Recorder":
        return recorder_semantic_category(action)
    if package in {"Application", "Window", "Keystrokes", "Screen", "Wait", "Delay"}:
        return "desktop-continuation"
    if package == "Database":
        return "database"
    if package == "Email" or package == "LegacyAutomation":
        return "email"
    if package == "Excel_MS":
        return "spreadsheet"
    if package in {"File", "Folder", "CsvTxt", "TextFile", "LogToFile"}:
        return "file-processing"
    if package in {"ErrorHandler", "A360ScreenRecorder", "Step", "Comment"}:
        return "support"
    return "logic"


def action_application(action: Action, bot: Bot) -> str:
    category = action_category(action)
    if category in {"deposit-processing", "allocation", "reporting", "desktop-continuation"}:
        return desktop_application_for_action(action, bot)
    if category == "database":
        server = typed_scalar(sanitize(get_attribute(action.node, "server")))
        return f"SQL Server ({server})" if server else "SQL database"
    if category == "email":
        return "Email / Outlook"
    if category == "spreadsheet":
        return "Microsoft Excel"
    if category == "file-processing":
        return "Shared drive / File system"
    return "Automation Anywhere 360"


def called_bot_for_action(action: Action, bot: Bot, model: ExportModel) -> Bot | None:
    if action_category(action) != "subtask":
        return None
    values = task_reference_values(action)
    aliases = manifest_bot_aliases(model.bots, model.manifest)
    for edge in model.task_edges:
        if edge.source != bot.key:
            continue
        target = model.bot_by_key[edge.target]
        for value in values:
            resolved = match_bot_reference(value, model.bots, allow_basename=True, aliases=aliases)
            if resolved and resolved.key == target.key:
                return target
    return None


def unique_ordered(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        value = re.sub(r"\s+", " ", clean_text(value)).strip()
        if value and value not in result:
            result.append(value)
    return result


def truncate_map_text(value: str, maximum: int = 190) -> str:
    text = re.sub(r"\s+", " ", str(sanitize(value))).strip()
    return text if len(text) <= maximum else text[: maximum - 1].rstrip() + "…"


def summarize_process_segment(
    category: str, actions: list[Action], bot: Bot, model: ExportModel
) -> ProcessStage:
    applications = unique_ordered(action_application(action, bot) for action in actions)
    application = next((app for app in applications if app != "Automation Anywhere 360"), applications[0])
    process = business_process_name(model)
    step_titles = unique_ordered(
        typed_scalar(get_attribute(action.node, "title")) for action in actions if action.package == "Step"
    )
    stage_assignments = []
    for action in actions:
        if "stage" in json.dumps(action.node.get("returnTo", {}), ensure_ascii=False).casefold():
            stage_assignments.extend(
                typed_scalar(get_attribute(action.node, name)) for name in ("sourceString", "source", "value")
            )
    explicit = unique_ordered(stage_assignments + step_titles)

    if category == "subtask":
        targets = unique_ordered(
            target.name for action in actions if (target := called_bot_for_action(action, bot, model)) is not None
        )
        reference = next((value for action in actions for value in task_reference_values(action)), "")
        target_name = targets[0] if targets else (display_path(reference) or "unresolved task reference")
        target_bot = next((candidate for candidate in model.bots if candidate.name == target_name), None)
        detail = bot_purpose(target_bot, model) if target_bot else "Referenced bot is not resolved in this export; its actions are not inferred."
        return ProcessStage(
            f"Run subtask: {clean_business_label(target_name)}",
            detail,
            "Automation Anywhere 360",
            len(actions),
            category,
        )

    if category in {"deposit-processing", "allocation", "reporting", "desktop-continuation"}:
        recorder_actions = [action for action in actions if action.package == "Recorder"]
        if not recorder_actions:
            if any(action.package == "Database" for action in actions):
                return summarize_process_segment("database", actions, bot, model)
            if any(action.package in {"Email", "LegacyAutomation"} for action in actions):
                return summarize_process_segment("email", actions, bot, model)
            if any(action.package == "TaskBot" and "run" in action.command.casefold() for action in actions):
                return summarize_process_segment("subtask", actions, bot, model)
            if any(action.package in {"File", "Folder", "CsvTxt", "TextFile", "LogToFile"} for action in actions):
                return summarize_process_segment("file-processing", actions, bot, model)
            packages = unique_ordered(action.package for action in actions if action.package not in {"If", "Loop", "ErrorHandler"})
            if explicit:
                title = explicit[0]
            elif "Application" in packages:
                title = f"Run the configured {application} command"
            elif "Screen" in packages or "Wait" in packages:
                title = f"Synchronize with the {application} screen state"
            elif "Window" in packages:
                title = f"Activate and manage the {application} window"
            elif "Delay" in packages:
                title = f"Wait for {application} processing to complete"
            else:
                title = f"Validate {process} conditions and continue processing"
            detail = "Execute " + ", ".join(packages[:5]) if packages else "Evaluate configured workflow conditions"
            return ProcessStage(title, detail, application, len(actions), "logic")
        menu_values: list[str] = []
        targets: list[str] = []
        input_values: list[str] = []
        action_codes: list[str] = []
        for action in recorder_actions:
            attributes, _, _, criteria = recorder_parts(action.node)
            action_name, action_code = recorder_action_code(attributes)
            action_codes.append(readable_action_code(action_code))
            value = typed_scalar(attributes.get("value"))
            if action_name == "menuAction" and value:
                menu_values.append(value)
            elif value:
                input_values.append(value)
            target = recorder_target(criteria)
            if target:
                targets.append(target)
        menus = unique_ordered(menu_values)
        target_values = unique_ordered(targets)
        if category == "allocation" or any("member allocation" in value.casefold() for value in menus):
            title = "Allocate deposit amounts to member accounts"
        elif category == "reporting" or any("detailed allocation" in value.casefold() for value in menus):
            title = "Generate and save detailed allocation reports"
        elif category == "deposit-processing" and any(value.casefold() == "add" for value in menus):
            title = f"Create the {process} deposit batch"
        elif category == "deposit-processing" and any(value.casefold() == "modify" for value in menus):
            title = f"Open and modify {process} deposit records"
        elif menus:
            title = "Navigate " + " → ".join(menus[:4])
        else:
            interactions = unique_ordered(recorder_action_summary(action.node).removeprefix("Recorder: ") for action in recorder_actions)
            title = interactions[0] if interactions else f"Interact with {application}"
        detail_parts = []
        if menus:
            detail_parts.append("Menu path: " + " → ".join(menus[:5]))
        if target_values:
            detail_parts.append("Controls: " + ", ".join(target_values[:4]))
        if input_values:
            detail_parts.append(f"Enter/read {len(input_values)} configured value(s)")
        detail_parts.append(f"{len(recorder_actions)} recorded UI interaction(s)")
        return ProcessStage(title, truncate_map_text(" • ".join(detail_parts)), application, len(actions), category)

    if category == "database":
        queries = [
            typed_scalar(get_attribute(action.node, "query"))
            for action in actions
            if typed_scalar(get_attribute(action.node, "query"))
        ]
        operations = unique_ordered(
            match.group(1).upper()
            for query in queries
            for match in [re.search(r"(?i)\b(select|insert|update|delete)\b", query)]
            if match
        )
        tables = unique_ordered(
            match.group(1).strip("[]")
            for query in queries
            for match in re.finditer(r"(?i)\b(?:from|into|update)\s+([\w.\[\]]+)", query)
        )
        table_text = ", ".join(tables[:2]) or "process database"
        operations_text = "/".join(operations) or "Connect/query"
        lower_tables = " ".join(tables).casefold()
        command_names = [action.command.casefold() for action in actions if action.package == "Database"]
        if not queries and any("disconnect" in command for command in command_names):
            title = "Close the SQL database session"
            detail = "Disconnect the configured database session after processing"
        elif not queries and any("connect" in command for command in command_names):
            title = f"Connect to {application}"
            detail = "Open the configured database session"
        else:
            if "botsrun" in lower_tables:
                title = "Register and update automation run status"
            elif "bpayidps" in lower_tables and operations == ["SELECT"]:
                title = "Load BPAY member and transaction totals"
            elif "bpayidps" in lower_tables and "INSERT" in operations:
                title = "Store BPAY member transaction records"
            elif "bpayidps" in lower_tables and "UPDATE" in operations:
                title = "Update BPAY batch and completion status"
            elif "bpayidps" in lower_tables and "DELETE" in operations:
                title = "Reset BPAY processing records"
            else:
                title = f"{operations_text.title()} {table_text}"
            detail = f"{operations_text} on {table_text}"
        return ProcessStage(title, detail, application, len(actions), category)

    if category == "email":
        subjects = unique_ordered(
            typed_scalar(get_attribute(action.node, "subject"))
            for action in actions
            if typed_scalar(get_attribute(action.node, "subject"))
        )
        source_strings = unique_ordered(
            typed_scalar(get_attribute(action.node, "sourceString"))
            for action in actions
            if typed_scalar(get_attribute(action.node, "sourceString"))
        )
        if subjects:
            title = f'Send notification: "{subjects[0]}"'
            detail = "Use the configured email subject and recipient settings"
        elif any("completed" in value.casefold() for value in source_strings):
            title = f"Prepare and send {process} completion email"
            detail = "Build recipients, subject, message body and output attachments"
        else:
            title = f"Prepare and send {process} notification"
            detail = "Assemble recipients, message content and process attachments"
        return ProcessStage(title, detail, application, len(actions), category)

    if category == "spreadsheet":
        paths = unique_ordered(
            typed_scalar(get_attribute(action.node, "filePath"))
            for action in actions
            if typed_scalar(get_attribute(action.node, "filePath"))
        )
        title = f"Process the {process} workbook"
        detail = f"Workbook: {PurePosixPath(paths[0].replace('\\', '/')).name}" if paths else "Read and transform workbook data"
        return ProcessStage(title, detail, application, len(actions), category)

    if category == "file-processing":
        paths = unique_ordered(
            typed_scalar(get_attribute(action.node, name))
            for action in actions
            for name in ("filePath", "folderPath", "path")
            if typed_scalar(get_attribute(action.node, name))
        )
        commands = " ".join(action.command.casefold() for action in actions)
        joined_paths = " ".join(paths).casefold()
        if "csv" in joined_paths or any(action.package == "CsvTxt" for action in actions):
            title = f"Process {process} CSV files"
        elif ".pdf" in joined_paths:
            title = f"Process {process} PDF files"
        elif "delete" in commands or "rename" in commands:
            title = "Rename or remove the processed input file"
        elif any(action.package == "LogToFile" for action in actions):
            title = "Write processing and error log entries"
        else:
            title = f"Prepare {process} files and folders"
        detail = f"Location: {truncate_map_text(paths[0], 130)}" if paths else "Use configured shared-drive locations"
        return ProcessStage(title, detail, application, len(actions), category)

    controls = [action for action in actions if action.package in {"If", "Loop", "ErrorHandler"}]
    result_names = unique_ordered(
        typed_scalar(action.node.get("returnTo")).strip("$") for action in actions
        if typed_scalar(action.node.get("returnTo"))
    )
    if explicit:
        title = explicit[0]
    elif result_names:
        title = "Set " + ", ".join(humanize(name) for name in result_names[:2])
    elif controls:
        control = controls[0]
        condition = get_attribute(control.node, "condition")
        condition_name = next(
            (value for value in iter_strings(condition) if value not in {"CONDITIONAL", "STRING", "BOOLEAN"}),
            "",
        )
        title = "Evaluate " + humanize(condition_name) if condition_name else action_title(control)
        if control.command.casefold() == "else":
            title = "Use the configured Else alternative"
    else:
        title = f"Prepare {process} runtime values"
    packages = unique_ordered(action.package for action in actions if action.package not in {"ErrorHandler", "If", "Loop"})
    detail = "Apply configured " + ", ".join(packages[:5]) + " operations" if packages else "Evaluate configured control flow"
    if result_names:
        detail = "Assign configured results to " + ", ".join(result_names[:4])
    return ProcessStage(title, detail, application, len(actions), category)


def exception_branch_prefixes(bot: Bot) -> list[str]:
    return [
        action.hierarchy
        for action in bot.actions
        if action.package == "ErrorHandler" and action.command.casefold() == "catch"
    ]


def is_exception_branch_action(action: Action, prefixes: list[str]) -> bool:
    return any(action.hierarchy == prefix or action.hierarchy.startswith(prefix + ".") for prefix in prefixes)


def process_action_context(action: Action, bot: Bot) -> str:
    labels = []
    for parent in bot.actions:
        if not (action.hierarchy == parent.hierarchy or action.hierarchy.startswith(parent.hierarchy + ".")):
            continue
        if parent.package == "If":
            branch = "Else" if parent.command.casefold() == "else" else "If"
            labels.append(f"{branch} action {parent.sequence}")
        elif parent.package == "Loop" and parent.command.casefold() == "loop.commands.start":
            labels.append(f"Loop action {parent.sequence}")
        elif parent.package == "ErrorHandler" and parent.command.casefold() in {"catch", "finally"}:
            labels.append(f"{parent.command.title()} action {parent.sequence}")
        if not parent.enabled and "Disabled (not executed)" not in labels:
            labels.append("Disabled (not executed)")
    return "; ".join(labels)


def process_segment_key(action: Action, bot: Bot) -> tuple[str, str]:
    category = action_category(action)
    if category == "subtask":
        return category, str(action.sequence)
    if category == "database":
        query = typed_scalar(get_attribute(action.node, "query"))
        match = re.search(r"(?i)\b(select|insert|update|delete)\b", query)
        tables = re.findall(r"(?i)\b(?:from|into|update)\s+([\w.\[\]]+)", query)
        return category, (match.group(1).casefold() + ":" + "|".join(tables).casefold()) if match else action.command
    if category == "file-processing":
        paths = " ".join(
            typed_scalar(get_attribute(action.node, name)) for name in ("filePath", "folderPath", "path")
        ).casefold()
        extension = next((suffix for suffix in (".csv", ".pdf", ".xlsx", ".txt") if suffix in paths), "")
        return category, extension
    return category, action_application(action, bot)


def build_detailed_process_stages(
    bot: Bot, model: ExportModel, *, exception: bool = False
) -> list[ProcessStage]:
    """Partition included evidence in source order, never merging to fit a canvas."""
    prefixes = exception_branch_prefixes(bot)
    selected = [
        action for action in bot.actions
        if is_exception_branch_action(action, prefixes) == exception
    ]
    segments: list[tuple[str, list[Action]]] = []
    current: list[Action] = []
    current_category = "logic"
    current_key = ("logic", "")
    current_branch = ""
    current_disabled = False
    desktop_categories = {"deposit-processing", "allocation", "reporting", "desktop-continuation"}
    for action in selected:
        category = action_category(action)
        context = process_action_context(action, bot)
        disabled = "Disabled (not executed)" in context
        branch = "; ".join(clause for clause in context.split("; ") if clause.startswith(("If ", "Else ")))
        key = process_segment_key(action, bot)
        explicit_boundary = action.package == "Step" or "stage" in json.dumps(action.node.get("returnTo", {})).casefold()
        if category == "desktop-continuation" and current_category in desktop_categories and key[1] == current_key[1]:
            category = current_category
            key = current_key
        substantive = category not in {"logic", "support"}
        boundary = (
            disabled != current_disabled
            or explicit_boundary
            or (substantive and key != current_key and current_category not in {"logic", "support"})
            or (substantive and branch != current_branch and current_category not in {"logic", "support"})
            or category == "subtask"
            or current_category == "subtask"
        )
        if current and boundary:
            segments.append((current_category, current))
            current, current_category = [], "logic"
        if substantive:
            current_category = category
            current_key = key
            current_branch = branch
        current_disabled = disabled
        current.append(action)
    if current:
        segments.append((current_category, current))

    stages = []
    for category, actions in segments:
        stage = summarize_process_segment(category, actions, bot, model)
        stage.title = str(sanitize(stage.title))
        stage.detail = str(sanitize(stage.detail))
        stage.application = str(sanitize(stage.application))
        titles = unique_ordered(
            typed_scalar(get_attribute(action.node, "title"))
            for action in actions if action.package == "Step"
        )
        if titles and category != "subtask":
            stage.title = str(sanitize(titles[0]))
        stage.action_sequences = tuple(action.sequence for action in actions)
        contexts = unique_ordered(process_action_context(action, bot) for action in actions)
        if len(contexts) == 1:
            stage.context = contexts[0]
        else:
            clauses = unique_ordered(clause for context in contexts for clause in context.split("; ") if clause)
            branches = [clause for clause in clauses if clause.startswith(("If ", "Else "))]
            loops = [clause for clause in clauses if clause.startswith("Loop ")]
            labels = []
            if branches:
                labels.append("Contains If/Else logic; see source rows")
            if loops:
                labels.append("Contains Loop logic; see source rows")
            if any("Disabled" in context for context in contexts):
                labels.append("Disabled (not executed)")
            stage.context = "; ".join(labels)
        stages.append(stage)
    return stages


def application_style(application: str) -> tuple[str, str, str]:
    lower = application.casefold()
    if "asis" in lower:
        return "#F4B183", "#C65911", "ASIS"
    if "sql" in lower or "database" in lower:
        return "#D9D2E9", "#674EA7", "SQL"
    if "email" in lower or "outlook" in lower:
        return "#D9EAF7", "#2F75B5", "MAIL"
    if "excel" in lower:
        return "#E2F0D9", "#548235", "XLS"
    if "file" in lower or "drive" in lower:
        return "#E2F0D9", "#70AD47", "FILE"
    if "automation anywhere" in lower or "aa360" in lower:
        return "#DDEBF7", "#4472C4", "AA"
    return "#DDEBF7", "#008C95", "APP"


def limited_lines(draw: Any, text: str, font: Any, width: int, maximum_lines: int) -> list[str]:
    lines = wrap_text(draw, text, font, width)
    if len(lines) <= maximum_lines:
        return lines
    lines = lines[:maximum_lines]
    last = lines[-1]
    while last and draw.textbbox((0, 0), last + "…", font=font)[2] > width:
        last = last[:-1]
    lines[-1] = last.rstrip() + "…"
    return lines


def draw_application_pill(
    draw: Any, x: int, y: int, application: str, font: Any, max_width: int = 390
) -> int:
    fill, outline, abbreviation = application_style(application)
    label = truncate_map_text(application, 42)
    text_width = min(draw.textbbox((0, 0), label, font=font)[2], max_width - 58)
    pill_width = min(max_width, text_width + 76)
    draw.rounded_rectangle((x, y, x + pill_width, y + 36), radius=18, fill=fill, outline=outline, width=2)
    draw.ellipse((x + 5, y + 4, x + 33, y + 32), fill=outline)
    draw.text((x + 19, y + 18), abbreviation, font=load_font(12, True), fill="white", anchor="mm")
    draw.text((x + 41, y + 8), label, font=font, fill="#1F1F1F")
    return pill_width


def detailed_exception_steps(bot: Bot) -> list[tuple[str, str]]:
    prefixes = exception_branch_prefixes(bot)
    branch_actions = [action for action in bot.actions if is_exception_branch_action(action, prefixes)]
    if not branch_actions:
        return []
    steps: list[tuple[str, str]] = [("Capture error step and message", "AA360")]
    if any(action.package in {"LogToFile", "TextFile", "File"} for action in branch_actions):
        steps.append(("Write configured error log", "FILE"))
    email_actions = [action for action in branch_actions if action.package == "Email"]
    if email_actions:
        subjects = unique_ordered(
            typed_scalar(get_attribute(action.node, "subject"))
            for action in email_actions
            if typed_scalar(get_attribute(action.node, "subject"))
        )
        label = f'Send failure email: "{subjects[0]}"' if subjects else "Notify support recipients"
        steps.append((truncate_map_text(label, 58), "MAIL"))
    if any(action.package == "Database" for action in branch_actions):
        steps.append(("Update failed run status in SQL", "SQL"))
    if any(action.package == "TaskBot" and "stop" in action.command.casefold() for action in branch_actions):
        steps.append(("Stop dependent task execution", "AA360"))
    elif any(action.package == "ErrorHandler" and action.command.casefold() == "throw" for action in branch_actions):
        steps.append(("Rethrow exception to caller", "AA360"))
    if len(steps) == 1:
        steps.append(("Exit through configured Catch path", "AA360"))
    return steps[:4]


def detailed_process_map_image(bot: Bot, model: ExportModel) -> BytesIO:
    stages = build_detailed_process_stages(bot, model)
    columns = 2
    rows = math.ceil(len(stages) / columns)
    width = 1900
    top, card_width, card_height, gap_x, gap_y = 260, 810, 190, 110, 70
    exception_steps = detailed_exception_steps(bot)
    has_exception = bool(exception_steps)
    height = top + rows * (card_height + gap_y) + (300 if has_exception else 100)
    image = Image.new("RGB", (width, height), "#F7F9FC")
    draw = ImageDraw.Draw(image)
    title_font, subtitle_font = load_font(44, True), load_font(25)
    stage_font, detail_font, small_font = load_font(28, True), load_font(20), load_font(16, True)

    title = f"{clean_business_label(bot.name)} — DETAILED PROCESS MAP"
    title_width = draw.textbbox((0, 0), title, font=title_font)[2]
    draw.text(((width - title_width) / 2, 28), title, font=title_font, fill="#17365D")
    process_label = f"Business process: {business_process_name(model)}"
    role_label = f"Bot role: {bot_role(bot, model)}"
    draw.text((90, 98), process_label, font=subtitle_font, fill="#2F5597")
    draw.text((90, 135), role_label, font=subtitle_font, fill="#595959")
    purpose_lines = limited_lines(draw, "Purpose: " + bot_purpose(bot, model), subtitle_font, 1680, 2)
    for index, line in enumerate(purpose_lines):
        draw.text((90, 172 + index * 31), line, font=subtitle_font, fill="#595959")

    positions: list[tuple[int, int]] = []
    for row in range(rows):
        indexes = list(range(row * columns, min((row + 1) * columns, len(stages))))
        order = range(len(indexes)) if row % 2 == 0 else range(len(indexes) - 1, -1, -1)
        for column in order:
            positions.append((85 + column * (card_width + gap_x), top + row * (card_height + gap_y)))

    for index in range(len(positions) - 1):
        x1, y1 = positions[index]
        x2, y2 = positions[index + 1]
        if y1 == y2:
            start = (x1 + card_width, y1 + card_height // 2) if x2 > x1 else (x1, y1 + card_height // 2)
            end = (x2, y2 + card_height // 2) if x2 > x1 else (x2 + card_width, y2 + card_height // 2)
        else:
            start = (x1 + card_width // 2, y1 + card_height)
            end = (x2 + card_width // 2, y2)
        draw_arrow(draw, start, end, "#5F6B73", 7)

    for index, (stage, (x, y)) in enumerate(zip(stages, positions), start=1):
        fill, outline, _ = application_style(stage.application)
        draw.rounded_rectangle((x + 8, y + 10, x + card_width + 8, y + card_height + 10), radius=22, fill="#D8DEE8")
        draw.rounded_rectangle((x, y, x + card_width, y + card_height), radius=22, fill="white", outline=outline, width=4)
        draw.rounded_rectangle((x, y, x + 18, y + card_height), radius=9, fill=outline)
        draw.ellipse((x + 32, y + 24, x + 88, y + 80), fill=outline)
        draw.text((x + 60, y + 52), str(index), font=load_font(22, True), fill="white", anchor="mm")
        title_lines = limited_lines(draw, stage.title, stage_font, card_width - 145, 2)
        for line_index, line in enumerate(title_lines):
            draw.text((x + 105, y + 22 + line_index * 34), line, font=stage_font, fill="#17365D")
        detail_y = y + 92
        detail_lines = limited_lines(draw, stage.detail, detail_font, card_width - 145, 2)
        for line_index, line in enumerate(detail_lines):
            draw.text((x + 105, detail_y + line_index * 26), line, font=detail_font, fill="#4A5560")
        draw_application_pill(draw, x + 105, y + card_height - 43, stage.application, load_font(15, True), 440)
        actions_label = f"{stage.action_count} action{'s' if stage.action_count != 1 else ''}"
        action_width = draw.textbbox((0, 0), actions_label, font=small_font)[2]
        draw.text((x + card_width - action_width - 24, y + card_height - 34), actions_label, font=small_font, fill="#6B7280")

    if has_exception:
        panel_y = top + rows * (card_height + gap_y) + 5
        draw.rounded_rectangle((80, panel_y, width - 80, panel_y + 230), radius=24, fill="#FFF5F5", outline="#C00000", width=4)
        draw.text((105, panel_y + 18), "EXCEPTION AND BUSINESS-CONTINUITY PATH", font=load_font(27, True), fill="#A61C00")
        error_gap, error_y = 55, panel_y + 75
        error_width = int((width - 210 - error_gap * (len(exception_steps) - 1)) / len(exception_steps))
        for index, (label, icon) in enumerate(exception_steps):
            x = 105 + index * (error_width + error_gap)
            draw.rounded_rectangle((x, error_y, x + error_width, error_y + 115), radius=17, fill="#FCE8E6", outline="#C00000", width=3)
            draw.ellipse((x + 16, error_y + 31, x + 68, error_y + 83), fill="#C00000")
            draw.text((x + 42, error_y + 57), icon, font=load_font(14, True), fill="white", anchor="mm")
            lines = limited_lines(draw, label, load_font(22, True), error_width - 100, 2)
            for line_index, line in enumerate(lines):
                draw.text((x + 84, error_y + 28 + line_index * 30), line, font=load_font(22, True), fill="#7F0000")
            if index < len(exception_steps) - 1:
                draw_arrow(draw, (x + error_width, error_y + 57), (x + error_width + error_gap, error_y + 57), "#C00000", 6)

    stream = BytesIO()
    image.save(stream, "PNG", optimize=True)
    stream.seek(0)
    return stream


def bot_applications(bot: Bot, model: ExportModel) -> list[str]:
    stages = build_detailed_process_stages(bot, model)
    return unique_ordered(stage.application for stage in stages)


def detailed_task_graph_image(model: ExportModel) -> BytesIO:
    bot_by_key = model.bot_by_key
    outgoing: dict[str, list[str]] = defaultdict(list)
    for edge in model.task_edges:
        outgoing[edge.source].append(edge.target)
    levels: dict[str, int] = {key: 0 for key in model.entries}
    queue = deque(model.entries)
    while queue:
        source = queue.popleft()
        for target in outgoing.get(source, []):
            if target not in levels:
                levels[target] = levels[source] + 1
                queue.append(target)
    fallback = max(levels.values(), default=0) + 1
    for bot in model.bots:
        levels.setdefault(bot.key, fallback)
    grouped: dict[int, list[str]] = defaultdict(list)
    for key, level in levels.items():
        grouped[level].append(key)
    for keys in grouped.values():
        keys.sort(key=lambda key: bot_by_key[key].name.casefold())

    max_level = max(grouped, default=0)
    max_rows = max((len(keys) for keys in grouped.values()), default=1)
    card_width, card_height, x_gap, y_gap = 470, 220, 125, 70
    width = max(1900, 180 + (max_level + 1) * (card_width + x_gap))
    height = max(850, 290 + max_rows * (card_height + y_gap))
    image = Image.new("RGB", (width, height), "#F7F9FC")
    draw = ImageDraw.Draw(image)
    title_font = load_font(44, True)
    title = f"{business_process_name(model)} — BOT ORCHESTRATION AND APPLICATION MAP"
    title_width = draw.textbbox((0, 0), title, font=title_font)[2]
    draw.text(((width - title_width) / 2, 30), title, font=title_font, fill="#17365D")
    draw.text(
        (90, 95),
        "Business flow: entry bot → processing subtasks → shared services and outputs",
        font=load_font(25),
        fill="#4A5560",
    )

    positions: dict[str, tuple[int, int]] = {}
    for level in range(max_level + 1):
        keys = grouped.get(level, [])
        total_height = len(keys) * card_height + max(0, len(keys) - 1) * y_gap
        start_y = 190 + max(0, (height - 250 - total_height) // 2)
        x = 80 + level * (card_width + x_gap)
        for row, key in enumerate(keys):
            positions[key] = (x, start_y + row * (card_height + y_gap))

    for edge in model.task_edges:
        if edge.source not in positions or edge.target not in positions:
            continue
        x1, y1 = positions[edge.source]
        x2, y2 = positions[edge.target]
        draw_arrow(draw, (x1 + card_width, y1 + card_height // 2), (x2, y2 + card_height // 2), "#4472C4", 7)
        midpoint = ((x1 + card_width + x2) // 2, (y1 + y2 + card_height) // 2 - 18)
        draw.rounded_rectangle((midpoint[0] - 38, midpoint[1] - 15, midpoint[0] + 38, midpoint[1] + 15), radius=12, fill="#EAF2F8")
        draw.text(midpoint, edge.kind, font=load_font(15, True), fill="#2F5597", anchor="mm")

    entry_set = set(model.entries)
    for key, (x, y) in positions.items():
        bot = bot_by_key[key]
        entry = key in entry_set
        outline = "#548235" if entry else "#4472C4"
        header_fill = "#E2F0D9" if entry else "#DDEBF7"
        draw.rounded_rectangle((x + 8, y + 10, x + card_width + 8, y + card_height + 10), radius=22, fill="#D8DEE8")
        draw.rounded_rectangle((x, y, x + card_width, y + card_height), radius=22, fill="white", outline=outline, width=4)
        draw.rounded_rectangle((x, y, x + card_width, y + 48), radius=20, fill=header_fill, outline=outline, width=2)
        role = "ENTRY BOT" if entry else ("SHARED SUBTASK" if sum(edge.target == key for edge in model.task_edges) > 1 else "SUBTASK")
        draw.text((x + 20, y + 14), role, font=load_font(17, True), fill=outline)
        name_lines = limited_lines(draw, clean_business_label(bot.name), load_font(26, True), card_width - 35, 2)
        for index, line in enumerate(name_lines):
            draw.text((x + 20, y + 62 + index * 31), line, font=load_font(26, True), fill="#17365D")
        purpose_lines = limited_lines(draw, bot_purpose(bot, model), load_font(18), card_width - 35, 2)
        purpose_y = y + 126
        for index, line in enumerate(purpose_lines):
            draw.text((x + 20, purpose_y + index * 23), line, font=load_font(18), fill="#4A5560")
        apps = bot_applications(bot, model)
        pill_x = x + 20
        for app in apps[:2]:
            pill_x += draw_application_pill(draw, pill_x, y + card_height - 42, app, load_font(13, True), 205) + 8
        action_label = f"{len(bot.actions)} actions"
        action_width = draw.textbbox((0, 0), action_label, font=load_font(14, True))[2]
        draw.text((x + card_width - action_width - 18, y + card_height - 31), action_label, font=load_font(14, True), fill="#6B7280")

    stream = BytesIO()
    image.save(stream, "PNG", optimize=True)
    stream.seek(0)
    return stream


def add_page_number(paragraph: Any) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("Page ")
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    for element in (begin, instruction, end):
        run._r.append(element)


def shade_action(paragraph: Any, fill: str, border: str) -> None:
    properties = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    properties.append(shading)
    borders = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "18")
    left.set(qn("w:space"), "5")
    left.set(qn("w:color"), border)
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "4")
    bottom.set(qn("w:space"), "2")
    bottom.set(qn("w:color"), "D9E2F3")
    borders.extend((left, bottom))
    properties.append(borders)


def action_colors(action: Action) -> tuple[str, str]:
    if not action.enabled:
        return "E7E6E6", "7F7F7F"
    if action.package == "ErrorHandler":
        return "FCE8E6", "C00000"
    if action.package == "Step":
        return "FFF2CC", "ED7D31"
    if action.package == "If":
        return "FFF7E6", "F4B183"
    if action.package == "Loop":
        return "F3E8FF", "8064A2"
    if action.package == "Comment":
        return "FFFBE6", "BF9000"
    return "F8FAFC", "5B9BD5"


def display_path(path: str) -> str:
    return urllib.parse.unquote(clean_text(path)).replace("\\", "/")


def summarize_resources(resources: list[ResourceEdge]) -> list[str]:
    grouped: dict[tuple[str, str], list[str]] = defaultdict(list)
    for resource in resources:
        path = display_path(resource.target)
        normalized = PurePosixPath(path)
        grouped[(str(normalized.parent), normalized.suffix.casefold() or "file")].append(path)

    summaries: list[str] = []
    for (parent, suffix), paths in sorted(grouped.items()):
        if len(paths) >= 4:
            file_type = suffix.lstrip(".").upper() if suffix != "file" else "resource"
            summaries.append(f"{len(paths)} {file_type} files under {parent}")
        else:
            summaries.extend(paths)
    return summaries


def strict_bundle_value(name: str, value: str) -> str:
    normalized_name = re.sub(r"[^a-z0-9]", "", name.casefold())
    if normalized_name == "resource":
        if " under " in value:
            return value.split(" under ", 1)[0] + " under [REPOSITORY FOLDER REDACTED]"
        return PurePosixPath(display_path(value)).name or "[RESOURCE]"
    if any(term in normalized_name for term in ("email", "address", "mailbox", "recipient", "replyto", "cc", "bcc")):
        return "[EMAIL REDACTED]" if value not in ('""', "(not set)") else value
    if any(term in normalized_name for term in ("server", "hostname", "connectionstring")):
        return "[SERVER REDACTED]" if value not in ('""', "(not set)") else value
    if "query" in normalized_name or normalized_name in {"sql", "statement"}:
        return "[SQL REDACTED]" if value not in ('""', "(not set)") else value
    text = re.sub(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", "[EMAIL REDACTED]", value)
    text = re.sub(r"(?i)(?:file:/+)?[A-Z]:[\\/][^|;\n]+", "[LOCAL PATH REDACTED]", text)
    text = re.sub(r"\\\\[^\\\s]+\\[^|;\n]+", "[UNC PATH REDACTED]", text)
    text = re.sub(r"(?i)repository:/+[^|;\n]+", "[REPOSITORY PATH REDACTED]", text)
    text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "[IP REDACTED]", text)
    return text


def strict_bundle_application(value: str) -> str:
    return re.sub(r"(?i)(SQL Server)\s*\([^)]*\)", r"\1 ([SERVER REDACTED])", value)


def write_evidence_bundle(model: ExportModel, output: Path, redaction: str = "strict") -> None:
    strict = redaction == "strict"
    bot_by_key = model.bot_by_key
    bots_payload = []
    for bot in model.bots:
        stages = build_detailed_process_stages(bot, model)
        actions = []
        for action in bot.actions:
            configs = [
                {
                    "name": name,
                    "value": strict_bundle_value(name, value) if strict else value,
                }
                for name, value in compact_configs(action.node)
            ]
            actions.append(
                {
                    "sequence": action.sequence,
                    "hierarchy": action.hierarchy,
                    "depth": action.depth,
                    "relation": action.relation,
                    "status": "enabled" if action.enabled else "disabled",
                    "title": action_title(action),
                    "configuration": configs,
                }
            )
        bots_payload.append(
            {
                "name": bot.name,
                "role": bot_role(bot, model),
                "purpose": bot_purpose(bot, model),
                "applications": [
                    strict_bundle_application(value) if strict else value
                    for value in bot_applications(bot, model)
                ],
                "action_count": len(bot.actions),
                "stages": [
                    {
                        "sequence": index,
                        "title": stage.title,
                        "detail": strict_bundle_value("detail", stage.detail) if strict else stage.detail,
                        "application": strict_bundle_application(stage.application) if strict else stage.application,
                        "action_count": stage.action_count,
                    }
                    for index, stage in enumerate(stages, start=1)
                ],
                "actions": actions,
            }
        )

    unresolved = [
        resource.target
        for resource in model.resources
        if resource.kind == "Unresolved task/subtask reference"
    ]
    payload = {
        "schema": EVIDENCE_SCHEMA,
        "parser_version": PARSER_VERSION,
        "created": datetime.now().astimezone().isoformat(),
        "source": model.source.name,
        "source_fingerprint": model.fingerprint,
        "redaction": redaction,
        "summary": {
            "input_mode": model.input_mode,
            "archive_entries": model.input_entries,
            "archive_uncompressed_bytes": model.archive_uncompressed_bytes,
            "selected_bytes_read": model.selected_bytes_read,
            "cache_hit": model.cache_hit,
            "bot_count": len(model.bots),
            "action_count": sum(len(bot.actions) for bot in model.bots),
            "entry_bots": [bot_by_key[key].name for key in model.entries],
            "relationship_count": len(model.task_edges),
            "resource_dependency_count": len(model.resources),
        },
        "relationships": [
            {
                "source": bot_by_key[edge.source].name,
                "relationship": edge.kind,
                "target": bot_by_key[edge.target].name,
            }
            for edge in model.task_edges
        ],
        "resource_summary": [
            strict_bundle_value("resource", value) if strict else value
            for value in summarize_resources(model.resources)
        ],
        "unresolved_task_references": [
            PurePosixPath(display_path(value)).name if strict else value
            for value in unresolved
        ],
        "bots": bots_payload,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def bot_identifiers(model: ExportModel) -> dict[str, str]:
    ordered = list(dict.fromkeys([*model.entries, *(bot.key for bot in model.bots)]))
    return {key: f"B{index:02d}" for index, key in enumerate(ordered, 1)}


# --- Map design: business phases and solution architecture -------------------------------------
#
# A design groups each bot's actions into business phases and names the systems the bots use.
# Sherlock derives a deterministic design from explicit evidence; a chat model may instead author
# one from a strictly redacted brief. Either way the design must pass the same evidence checks.


@dataclass
class Phase:
    key: str
    label: str
    title: str
    summary: str
    systems: tuple[str, ...]
    sequences: tuple[int, ...]
    kind: str = "process"
    exception: bool = False
    narrative: str = ""


@dataclass(frozen=True)
class Finding:
    title: str
    detail: str
    evidence: str = ""


@dataclass(frozen=True)
class Narrative:
    """Report prose written by the chat model and checked by Sherlock."""
    executive_summary: tuple[str, ...]
    process_overview: tuple[str, ...]
    purposes: dict[str, str]
    findings: dict[str, tuple[Finding, ...]]


@dataclass(frozen=True)
class SystemSpec:
    key: str
    name: str
    kind: str
    detail: str


@dataclass(frozen=True)
class SystemFlow:
    bot: str
    system: str
    label: str


@dataclass
class MapDesign:
    origin: str
    phases: dict[str, list[Phase]]
    systems: list[SystemSpec]
    flows: list[SystemFlow]
    diagrams: dict[str, list[DiagramPage]] = field(default_factory=dict)
    narrative: Narrative | None = None

    def pages(self, scope: str, caption: str) -> list[MapPage] | None:
        """Model-authored pages for a map scope, or None when Sherlock must draw it."""
        selected = self.diagrams.get(scope)
        if not selected:
            return None
        return [
            MapPage(BytesIO(page.png), f"{caption} | sheet {index} of {len(selected)}", page.inspection.keys, (),
                    math.floor(page.inspection.minimum_font_size), page.inspection.width, page.inspection.height)
            for index, page in enumerate(selected, 1)
        ]


class MapDesignError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def action_system_kinds(action: Action) -> tuple[str, ...]:
    package = action.package
    kinds: list[str] = []
    if package == "Database":
        kinds.append("database")
    elif package.startswith("Excel") or package == "GoogleSheets":
        kinds.append("spreadsheet")
    elif package in {"File", "Folder", "CsvTxt", "TextFile", "LogToFile", "Pdf", "PDF"}:
        kinds.append("file-store")
    elif package in {"Email", "Outlook", "Office365Outlook", "Microsoft365Outlook", "Gmail"}:
        kinds.append("email")
    elif package in {"Recorder", "Application", "Window", "Keystrokes", "Screen", "Mouse"}:
        kinds.append("desktop-app")
    elif package == "Browser":
        kinds.append("web-app")
    elif package in {"RESTWebServices", "Rest", "SOAPWebService", "Http"}:
        kinds.append("api")
    if '"CREDENTIAL"' in json.dumps(action.node.get("attributes", []), ensure_ascii=False):
        kinds.append("credential-vault")
    return tuple(kinds)


def design_fingerprint(model: ExportModel) -> str:
    digest = hashlib.sha256()
    for bot in model.bots:
        digest.update(bot.definition_bytes())
    return digest.hexdigest()[:16]


def process_slug(model: ExportModel) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(sanitize(business_process_name(model)))).strip("._") or "AA360_Export"


def sequence_ranges(sequences: Iterable[int]) -> list[list[int]]:
    ranges: list[list[int]] = []
    for sequence in sorted(set(sequences)):
        if ranges and sequence == ranges[-1][1] + 1:
            ranges[-1][1] = sequence
        else:
            ranges.append([sequence, sequence])
    return ranges


def format_ranges(sequences: Iterable[int]) -> str:
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in sequence_ranges(sequences))


def design_text(value: str, maximum: int) -> str:
    """Sanitized single-line text that will pass the design validator, or ''."""
    text = re.sub(r"\s+", " ", str(sanitize(clean_text(value)))).strip()
    if "REDACTED" in text.upper() or has_html_markup(text) or "binary UI metadata" in text:
        return ""
    return text if len(text) <= maximum else text[: maximum - 1].rstrip() + "…"


def design_text_errors(value: Any, label: str, maximum: int, *, title: bool = False) -> list[str]:
    if not isinstance(value, str) or not value.strip():
        return [f"{label} is missing or empty."]
    text = value.strip()
    errors = []
    if len(text) > maximum:
        errors.append(f"{label} exceeds {maximum} characters ({len(text)}).")
    if has_html_markup(text):
        errors.append(f"{label} contains HTML markup.")
    if "REDACTED" in text.upper():
        errors.append(f"{label} contains a redaction placeholder; describe the step without it.")
    elif str(sanitize(text)) != text:
        errors.append(f"{label} contains secret-like or unsupported text.")
    if title and text in GENERIC_STAGE_TITLES:
        errors.append(f"{label} is too generic: {text!r}.")
    return errors


def literal_value(value: str) -> str:
    return "" if not value or "$" in value else value


def path_name(value: str) -> str:
    value = literal_value(value)
    return PurePosixPath(value.replace("\\", "/")).name if value else ""


def join_limited(values: list[str], limit: int) -> str:
    shown = ", ".join(values[:limit])
    return shown + (f" +{len(values) - limit} more" if len(values) > limit else "")


def database_operations(actions: list[Action]) -> tuple[list[str], list[str]]:
    queries = [typed_scalar(get_attribute(action.node, "query")) for action in actions if action.package == "Database"]
    operations = unique_ordered(
        match.group(1).upper() for query in queries
        for match in [re.search(r"(?i)\b(select|insert|update|delete|exec(?:ute)?)\b", query)] if match
    )
    tables = unique_ordered(
        match.group(1).strip("[]") for query in queries
        for match in re.finditer(r"(?i)\b(?:from|into|update)\s+([\w.\[\]]+)", query)
    )
    return operations, tables


def spreadsheet_sheets(actions: list[Action]) -> list[str]:
    return unique_ordered(
        literal_value(typed_scalar(value))
        for action in actions
        for name, value in action_attribute_map(action.node).items()
        if name.casefold() in {"sheetname", "worksheetname"} and not isinstance(value, list)
    )


def command_names(actions: list[Action]) -> list[str]:
    return unique_ordered(humanize(action.command).lower() for action in actions)


def phase_operations(actions: list[Action], bot: Bot, model: ExportModel) -> list[str]:
    parts: list[str] = []
    by_kind: dict[str, list[Action]] = defaultdict(list)
    for action in actions:
        for kind in action_system_kinds(action):
            by_kind[kind].append(action)
    for action in actions:
        if action_category(action) == "subtask":
            target = called_bot_for_action(action, bot, model)
            reference = next(iter(task_reference_values(action)), "")
            name = target.name if target else (path_name(display_path(reference)) or "unresolved bot")
            parts.append(f"Runs subtask {clean_business_label(name)}")
    database = [action for action in by_kind.get("database", []) if action.package == "Database"]
    if database:
        operations, tables = database_operations(database)
        if operations:
            parts.append(f"{'/'.join(operations)} on {join_limited(tables, 2) or 'the database'}")
        else:
            parts.append("Database " + " and ".join(command_names(database)[:2]))
    sheets = by_kind.get("spreadsheet", [])
    if sheets:
        names = spreadsheet_sheets(sheets)
        text = "Excel: " + join_limited(command_names(sheets), 4)
        parts.append(text + (f" (sheets {join_limited(names, 3)})" if names else ""))
    files = [action for action in by_kind.get("file-store", [])]
    if files:
        names = unique_ordered(
            path_name(typed_scalar(get_attribute(action.node, name)))
            for action in files for name in ("filePath", "folderPath", "path", "destinationFilePath")
        )
        text = "Files: " + join_limited(command_names(files), 3)
        parts.append(text + (f" ({join_limited(names, 2)})" if names else ""))
    emails = by_kind.get("email", [])
    if emails:
        subjects = unique_ordered(typed_scalar(get_attribute(action.node, "subject")) for action in emails)
        parts.append("Email " + (", ".join(f'"{subject}"' for subject in subjects[:2]) if subjects
                                 else join_limited(command_names(emails), 2)))
    desktop = by_kind.get("desktop-app", [])
    if desktop:
        parts.append(f"{len(desktop)} UI interaction(s) in {desktop_application_for_bot(bot)}")
    for kind in ("web-app", "api"):
        if by_kind.get(kind):
            parts.append(f"{SYSTEM_KIND_LABELS[kind]}: {join_limited(command_names(by_kind[kind]), 3)}")
    return [text for part in parts if (text := design_text(part, MAX_PHASE_SUMMARY))]


def phase_summary(actions: list[Action], bot: Bot, model: ExportModel) -> str:
    enabled = [action for action in actions if action.enabled] or actions
    parts = phase_operations(enabled, bot, model)
    if not parts:
        results = unique_ordered(
            typed_scalar(action.node.get("returnTo")).strip("$") for action in enabled
            if typed_scalar(action.node.get("returnTo"))
        )
        packages = unique_ordered(action.package for action in enabled if action.package not in STRUCTURAL_PACKAGES)
        if results:
            parts = ["Sets " + join_limited([humanize(name) for name in results], 3)]
        elif packages:
            parts = ["Uses " + join_limited(packages, 4) + " actions"]
        else:
            parts = [f"{len(actions)} control-flow action(s)"]
    summary = design_text("; ".join(parts), MAX_PHASE_SUMMARY)
    if not any(action.enabled for action in actions) and summary:
        summary = design_text("Disabled: " + summary, MAX_PHASE_SUMMARY)
    return (summary[:1].upper() + summary[1:]) if summary else f"{len(actions)} configured action(s)"


def phase_kind(actions: list[Action]) -> str:
    if any(action_category(action) == "subtask" for action in actions):
        return "subtask"
    if any(action.package == "If" for action in actions):
        return "decision"
    if any(action.package == "Loop" for action in actions):
        return "loop"
    return "process"


def phase_boundary_title(action: Action) -> str | None:
    if not action.enabled:
        return None
    if action.package == "Step":
        return typed_scalar(get_attribute(action.node, "title")) or None
    if action.package == "String" and "stage" in json.dumps(action.node.get("returnTo", {}), ensure_ascii=False).casefold():
        value = typed_scalar(get_attribute(action.node, "sourceString"))
        if value and "$" not in value:
            return value
    return None


def dominant_category(actions: list[Action]) -> str:
    categories = Counter(
        category for action in actions
        if (category := action_category(action)) not in {"logic", "support"}
    )
    return categories.most_common(1)[0][0] if categories else "logic"


def deterministic_segments(bot: Bot, model: ExportModel, normal: list[Action]) -> list[tuple[str | None, list[Action]]]:
    by_hierarchy = {action.hierarchy: action for action in bot.actions}
    starts: dict[int, str | None] = {}
    titled = False
    for position, action in enumerate(normal):
        title = phase_boundary_title(action)
        if title is not None:
            titled = True
            start = action
            while "." in start.hierarchy:
                parent = by_hierarchy.get(start.hierarchy.rsplit(".", 1)[0])
                if (
                    parent is None or parent.sequence != start.sequence - 1
                    or parent.package not in {"If", "Loop", "ErrorHandler"}
                    or parent.command.casefold() in {"catch", "else", "elseif", "finally"}
                ):
                    break
                start = parent
            if starts.get(start.sequence) is None:
                starts[start.sequence] = title
        if action_category(action) == "subtask":
            starts.setdefault(action.sequence, None)
            if position + 1 < len(normal):
                starts.setdefault(normal[position + 1].sequence, None)
    if not titled:
        # No explicit business boundaries: coarsen fine stages with the same system context.
        segments: list[tuple[str | None, list[Action]]] = []
        previous_key: tuple[str, str] | None = None
        by_sequence = {action.sequence: action for action in normal}
        for stage in build_detailed_process_stages(bot, model):
            actions = [by_sequence[sequence] for sequence in stage.action_sequences]
            key = (stage.category, stage.application)
            if segments and key == previous_key and stage.category != "subtask":
                segments[-1][1].extend(actions)
            else:
                segments.append((None, actions))
            previous_key = key
        return segments
    segments = []
    for action in normal:
        if not segments or action.sequence in starts:
            segments.append((starts.get(action.sequence), [action]))
        else:
            segments[-1][1].append(action)
    # Fold control-only segments and a system-free untitled preamble into the next phase.
    merged: list[tuple[str | None, list[Action]]] = []
    pending: tuple[str | None, list[Action]] | None = None
    for index, (title, actions) in enumerate(segments):
        if pending is not None:
            title, actions = (pending[0] or title), pending[1] + actions
            pending = None
        structural = all(action.package in STRUCTURAL_PACKAGES for action in actions)
        preamble = index == 0 and title is None and not any(
            action_system_kinds(action) for action in actions if action.enabled
        )
        if (structural or preamble) and index + 1 < len(segments):
            pending = (title, actions)
            continue
        merged.append((title, actions))
    if pending is not None:
        merged.append(pending)
    return merged


def deterministic_design(model: ExportModel) -> MapDesign:
    identifiers = bot_identifiers(model)
    kinds_present = {kind for bot in model.bots for action in bot.actions for kind in action_system_kinds(action)}
    system_by_kind: dict[str, str] = {}
    systems: list[dict[str, str]] = []
    for kind in SYSTEM_KIND_LABELS:
        if kind not in kinds_present:
            continue
        key = f"S{len(systems) + 1}"
        system_by_kind[kind] = key
        actions = [action for bot in model.bots for action in bot.actions if kind in action_system_kinds(action)]
        systems.append({"id": key, "name": default_system_name(kind, model, actions),
                        "kind": kind, "detail": system_detail(kind, actions)})
    flows = []
    for key, identifier in identifiers.items():
        bot = model.bot_by_key[key]
        for kind, system in system_by_kind.items():
            actions = [action for action in bot.actions if kind in action_system_kinds(action)]
            if actions:
                flows.append({"from": identifier, "to": system, "label": flow_label(kind, actions)})
    bots = []
    for key, identifier in identifiers.items():
        bot = model.bot_by_key[key]
        prefixes = exception_branch_prefixes(bot)
        normal = [action for action in bot.actions if not is_exception_branch_action(action, prefixes)]
        phases = []
        owner: dict[int, str] = {}
        for title, actions in deterministic_segments(bot, model, normal):
            sequences = [action.sequence for action in actions]
            kind = phase_kind(actions)
            fallback = summarize_process_segment(dominant_category(actions), actions, bot, model).title
            if kind == "subtask":
                title = fallback
            text = design_text(title or fallback, MAX_PHASE_TITLE) or design_text(fallback, MAX_PHASE_TITLE)
            text = text or f"Actions {format_ranges(sequences)}"
            if text in GENERIC_STAGE_TITLES:
                text = f"{text}: actions {min(sequences)}–{max(sequences)}"
            for sequence in sequences:
                owner[sequence] = text
            phases.append(design_phase_json(text, phase_summary(actions, bot, model), kind, actions, system_by_kind))
        exceptions = []
        top_prefixes = [
            prefix for prefix in prefixes
            if not any(prefix != other and prefix.startswith(other + ".") for other in prefixes)
        ]
        by_hierarchy = {action.hierarchy: action for action in bot.actions}
        for prefix in top_prefixes:
            actions = [action for action in bot.actions if is_exception_branch_action(action, [prefix])]
            guarded = by_hierarchy.get(prefix.rsplit(".", 1)[0]) if "." in prefix else None
            guarded_title = owner.get(guarded.sequence, "") if guarded else ""
            title = design_text(f"Handle error: {guarded_title}" if guarded_title else "Handle errors", MAX_PHASE_TITLE)
            exceptions.append(design_phase_json(title, phase_summary(actions, bot, model), phase_kind(actions),
                                                actions, system_by_kind))
        bots.append({"bot": identifier, "phases": phases, "exception": exceptions})
    raw = {
        "schema": DESIGN_SCHEMA,
        "fingerprint": design_fingerprint(model),
        "bots": bots,
        "architecture": {"systems": systems, "flows": flows},
    }
    design, errors = validate_design(raw, model, origin="deterministic")
    if design is None:
        raise MapDesignError(["Deterministic map design failed validation: " + error for error in errors])
    return design


def design_phase_json(title: str, summary: str, kind: str, actions: list[Action],
                      system_by_kind: dict[str, str]) -> dict[str, Any]:
    kinds = unique_ordered(kind for action in actions for kind in action_system_kinds(action))
    sequences = [action.sequence for action in actions]
    return {
        "title": title,
        "summary": summary,
        "kind": kind,
        "systems": [system_by_kind[value] for value in kinds],
        "actions": [[min(sequences), max(sequences)]],
    }


def default_system_name(kind: str, model: ExportModel, actions: list[Action]) -> str:
    if kind == "database":
        return "SQL Server database" if any(get_attribute(a.node, "server") is not None for a in actions) else "SQL database"
    if kind == "spreadsheet":
        return "Google Sheets" if all(a.package == "GoogleSheets" for a in actions) else "Microsoft Excel"
    if kind == "desktop-app":
        names = unique_ordered(
            desktop_application_for_bot(bot) for bot in model.bots
            if any("desktop-app" in action_system_kinds(action) for action in bot.actions)
        )
        return design_text("; ".join(names), MAX_SYSTEM_NAME) or "Desktop business application"
    return {
        "file-store": "Shared drive / file system",
        "email": "Email / Outlook",
        "web-app": "Web browser application",
        "api": "Web services / API",
        "credential-vault": "AA360 Credential Vault",
    }[kind]


def system_detail(kind: str, actions: list[Action]) -> str:
    text = ""
    if kind == "database":
        operations, tables = database_operations(actions)
        if operations:
            text = f"{'/'.join(operations)} on {join_limited(tables, 3) or 'configured tables'}"
        else:
            text = "Database session: " + join_limited(command_names(actions), 3)
    elif kind == "spreadsheet":
        sheets = spreadsheet_sheets(actions)
        books = unique_ordered(path_name(typed_scalar(get_attribute(a.node, "filePath"))) for a in actions)
        parts = [f"Worksheets: {join_limited(sheets, 4)}"] if sheets else []
        if books:
            parts.append(f"workbooks: {join_limited(books, 2)}")
        text = "; ".join(parts) or "Operations: " + join_limited(command_names(actions), 4)
    elif kind == "file-store":
        text = "Operations: " + join_limited(command_names(actions), 4)
    elif kind == "email":
        subjects = unique_ordered(typed_scalar(get_attribute(a.node, "subject")) for a in actions)
        text = ("Subjects: " + ", ".join(f'"{s}"' for s in subjects[:3])) if subjects else (
            "Operations: " + join_limited(command_names(actions), 3))
    elif kind == "credential-vault":
        names = unique_ordered(
            '"' + clean_text(value["credential"].get("name")) + '"'
            for action in actions for value in iter_dicts(action.node.get("attributes", []))
            if value.get("type") == "CREDENTIAL" and isinstance(value.get("credential"), dict)
        )
        text = "Credentials: " + join_limited(names, 3) if names else "Credential Vault references"
    elif kind == "desktop-app":
        text = f"{len(actions)} recorded or desktop UI interaction(s)"
    else:
        text = "Operations: " + join_limited(command_names(actions), 4)
    return design_text(text, MAX_SYSTEM_DETAIL) or f"{len(actions)} action(s) use this system"


def iter_dicts(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from iter_dicts(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_dicts(item)


def flow_label(kind: str, actions: list[Action]) -> str:
    if kind == "database":
        operations, _ = database_operations(actions)
        text = f"Runs {'/'.join(operations)} queries" if operations else "Opens and closes database sessions"
    elif kind == "spreadsheet":
        verbs = []
        for command in (action.command.casefold() for action in actions):
            for terms, verb in (
                (("open",), "opens"), (("get", "read", "find", "goto", "go"), "reads"),
                (("set", "insert", "delete", "append", "write", "create", "clear", "paste", "copy", "run", "sort", "filter"), "updates"),
                (("save",), "saves"), (("close",), "closes"),
            ):
                if command.startswith(terms) and verb not in verbs:
                    verbs.append(verb)
        verbs = verbs or ["uses"]
        text = (", ".join(verbs[:-1]) + " and " + verbs[-1] if len(verbs) > 1 else verbs[0]).capitalize() + " workbooks"
    elif kind == "file-store":
        text = "File operations: " + join_limited(command_names(actions), 3)
    elif kind == "email":
        text = f"Sends {sum('send' in action.command.casefold() for action in actions) or len(actions)} email(s)"
    elif kind == "desktop-app":
        text = f"Drives the application UI ({len(actions)} interaction(s))"
    elif kind == "credential-vault":
        text = "Retrieves credentials at runtime"
    else:
        text = "Calls " + join_limited(command_names(actions), 3)
    return design_text(text, MAX_FLOW_LABEL) or f"Uses {SYSTEM_KIND_LABELS[kind].lower()}"


def validate_design(raw: Any, model: ExportModel, origin: str = "model-authored") -> tuple[MapDesign | None, list[str]]:
    """Check a map design against source evidence; return (design, []) or (None, errors)."""
    if not isinstance(raw, dict):
        return None, ["Map design must be a JSON object."]
    errors: list[str] = []
    if raw.get("schema") != DESIGN_SCHEMA:
        errors.append(f"Map design schema must be {DESIGN_SCHEMA!r}.")
    if raw.get("fingerprint") != design_fingerprint(model):
        errors.append("Map design fingerprint does not match this export.")
    identifiers = bot_identifiers(model)
    bot_for_id = {identifier: model.bot_by_key[key] for key, identifier in identifiers.items()}
    kinds_by_bot = {
        bot.key: {kind for action in bot.actions for kind in action_system_kinds(action)} for bot in model.bots
    }
    architecture = raw.get("architecture")
    if not isinstance(architecture, dict):
        errors.append("Map design needs an 'architecture' object.")
        architecture = {}
    systems: list[SystemSpec] = []
    by_key: dict[str, SystemSpec] = {}
    raw_systems = architecture.get("systems")
    if not isinstance(raw_systems, list):
        errors.append("architecture.systems must be a list.")
        raw_systems = []
    for index, entry in enumerate(raw_systems, 1):
        key = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"S\d{1,3}", key):
            errors.append(f"System {index} needs an id such as 'S1'.")
            continue
        if key in by_key:
            errors.append(f"Duplicate system id {key}.")
            continue
        kind = entry.get("kind")
        if kind not in SYSTEM_KIND_LABELS:
            errors.append(f"System {key} kind must be one of: {', '.join(SYSTEM_KIND_LABELS)}.")
            continue
        errors += design_text_errors(entry.get("name"), f"System {key} name", MAX_SYSTEM_NAME)
        errors += design_text_errors(entry.get("detail"), f"System {key} detail", MAX_SYSTEM_DETAIL)
        if not any(kind in kinds for kinds in kinds_by_bot.values()):
            errors.append(f"System {key} ({kind}) has no supporting action evidence in this export.")
        spec = SystemSpec(key, str(entry.get("name") or "").strip(), kind, str(entry.get("detail") or "").strip())
        by_key[key] = spec
        systems.append(spec)
    evidenced = {kind for kinds in kinds_by_bot.values() for kind in kinds}
    for kind in sorted(evidenced - {spec.kind for spec in systems}):
        errors.append(f"Architecture has no system for evidenced kind {kind!r}.")
    flows: list[SystemFlow] = []
    raw_flows = architecture.get("flows")
    if not isinstance(raw_flows, list):
        errors.append("architecture.flows must be a list.")
        raw_flows = []
    seen_flows: set[tuple[str, str]] = set()
    for index, entry in enumerate(raw_flows, 1):
        source = entry.get("from") if isinstance(entry, dict) else None
        target = entry.get("to") if isinstance(entry, dict) else None
        bot = bot_for_id.get(source) if isinstance(source, str) else None
        spec = by_key.get(target) if isinstance(target, str) else None
        if bot is None or spec is None:
            errors.append(f"Flow {index} must link a bot id (for example B01) to a defined system id.")
            continue
        if (source, target) in seen_flows:
            errors.append(f"Duplicate flow {source} -> {target}.")
            continue
        seen_flows.add((source, target))
        errors += design_text_errors(entry.get("label"), f"Flow {source} -> {target} label", MAX_FLOW_LABEL)
        if spec.kind not in kinds_by_bot[bot.key]:
            errors.append(f"Flow {source} -> {target}: {bot.name} has no {spec.kind} actions.")
        flows.append(SystemFlow(bot.key, target, str(entry.get("label") or "").strip()))
    for identifier, bot in bot_for_id.items():
        for kind in sorted(kinds_by_bot[bot.key]):
            if not any(flow.bot == bot.key and by_key[flow.system].kind == kind for flow in flows):
                errors.append(f"No architecture flow from {identifier} to a {kind} system.")

    phases_by_bot: dict[str, list[Phase]] = {}
    raw_bots = raw.get("bots")
    if not isinstance(raw_bots, list):
        errors.append("Map design 'bots' must be a list.")
        raw_bots = []
    for entry in raw_bots:
        identifier = entry.get("bot") if isinstance(entry, dict) else None
        if identifier not in bot_for_id:
            errors.append("Each map design bot entry needs a known bot id (for example B01).")
            continue
        bot = bot_for_id[identifier]
        if bot.key in phases_by_bot:
            errors.append(f"Map design lists bot {identifier} more than once.")
            continue
        phases_by_bot[bot.key] = design_bot_phases(entry, bot, identifier, by_key, errors)
    for identifier, bot in bot_for_id.items():
        if bot.key not in phases_by_bot:
            errors.append(f"Map design omits bot {identifier} ({bot.name}).")
    narrative = None
    if raw.get("narrative") is not None:
        narrative = validate_narrative(raw, bot_for_id, phases_by_bot, errors)
    if errors:
        return None, errors
    return MapDesign(origin, phases_by_bot, systems, flows, narrative=narrative), []


def narrative_paragraphs(value: Any, label: str, maximum: int, errors: list[str]) -> tuple[str, ...]:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{label} is missing or empty.")
        return ()
    if len(value.strip()) > maximum:
        errors.append(f"{label} exceeds {maximum} characters ({len(value.strip())}).")
    parts = tuple(re.sub(r"\s+", " ", part).strip() for part in value.split("\n") if part.strip())
    for index, part in enumerate(parts, 1):
        errors += design_text_errors(part, f"{label} paragraph {index}", maximum)
    return parts


def evidence_sequences(spans: Any, total: int) -> tuple[int, ...] | None:
    if not isinstance(spans, list) or not spans:
        return None
    sequences: set[int] = set()
    for span in spans:
        if not (
            isinstance(span, list) and len(span) == 2
            and all(isinstance(value, int) and not isinstance(value, bool) for value in span)
            and 1 <= span[0] <= span[1] <= total
        ):
            return None
        sequences.update(range(span[0], span[1] + 1))
    return tuple(sorted(sequences))


def validate_narrative(raw: dict[str, Any], bot_for_id: dict[str, Bot], phases_by_bot: dict[str, list[Phase]],
                       errors: list[str]) -> Narrative | None:
    """Check model-written report prose: lengths, no HTML/secrets/placeholders, and action evidence."""
    section = raw.get("narrative")
    if not isinstance(section, dict):
        errors.append("'narrative' must be an object.")
        return None
    summary = narrative_paragraphs(section.get("executive_summary"), "narrative.executive_summary",
                                   MAX_EXECUTIVE_SUMMARY, errors)
    overview = narrative_paragraphs(section.get("process_overview"), "narrative.process_overview",
                                    MAX_PROCESS_OVERVIEW, errors)
    purposes: dict[str, str] = {}
    for entry in raw.get("bots") or []:
        bot = bot_for_id.get(entry.get("bot")) if isinstance(entry, dict) else None
        if bot is None:
            continue
        label = f"{entry['bot']} purpose"
        before = len(errors)
        errors += design_text_errors(entry.get("purpose"), label, MAX_BOT_PURPOSE)
        if len(errors) == before:
            purposes[bot.key] = entry["purpose"].strip()
    for identifier, bot in bot_for_id.items():
        for phase in phases_by_bot.get(bot.key, []):
            if not phase.narrative:
                errors.append(f"{identifier} {'Catch phase ' + phase.label if phase.exception else 'phase ' + phase.label}"
                              " needs a 'narrative' when the design has a narrative section.")
    findings: dict[str, tuple[Finding, ...]] = {}
    for key, (_, evidence_required) in NARRATIVE_LISTS.items():
        items = section.get(key)
        if not isinstance(items, list) or not items:
            errors.append(f"narrative.{key} needs at least one item.")
            continue
        if len(items) > MAX_FINDINGS:
            errors.append(f"narrative.{key} has more than {MAX_FINDINGS} items.")
        parsed = []
        for index, item in enumerate(items[:MAX_FINDINGS], 1):
            name = f"narrative.{key} item {index}"
            if not isinstance(item, dict):
                errors.append(f"{name} must be an object with title and detail.")
                continue
            errors += design_text_errors(item.get("title"), f"{name} title", MAX_FINDING_TITLE)
            errors += design_text_errors(item.get("detail"), f"{name} detail", MAX_FINDING_DETAIL)
            evidence = ""
            if item.get("bot") is None and item.get("actions") is None:
                if evidence_required:
                    errors.append(f"{name} needs 'bot' and 'actions' evidence ranges.")
            else:
                bot = bot_for_id.get(item.get("bot")) if isinstance(item.get("bot"), str) else None
                sequences = evidence_sequences(item.get("actions"), len(bot.actions)) if bot else None
                if not sequences:
                    errors.append(f"{name} evidence needs a known 'bot' and valid [start, end] action ranges.")
                else:
                    plural = "s" if len(sequences) > 1 else ""
                    evidence = f"{item['bot']} action{plural} {format_ranges(sequences)}"
            parsed.append(Finding(str(item.get("title") or "").strip(), str(item.get("detail") or "").strip(), evidence))
        findings[key] = tuple(parsed)
    return Narrative(summary, overview, purposes, findings)


def design_bot_phases(entry: dict[str, Any], bot: Bot, identifier: str,
                      systems: dict[str, SystemSpec], errors: list[str]) -> list[Phase]:
    prefixes = exception_branch_prefixes(bot)
    catch = {action.sequence for action in bot.actions if is_exception_branch_action(action, prefixes)}
    total = len(bot.actions)
    phases: list[Phase] = []
    for section, exception in (("phases", False), ("exception", True)):
        items = entry.get(section, [])
        if not isinstance(items, list):
            errors.append(f"{identifier} '{section}' must be a list.")
            items = []
        previous = 0
        for index, item in enumerate(items, 1):
            label = f"{identifier} {'Catch phase E' if exception else 'phase '}{index}"
            if not isinstance(item, dict):
                errors.append(f"{label} must be an object.")
                continue
            spans = item.get("actions")
            if not isinstance(spans, list) or not spans:
                errors.append(f"{label} needs 'actions' as a list of [start, end] ranges.")
                continue
            span_set: set[int] = set()
            for span in spans:
                if not (
                    isinstance(span, list) and len(span) == 2
                    and all(isinstance(value, int) and not isinstance(value, bool) for value in span)
                    and 1 <= span[0] <= span[1] <= total
                ):
                    errors.append(f"{label} has invalid action range {span!r}; use [start, end] within 1-{total}.")
                    continue
                span_set.update(range(span[0], span[1] + 1))
            owned = tuple(sorted(sequence for sequence in span_set if (sequence in catch) == exception))
            if not owned:
                errors.append(f"{label} owns no {'Catch' if exception else 'non-Catch'} actions.")
                continue
            if owned[0] <= previous:
                errors.append(f"{label} overlaps an earlier phase or is out of source order (starts at action {owned[0]}).")
            previous = max(previous, owned[-1])
            errors += design_text_errors(item.get("title"), f"{label} title", MAX_PHASE_TITLE, title=True)
            errors += design_text_errors(item.get("summary"), f"{label} summary", MAX_PHASE_SUMMARY)
            actions = [bot.actions[sequence - 1] for sequence in owned]
            kind = item.get("kind", "process")
            evidence = {
                "decision": ("an If action", lambda action: action.package == "If"),
                "loop": ("a Loop action", lambda action: action.package == "Loop"),
                "subtask": ("a TaskBot run action", lambda action: action_category(action) == "subtask"),
            }
            if kind not in PHASE_KINDS:
                errors.append(f"{label} kind must be one of: {', '.join(PHASE_KINDS)}.")
                kind = "process"
            elif kind in evidence and not any(evidence[kind][1](action) for action in actions):
                errors.append(f"{label} kind '{kind}' requires {evidence[kind][0]} in the phase.")
            system_ids = item.get("systems", [])
            if not isinstance(system_ids, list) or not all(isinstance(value, str) for value in system_ids):
                errors.append(f"{label} 'systems' must be a list of system ids.")
                system_ids = []
            evidenced = {value for action in actions for value in action_system_kinds(action)}
            required = {value for action in actions if action.enabled for value in action_system_kinds(action)}
            listed: set[str] = set()
            valid_ids: list[str] = []
            for system_id in dict.fromkeys(system_ids):
                spec = systems.get(system_id)
                if spec is None:
                    errors.append(f"{label} references unknown system {system_id!r}.")
                    continue
                if spec.kind not in evidenced:
                    errors.append(f"{label} lists {system_id} ({spec.kind}) but its actions do not use that system.")
                listed.add(spec.kind)
                valid_ids.append(system_id)
            for missing in sorted(required - listed - {"credential-vault"}):
                sequences = [a.sequence for a in actions if a.enabled and missing in action_system_kinds(a)]
                errors.append(f"{label} omits its {missing} system (actions {format_ranges(sequences)}).")
            narrative = ""
            if item.get("narrative") is not None:
                before = len(errors)
                errors += design_text_errors(item.get("narrative"), f"{label} narrative", MAX_PHASE_NARRATIVE)
                if len(errors) == before:
                    narrative = item["narrative"].strip()
            phases.append(Phase(
                f"{identifier}:{'catch' if exception else 'phase'}:{index}",
                f"E{index}" if exception else str(index),
                str(item.get("title") or "").strip(),
                str(item.get("summary") or "").strip(),
                tuple(valid_ids), owned, kind, exception, narrative,
            ))
        expected = {action.sequence for action in bot.actions if (action.sequence in catch) == exception}
        covered = Counter(sequence for phase in phases if phase.exception == exception for sequence in phase.sequences)
        duplicates = [sequence for sequence, count in covered.items() if count > 1]
        missing = expected - set(covered)
        noun = "Catch" if exception else "normal"
        if duplicates:
            errors.append(f"{identifier} actions {format_ranges(duplicates)} are owned by more than one {noun} phase.")
        if missing:
            errors.append(f"{identifier} actions {format_ranges(missing)} are not owned by any {noun} phase.")
    return phases


def design_to_json(design: MapDesign, model: ExportModel) -> dict[str, Any]:
    identifiers = bot_identifiers(model)

    def phase(item: Phase) -> dict[str, Any]:
        data = {"title": item.title, "summary": item.summary, "kind": item.kind,
                "systems": list(item.systems), "actions": sequence_ranges(item.sequences)}
        if item.narrative:
            data["narrative"] = item.narrative
        return data

    def bot_entry(key: str, identifier: str) -> dict[str, Any]:
        entry: dict[str, Any] = {"bot": identifier}
        if design.narrative and key in design.narrative.purposes:
            entry["purpose"] = design.narrative.purposes[key]
        entry["phases"] = [phase(item) for item in design.phases[key] if not item.exception]
        entry["exception"] = [phase(item) for item in design.phases[key] if item.exception]
        return entry

    result: dict[str, Any] = {
        "schema": DESIGN_SCHEMA,
        "fingerprint": design_fingerprint(model),
        "bots": [bot_entry(key, identifier) for key, identifier in identifiers.items()],
        "architecture": {
            "systems": [{"id": s.key, "name": s.name, "kind": s.kind, "detail": s.detail} for s in design.systems],
            "flows": [{"from": identifiers[f.bot], "to": f.system, "label": f.label} for f in design.flows],
        },
    }
    return result


def strict_design_text(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: strict_bundle_application(strict_bundle_value("detail", item))
            if key in {"title", "summary", "detail", "name", "label"}
            and isinstance(item, str) else strict_design_text(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [strict_design_text(item) for item in value]
    return value


def design_paths(output: Path, model: ExportModel) -> tuple[Path, Path]:
    slug = process_slug(model)
    return output.with_name(f"{slug}_Map_Design_Brief.json"), output.with_name(f"{slug}_Map_Design.json")


def write_design_brief(model: ExportModel, brief: Path, design_path: Path, redaction: str = "secrets") -> None:
    """Redacted evidence the chat model needs to author the design, diagrams and report narrative.

    ``secrets`` keeps business configuration (files, sheets, tables, subjects) and removes literal secrets;
    ``strict`` also removes emails, paths, servers and SQL text.
    """
    if redaction not in BRIEF_REDACTIONS:
        raise ValueError(f"Unknown brief redaction {redaction!r}.")
    strict = redaction == "strict"

    def value(name: str, text: str) -> str:
        return strict_bundle_value(name, text) if strict else text

    identifiers = bot_identifiers(model)
    candidate = design_to_json(deterministic_design(model), model)
    bots = []
    for key, identifier in identifiers.items():
        bot = model.bot_by_key[key]
        prefixes = exception_branch_prefixes(bot)
        outline = []
        limit = 180 if strict else 320
        for action in bot.actions:
            flags = ("C" if is_exception_branch_action(action, prefixes) else "") + ("D" if not action.enabled else "")
            configs = "; ".join(f"{name}={value(name, config)}" for name, config in compact_configs(action.node))
            configs = configs if len(configs) <= limit else configs[:limit - 1] + "…"
            title = value("title", str(sanitize(action_title(action))))
            outline.append(f"{action.sequence}|{action.depth}|{action.package}.{action.command}|{flags}|{title}|{configs}")
        evidence: dict[str, list[int]] = defaultdict(list)
        for action in bot.actions:
            for kind in action_system_kinds(action):
                evidence[kind].append(action.sequence)
        bots.append({
            "bot": identifier,
            "name": value("detail", str(sanitize(bot.name))),
            "role": bot_role(bot, model),
            "rule_based_purpose": value("detail", str(sanitize(bot_purpose(bot, model)))),
            "action_count": len(bot.actions),
            "catch_actions": sequence_ranges(
                action.sequence for action in bot.actions if is_exception_branch_action(action, prefixes)
            ),
            "system_evidence": {kind: sequence_ranges(values) for kind, values in evidence.items()},
            "resources": [
                value("resource", str(sanitize(display_path(resource.target))))
                for resource in model.resources if resource.source == bot.key
            ],
            "outline_format": "sequence|depth|package.command|flags (C=Catch, D=disabled)|title|configuration",
            "outline": outline,
        })
    narrative_template = {
        "executive_summary": "2-4 short paragraphs separated by newlines: what the process achieves, for whom, "
                             "the main systems, outputs and how failures are handled.",
        "process_overview": "3-6 paragraphs separated by newlines walking through the business flow in order.",
        **{key: [{"title": "...", "detail": "...", "bot": "B01", "actions": [[1, 1]]}] for key in NARRATIVE_LISTS},
    }
    payload = {
        "schema": DESIGN_BRIEF_SCHEMA,
        "parser_version": PARSER_VERSION,
        "design_schema": DESIGN_SCHEMA,
        "redaction": redaction,
        "fingerprint": design_fingerprint(model),
        "design_file": design_path.name,
        "process": value("detail", str(sanitize(business_process_name(model)))),
        "instructions": [
            f"Write {design_path.name} beside this brief: JSON with schema {DESIGN_SCHEMA!r}, this fingerprint, "
            "the structure of candidate_design, a 'narrative' object shaped like narrative_template, and a "
            "'diagrams' list. Improve the candidate; do not copy redaction placeholders.",
            "Group each bot's actions into business phases in source order (typically 5-12 per bot). "
            "'actions' lists inclusive [start, end] ranges: normal phases own the non-Catch actions in their ranges, "
            "'exception' phases own Catch (C) actions. Every action must be owned exactly once.",
            f"Titles: business verb phrases, at most {MAX_PHASE_TITLE} characters. Summaries: what the phase does "
            f"with which data, at most {MAX_PHASE_SUMMARY} characters. Use only evidence in the outline; "
            "invent no systems, decisions, steps or outcomes. No HTML or redaction placeholders.",
            "kind: 'decision' needs an If action in the phase, 'loop' a Loop, 'subtask' a TaskBot run; otherwise 'process'.",
            "systems: list every system whose kind is used by the phase's enabled actions (credential-vault optional); "
            "list no system the phase's actions do not use. Use system_evidence to check.",
            f"architecture.systems: at least one system per evidenced kind (id S1.., name <= {MAX_SYSTEM_NAME}, "
            f"detail <= {MAX_SYSTEM_DETAIL}). architecture.flows: one flow per bot and evidenced kind "
            f"(label <= {MAX_FLOW_LABEL}, describing evidenced operations).",
            f"Narrative: give every bot entry a 'purpose' (<= {MAX_BOT_PURPOSE} characters) and every phase a "
            f"'narrative' (<= {MAX_PHASE_NARRATIVE}) explaining what it does to which data and why, including "
            "loops, decisions and disabled steps. Write as an analyst for business and support readers.",
            f"Narrative lists ({', '.join(NARRATIVE_LISTS)}): 1-{MAX_FINDINGS} items each with title "
            f"(<= {MAX_FINDING_TITLE}) and detail (<= {MAX_FINDING_DETAIL}). Inputs, outputs, business_rules, "
            "controls and risks must cite 'bot' and 'actions' evidence ranges. improvements and ai_opportunities "
            "are recommendations: say what to change and the benefit, and cite evidence where it applies. "
            "ai_opportunities covers where AI could improve the automation (for example document understanding, "
            "anomaly detection, generative summaries or self-healing selectors) and only where the process supports it.",
            "State facts only from the outline; mark interpretation as such. Never include passwords, tokens or keys.",
        ],
        "phase_kinds": list(PHASE_KINDS),
        "system_kinds": SYSTEM_KIND_LABELS,
        "relationships": [
            {"source": identifiers[edge.source], "relationship": edge.kind, "target": identifiers[edge.target]}
            for edge in model.task_edges
        ],
        "bots": bots,
        "candidate_design": strict_design_text(candidate) if strict else candidate,
        "narrative_template": narrative_template,
    }
    brief.parent.mkdir(parents=True, exist_ok=True)
    brief.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def load_map_design(model: ExportModel, path: Path | None) -> tuple[MapDesign, str]:
    """Use a validated model-authored design when present; otherwise the deterministic design."""
    if path is None or not path.is_file():
        return deterministic_design(model), "deterministic"
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise MapDesignError([f"Map design {path.name} is not readable JSON: {exc}"]) from exc
    if isinstance(raw, dict) and raw.get("fingerprint") != design_fingerprint(model):
        return deterministic_design(model), f"deterministic ({path.name} ignored: it was written for a different export)"
    design, errors = validate_design(raw, model)
    if design is None:
        raise MapDesignError([f"Map design {path.name}: {error}" for error in errors])
    errors = load_design_diagrams(raw, model, design, path.parent)
    if errors:
        raise MapDesignError([f"Map design {path.name}: {error}" for error in errors])
    drawn = sum(len(pages) for pages in design.diagrams.values())
    return design, "model-authored (validated)" + (f", {drawn} model-drawn SVG diagram page(s)" if drawn else "")


def diagram_text_errors(text: str, label: str) -> list[str]:
    if has_html_markup(text):
        return [f"{label} contains HTML markup."]
    if "REDACTED" in text.upper():
        return [f"{label} contains a redaction placeholder."]
    if str(sanitize(text)) != text:
        return [f"{label} contains secret-like or unsupported text: {text[:40]!r}."]
    return []


def compact_key_text(value: str) -> str:
    return re.sub(r"[\s\u00ad-]+", "", value).casefold()


def load_design_diagrams(raw: dict[str, Any], model: ExportModel, design: MapDesign, folder: Path) -> list[str]:
    """Validate, coverage-check and rasterize the SVG pages a model drew for this design."""
    entries = raw.get("diagrams", [])
    if not isinstance(entries, list):
        return ["'diagrams' must be a list of {scope, bot, file} entries."]
    identifiers = bot_identifiers(model)
    key_for_id = {identifier: key for key, identifier in identifiers.items()}
    errors: list[str] = []
    by_scope: dict[str, list[tuple[str, bytes, Any]]] = defaultdict(list)
    for index, entry in enumerate(entries, 1):
        if not isinstance(entry, dict) or entry.get("scope") not in {"architecture", "process"}:
            errors.append(f"Diagram {index} needs scope 'architecture' or 'process'.")
            continue
        name = entry.get("file")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,120}\.svg", name) or ".." in name:
            errors.append(f"Diagram {index} 'file' must be a plain .svg file name beside the design file.")
            continue
        if entry["scope"] == "process":
            bot_id = entry.get("bot")
            if bot_id not in key_for_id:
                errors.append(f"Diagram {name} needs a known 'bot' id for a process diagram.")
                continue
            scope = f"workflow:{key_for_id[bot_id]}"
        else:
            scope = "system-architecture"
        path = folder / name
        if not path.is_file():
            errors.append(f"Diagram file {name} was not found beside the design file.")
            continue
        data = path.read_bytes()
        inspection, problems = inspect_svg(data)
        if inspection is None:
            errors += [f"{name}: {problem}" for problem in problems]
            continue
        for text in inspection.texts:
            errors += diagram_text_errors(text, name)
        by_scope[scope].append((name, data, inspection))
    systems = {spec.key: spec for spec in design.systems}
    for scope, pages in by_scope.items():
        found = Counter(key for _, _, inspection in pages for key in inspection.keys)
        key_text = {key: text for _, _, inspection in pages for key, text in inspection.key_text.items()}
        if scope == "system-architecture":
            expected: dict[str, str] = {identifier: str(sanitize(model.bot_by_key[key].name))
                                        for key, identifier in identifiers.items()}
            expected.update({key: spec.name for key, spec in systems.items()})
            label = "Architecture diagram"
        else:
            bot_key = scope.split(":", 1)[1]
            expected = {phase.key: phase.title for phase in design.phases[bot_key]}
            label = f"Process diagram for {identifiers[bot_key]}"
        for key, title in expected.items():
            if found[key] != 1:
                errors.append(f"{label} must tag {key!r} exactly once with data-sherlock (found {found[key]}).")
            elif compact_key_text(title) not in compact_key_text(key_text.get(key, "")):
                errors.append(f"{label}: the element tagged {key!r} must show its title {title!r}.")
        for key in sorted(set(found) - set(expected)):
            errors.append(f"{label} tags unknown key {key!r}.")
    if errors:
        return errors
    for scope, pages in by_scope.items():
        rendered = []
        for name, data, inspection in pages:
            try:
                png = rasterize_svg(data, inspection.width, inspection.height)
            except RuntimeError as exc:
                return [f"{name}: {exc}"]
            rendered.append(DiagramPage(name, png, inspection))
        design.diagrams[scope] = rendered
    return []


def phase_metadata(phase: Phase, bot: Bot) -> str:
    actions = [bot.actions[sequence - 1] for sequence in phase.sequences]
    first, last = phase.sequences[0], phase.sequences[-1]
    parts = [f"Action {first}" if first == last else f"Actions {first}–{last}"]
    loops = sum(action.package == "Loop" for action in actions)
    decisions = sum(action.package == "If" and action.command.casefold() == "if" for action in actions)
    disabled = sum(not action.enabled for action in actions)
    if decisions:
        parts.append(f"{decisions} decision{'s' if decisions > 1 else ''}")
    if loops:
        parts.append(f"{loops} loop{'s' if loops > 1 else ''}")
    if disabled:
        parts.append(f"{disabled} disabled")
    return " | ".join(parts)


def phase_flow_pages(bot: Bot, model: ExportModel, design: MapDesign) -> list[MapPage]:
    identifier = bot_identifiers(model)[bot.key]
    systems = {spec.key: spec for spec in design.systems}

    def steps(exception: bool) -> list[FlowStep]:
        return [
            FlowStep(
                phase.key, phase.label, phase.title, phase.summary,
                tuple((systems[key].name, systems[key].kind) for key in phase.systems),
                phase_metadata(phase, bot), phase.kind,
            )
            for phase in design.phases[bot.key] if phase.exception == exception
        ]

    return process_flow_pages(
        f"{identifier} | {str(sanitize(bot.name))}",
        str(sanitize(f"{business_process_name(model)} | {bot_role(bot, model)}")),
        steps(False),
        exception_steps=steps(True),
    )


def process_pages(bot: Bot, model: ExportModel, design: MapDesign) -> list[MapPage]:
    drawn = design.pages(f"workflow:{bot.key}", f"{bot_identifiers(model)[bot.key]} process map")
    return drawn or phase_flow_pages(bot, model, design)


def solution_architecture_pages(model: ExportModel, design: MapDesign) -> list[MapPage]:
    identifiers = bot_identifiers(model)
    bots = [
        PlatformBot(identifier, str(sanitize(model.bot_by_key[key].name)), bot_role(model.bot_by_key[key], model),
                    str(sanitize(bot_purpose(model.bot_by_key[key], model))))
        for key, identifier in identifiers.items()
    ]
    nodes = []
    for spec in design.systems:
        flows = [flow for flow in design.flows if flow.system == spec.key]
        count = sum(
            spec.kind in action_system_kinds(action) for bot in model.bots for action in bot.actions
        )
        nodes.append(SystemNode(
            spec.key, spec.name, spec.kind, spec.detail,
            "; ".join(f"{identifiers[flow.bot]}: {flow.label}" for flow in flows),
            f"{count} action{'s' if count != 1 else ''}",
        ))
    return system_architecture_pages(
        str(sanitize(business_process_name(model))) + " | Solution architecture",
        "Automation Anywhere 360 bots and the systems their actions use",
        bots, nodes,
    )


def orchestration_pages(model: ExportModel) -> list[MapPage]:
    identifiers = bot_identifiers(model)
    incoming = Counter(edge.target for edge in model.task_edges)
    items = []
    for key, identifier in identifiers.items():
        bot = model.bot_by_key[key]
        kind = "entry" if key in model.entries else ("shared" if incoming[key] > 1 else "subtask")
        applications = unique_ordered(action_application(action, bot) for action in bot.actions)
        items.append(MapItem(
            identifier,
            str(sanitize(bot.name)),
            str(sanitize(bot_purpose(bot, model))),
            str(sanitize("; ".join(applications) or "Automation Anywhere 360")),
            f"{len(bot.actions)} source action(s)",
            kind,
        ))
    links = [
        MapLink(identifiers[edge.source], identifiers[edge.target], edge.kind)
        for edge in model.task_edges
    ]
    return architecture_map_pages(
        str(sanitize(business_process_name(model))) + " | Bot architecture", items, links,
    )


def add_map_pages(document: Any, pages: list[MapPage], scope: str, label: str = "Process map",
                  *, break_first: bool = True) -> None:
    for index, page in enumerate(pages, 1):
        if page.width != PAGE_WIDTH or page.height > MAX_PAGE_HEIGHT or page.minimum_font_size < MIN_FONT_SIZE:
            raise ValueError(f"Process map {scope} is outside readable page bounds.")
        heading = document.add_heading(f"{label} | {index} of {len(pages)}", level=2)
        heading.paragraph_format.page_break_before = break_first or index > 1
        heading.paragraph_format.keep_with_next = True
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_after = Pt(0)
        shape = paragraph.add_run().add_picture(page.image, width=Inches(7))
        shape._inline.docPr.set("title", page.caption)
        shape._inline.docPr.set("descr", json.dumps({
            "schema": "sherlock-map/v1",
            "scope": scope,
            "items": page.item_keys,
            "links": page.link_indexes,
            "min_font": page.minimum_font_size,
        }))


def require_report_level(report_level: str) -> None:
    if report_level not in REPORT_LEVELS:
        raise ValueError(f"Unknown report level {report_level!r}; choose high-level or detailed.")


def write_document(model: ExportModel, output: Path, report_level: str = "detailed",
                   design: MapDesign | None = None) -> int:
    """Write the report and return the number of embedded map pages."""
    require_report_level(report_level)
    detailed = report_level == "detailed"
    design = design or deterministic_design(model)
    document = Document()
    document.core_properties.title = f"AA360 {'Detailed' if detailed else 'High-level'} Process Documentation"
    document.core_properties.subject = "Multi-bot Automation Anywhere 360 process documentation"
    document.core_properties.author = "Generated from AA360 export"
    document.core_properties.keywords = (
        f"sherlock;report-level={report_level};version={PARSER_VERSION};map-design={design.origin};"
        f"diagrams={'model-svg' if design.diagrams else 'sherlock'};narrative={'model' if design.narrative else 'none'}"
    )

    section = document.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin = section.bottom_margin = Mm(13)
    section.left_margin = section.right_margin = Mm(14)
    styles = document.styles
    styles["Normal"].font.name = "Aptos"
    styles["Normal"].font.size = Pt(9)
    styles["Normal"].paragraph_format.space_after = Pt(4)
    for name, size, color in (("Title", 24, "17365D"), ("Heading 1", 17, "17365D"), ("Heading 2", 13, "2F5597"), ("Heading 3", 10, "1F4E78")):
        styles[name].font.name = "Aptos Display"
        styles[name].font.size = Pt(size)
        styles[name].font.color.rgb = RGBColor.from_string(color)
    if "AA360 Action" not in [style.name for style in styles]:
        action_style = styles.add_style("AA360 Action", WD_STYLE_TYPE.PARAGRAPH)
    else:
        action_style = styles["AA360 Action"]
    action_style.font.name = "Aptos"
    action_style.font.size = Pt(8)
    action_style.paragraph_format.space_before = Pt(1)
    action_style.paragraph_format.space_after = Pt(2)
    action_style.paragraph_format.line_spacing = 1.0

    footer = section.footer.paragraphs[0]
    footer.add_run("AA360 Process Documentation  |  ")
    add_page_number(footer)
    for run in footer.runs:
        run.font.size = Pt(7.5)
        run.font.color.rgb = RGBColor.from_string("666666")

    title = document.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    process_name = str(sanitize(business_process_name(model)))
    title.add_run(process_name)
    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run(f"Automation Anywhere 360 | {'Detailed' if detailed else 'High-level'} report")
    run.bold = True
    run.font.size = Pt(13)
    run.font.color.rgb = RGBColor.from_string("2F5597")

    narrative = design.narrative
    numbers = iter(range(1, 100))

    def section_heading(text: str, *, page_break: bool = False) -> int:
        number = next(numbers)
        document.add_heading(f"{number}. {text}", level=1).paragraph_format.page_break_before = page_break
        return number

    def purpose(bot: Bot) -> str:
        if narrative and bot.key in narrative.purposes:
            return narrative.purposes[bot.key]
        return str(sanitize(bot_purpose(bot, model)))

    if narrative:
        section_heading("Executive Summary")
        for text in narrative.executive_summary:
            document.add_paragraph(text)
    section_heading("Process Overview")
    entries = [model.bot_by_key[key] for key in model.entries]
    if narrative:
        for text in narrative.process_overview:
            document.add_paragraph(text)
        note = ("Narrative sections were written by an AI model from the bots' source actions and checked by Sherlock "
                "for evidence references, secrets and formatting. Confirm business intent with the process owner.")
    else:
        for bot in entries:
            document.add_paragraph(purpose(bot))
        note = "Descriptions are inferred from the included actions and relationships, not an external business specification."
    document.add_paragraph(note).runs[0].italic = True
    section_heading("Bots and Subtasks")
    identifiers = bot_identifiers(model)
    for key, identifier in identifiers.items():
        bot = model.bot_by_key[key]
        paragraph = document.add_paragraph(style="List Bullet")
        paragraph.add_run(f"{identifier} | {str(sanitize(bot.name))}").bold = True
        paragraph.add_run(f" | {bot_role(bot, model)}. {purpose(bot)}")
        outgoing = [edge for edge in model.task_edges if edge.source == bot.key]
        if outgoing:
            relationships = "; ".join(
                f"{edge.kind}: {identifiers[edge.target]} ({str(sanitize(model.bot_by_key[edge.target].name))})"
                for edge in outgoing
            )
            paragraph.add_run(f" | {relationships}")
        for resource in model.resources:
            if resource.source == bot.key and resource.kind == "Unresolved task/subtask reference":
                document.add_paragraph(
                    f"Unresolved task/subtask reference: {str(sanitize(display_path(resource.target)))}. "
                    "This bot was not resolved in the export; no actions have been invented.",
                    style="List Bullet",
                )
    if not model.task_edges and len(model.bots) > 1:
        document.add_paragraph(
            "No included cross-bot relationship was detected. These bots are included components, not an inferred execution chain."
        )
    document.add_paragraph(
        "Entry means no incoming included relationship (or a cycle fallback), not proof of scheduling. "
        "Calls means an action reference; Depends on means a manifest dependency, not execution order."
    )

    section_heading("Solution Architecture", page_break=True)
    document.add_paragraph(
        "Automation Anywhere 360 bots and the external systems their actions use. Every system and connection "
        "is evidenced by included actions; labels summarise operations, not runtime order or frequency."
    )
    architecture = design.pages("system-architecture", "Solution architecture")
    add_map_pages(document, architecture or solution_architecture_pages(model, design), "system-architecture",
                  "System architecture", break_first=False)
    if len(model.bots) > 1:
        document.add_paragraph(
            "Bot relationships use bounded caller/subtask sheets. Repeated bot IDs are references to the same "
            "component, not duplicate bots. Each included relationship is shown once."
        )
        add_map_pages(document, orchestration_pages(model), "architecture", "Bot relationships")

    section_heading("End-to-End Process Map", page_break=True)
    document.add_paragraph(
        "Each numbered card is a business phase in source order, with the systems it uses and the source actions "
        "it covers. Decision and loop badges mark phases containing If/Else or Loop logic; they do not imply that "
        "every branch executes. Red Catch cards run only when an error is raised."
    )
    flow_bots = [model.bot_by_key[key] for key in model.entries] or model.bots[:1]
    for position, bot in enumerate(flow_bots):
        add_map_pages(document, process_pages(bot, model, design), f"workflow:{bot.key}",
                      f"Process flow | {bot_identifiers(model)[bot.key]}", break_first=position > 0)
    if narrative:
        for title, keys in NARRATIVE_SECTIONS:
            section_heading(title, page_break=True)
            for key in keys:
                if len(keys) > 1:
                    document.add_heading(NARRATIVE_LISTS[key][0], level=2)
                for finding in narrative.findings.get(key, ()):
                    paragraph = document.add_paragraph(style="List Bullet")
                    paragraph.add_run(finding.title).bold = True
                    paragraph.add_run(f". {finding.detail}")
                    if finding.evidence:
                        evidence = paragraph.add_run(f"  [Evidence: {finding.evidence}]")
                        evidence.font.size = Pt(7.5)
                        evidence.font.color.rgb = RGBColor.from_string("666666")
        document.add_paragraph(
            "Recommendations and AI opportunities are AI-generated suggestions for review, not validated designs."
        ).runs[0].italic = True
    if not detailed:
        output.parent.mkdir(parents=True, exist_ok=True)
        document.save(output)
        return len(document.inline_shapes)

    section_heading("Resource Dependencies", page_break=True)
    for bot in model.bots:
        resources = [
            resource for resource in model.resources
            if resource.source == bot.key and resource.kind != "Unresolved task/subtask reference"
        ]
        if resources:
            document.add_paragraph(str(sanitize(bot.name)), style="Heading 2")
            for name in summarize_resources(resources):
                document.add_paragraph(str(sanitize(name)), style="List Bullet")
    global_resources = [resource for resource in model.resources if not resource.source]
    for name in summarize_resources(global_resources):
        document.add_paragraph(str(sanitize(name)), style="List Bullet")
    if not model.resources:
        document.add_paragraph("No non-task resource dependencies were identified.")
    total_actions = sum(len(bot.actions) for bot in model.bots)
    document.add_paragraph(
        f"Coverage: {len(model.bots)} task bot(s), {total_actions} action(s), "
        f"{len(model.task_edges)} task relationship(s), and {len(model.resources)} resource dependency record(s)."
    )
    actions_number = section_heading("Action Steps")
    document.add_paragraph(
        "Actions are listed in serialized execution-tree order and grouped under the process-map phases. "
        "Indentation represents child actions, loops, decisions, Catch branches, and Else branches. "
        "Every configured attribute and result mapping is included."
    )
    for bot_index, bot in enumerate(model.bots, start=1):
        document.add_heading(f"{actions_number}.{bot_index} {str(sanitize(bot.name))}", level=2)
        document.add_paragraph(f"Repository path: {str(sanitize(display_path(bot.repo_path)))}")
        if bot not in flow_bots:
            add_map_pages(document, process_pages(bot, model, design), f"workflow:{bot.key}",
                          f"Process flow | {bot_identifiers(model)[bot.key]}")
        owner = {sequence: phase for phase in design.phases[bot.key] for sequence in phase.sequences}
        current: Phase | None = None
        started: set[str] = set()
        for action in bot.actions:
            phase = owner.get(action.sequence)
            if phase is not None and phase is not current:
                name = f"Catch {phase.label}" if phase.exception else f"Phase {phase.label}"
                if phase.key in started:
                    name += " (continued)"
                span = phase_metadata(phase, bot).split(" | ")[0].lower()
                document.add_heading(f"{name} | {phase.title} | {span}", level=3)
                if phase.narrative and phase.key not in started:
                    story = document.add_paragraph(phase.narrative)
                    story.runs[0].italic = True
                    story.runs[0].font.color.rgb = RGBColor.from_string("2F3B4C")
                started.add(phase.key)
                current = phase
            paragraph = document.add_paragraph(style="AA360 Action")
            paragraph.paragraph_format.left_indent = Inches(0.05 + min(action.depth, 6) * 0.22)
            paragraph.paragraph_format.right_indent = Inches(0.03)
            fill, border = action_colors(action)
            shade_action(paragraph, fill, border)
            number = paragraph.add_run(f"{action.sequence}.  ")
            number.bold = True
            number.font.size = Pt(8)
            number.font.color.rgb = RGBColor.from_string("595959")
            if action.depth:
                branch = paragraph.add_run("↳ ")
                branch.bold = True
                branch.font.color.rgb = RGBColor.from_string(border)
            title_run = paragraph.add_run(str(sanitize(action_title(action))))
            title_run.bold = True
            title_run.font.size = Pt(8.5)
            title_run.font.color.rgb = RGBColor.from_string("C00000" if not action.enabled else "1F1F1F")
            if not action.enabled:
                disabled = paragraph.add_run("  [DISABLED]")
                disabled.bold = True
                disabled.font.color.rgb = RGBColor.from_string("C00000")
            configs = compact_configs(action.node)
            if configs:
                paragraph.add_run().add_break()
                detail = paragraph.add_run("  |  ".join(f"{name}: {value}" for name, value in configs))
                detail.font.name = "Aptos"
                detail.font.size = Pt(7.2)
                detail.font.color.rgb = RGBColor.from_string("555555")
        if bot_index < len(model.bots):
            document.add_page_break()

    section_heading("Documentation Notes")
    digest = hashlib.sha256()
    for bot in model.bots:
        digest.update(bot.definition_bytes())
    design_note = (
        "a model-authored design, validated by Sherlock against the source actions"
        if design.origin == "model-authored" else "Sherlock's deterministic design from explicit Step titles, "
        "stage assignments, subtask calls and system evidence"
    )
    if design.diagrams:
        design_note += ("; the diagrams were drawn by the model as static SVG, checked by Sherlock for safety, "
                        "legibility and phase/system coverage, then rendered")
    notes = [
        "Package and variable inventories are intentionally omitted because usage is shown directly in the action rows.",
        f"Process phases and the solution architecture use {design_note}. Every action belongs to exactly one phase; "
        "each system, decision, loop and subtask badge is backed by included actions.",
        ("The executive summary, overview, bot purposes, phase narratives, inputs, outputs, rules, controls, risks, "
         "improvements and AI opportunities were written by an AI model from a secrets-redacted outline of the "
         "source actions. Sherlock checked them for valid action evidence, length, HTML and secret-like text; "
         "it cannot verify business intent.") if narrative else
        "Overview text is rule-based; no AI narrative design was supplied.",
        "Credential Vault references are retained as metadata; literal secret-like values are redacted.",
        "Recorder actions show readable control, selector, action, input, timing, and screen-region details; encoded UI-object blobs and screenshot metadata are intentionally omitted.",
        "HTML-formatted messages are converted to readable plain text while preserving their content.",
        "Task relationships are resolved from both manifest dependencies and task-reference values in action configurations.",
        "Files that are not task bots are retained as resource dependencies rather than expanded as action flows.",
        f"Combined task-definition SHA-256: {digest.hexdigest()}",
        f"Generated: {model.generated_at.strftime('%Y-%m-%d %H:%M:%S %Z')}",
        f"Sherlock version: {PARSER_VERSION}. Report level: {report_level}.",
    ]
    if model.input_mode == "zip-stream":
        notes.insert(
            0,
            f"Large-export mode indexed {model.input_entries:,} ZIP entries and read only {model.selected_bytes_read:,} selected manifest/task bytes; full extraction was avoided.",
        )
        notes.insert(1, f"Normalized-model cache: {'hit' if model.cache_hit else 'miss/write'}. Archive fingerprint: {model.fingerprint}.")
    for note in notes:
        document.add_paragraph(note, style="List Bullet")
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(output)
    return len(document.inline_shapes)


def validate_document(model: ExportModel, output: Path, report_level: str = "detailed",
                      design: MapDesign | None = None) -> list[str]:
    require_report_level(report_level)
    design = design or deterministic_design(model)
    errors: list[str] = []
    document = Document(output)
    rows = [paragraph for paragraph in document.paragraphs if paragraph.style.name == "AA360 Action"]
    expected_actions = [action for bot in model.bots for action in bot.actions] if report_level == "detailed" else []
    if len(rows) != len(expected_actions):
        errors.append(f"Document contains {len(rows)} action rows; expected {len(expected_actions)}.")
    for action, row in zip(expected_actions, rows):
        for name, value in compact_configs(action.node):
            if f"{name}: {value}" not in row.text:
                errors.append(f"Missing configuration in action {action.sequence}: {name}")
                break
        if action.package == "Recorder":
            if "Blob:" in row.text or re.search(r"\beyJ[A-Za-z0-9+/=_-]{200,}", row.text):
                errors.append(f"Recorder action {action.sequence} contains encoded UI-object data.")
            if len(row.text) > 2_500:
                errors.append(f"Recorder action {action.sequence} is not sufficiently compact ({len(row.text)} characters).")
    image_count = len(document.inline_shapes)
    if image_count < 1:
        errors.append("No process-map image is embedded.")
    if document.tables:
        errors.append(f"Unexpected detailed tables found: {len(document.tables)}")
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    if f"report-level={report_level}" not in document.core_properties.keywords:
        errors.append("Document report-level metadata does not match the requested mode.")
    if f"map-design={design.origin}" not in document.core_properties.keywords:
        errors.append("Document map-design metadata does not match the design used.")
    narrative = design.narrative
    if f"narrative={'model' if narrative else 'none'}" not in document.core_properties.keywords:
        errors.append("Document narrative metadata does not match the design used.")
    if narrative:
        headings = [p.text for p in document.paragraphs if p.style.name.startswith("Heading")]
        for heading in ("Executive Summary", *(title for title, _ in NARRATIVE_SECTIONS)):
            if not any(heading in text for text in headings):
                errors.append(f"AI narrative section is missing: {heading}.")
        expected_text = [*narrative.executive_summary, *narrative.process_overview, *narrative.purposes.values()]
        expected_text += [finding.title for findings in narrative.findings.values() for finding in findings]
        if report_level == "detailed":
            expected_text += [phase.narrative for phases in design.phases.values() for phase in phases if phase.narrative]
        all_text = "\n".join(p.text for p in document.paragraphs)
        missing = [item for item in expected_text if item not in all_text]
        if missing:
            errors.append(f"Document omits {len(missing)} AI narrative item(s), e.g. {missing[0][:60]!r}.")
    if report_level == "high-level":
        for heading in ("Resource Dependencies", "Action Steps", "Documentation Notes"):
            if any(heading in paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")):
                errors.append(f"High-level report unexpectedly includes {heading}.")
    scopes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for shape in document.inline_shapes:
        description = shape._inline.docPr.get("descr", "")
        try:
            metadata = json.loads(description)
        except (json.JSONDecodeError, TypeError):
            errors.append("Process map is missing layout/coverage metadata.")
            continue
        if not isinstance(metadata, dict) or metadata.get("schema") != "sherlock-map/v1":
            errors.append("Process map has invalid layout/coverage metadata.")
            continue
        scope = metadata.get("scope")
        if not isinstance(scope, str):
            errors.append("Process map has no scope.")
            continue
        scopes[scope].append(metadata)
        minimum_font = metadata.get("min_font")
        if not isinstance(minimum_font, (int, float)) or minimum_font < MIN_FONT_SIZE:
            errors.append("Process map text is below the minimum readable font size.")
        if shape.width != Inches(7) or shape.height > Inches(7 * MAX_PAGE_HEIGHT / PAGE_WIDTH) + 10:
            errors.append("Process map is shrunk or exceeds the Word-page bounds.")
        image_id = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
        image_part = document.part.related_parts[image_id]
        with Image.open(BytesIO(image_part.blob)) as image:
            if image.width != PAGE_WIDTH or image.height > MAX_PAGE_HEIGHT:
                errors.append("Embedded map exceeds the fixed pixel bounds.")
            if isinstance(minimum_font, (int, float)):
                effective_points = minimum_font * 72 * (shape.width / Inches(1)) / image.width
                if effective_points < 8.7:
                    errors.append("Embedded map font is below 8.7 pt after Word scaling.")
    system_items = {item for page in scopes.get("system-architecture", []) for item in page.get("items", [])}
    if not scopes.get("system-architecture") or not {spec.key for spec in design.systems} <= system_items:
        errors.append("Solution architecture does not show every evidenced system.")
    if len(model.bots) > 1:
        pages = scopes.get("architecture", [])
        if {item for page in pages for item in page.get("items", [])} != set(bot_identifiers(model).values()):
            errors.append("Architecture maps do not cover every included bot.")
        if Counter(link for page in pages for link in page.get("links", [])) != Counter(range(len(model.task_edges))):
            errors.append("Architecture maps do not cover each task relationship exactly once.")
    if re.search(r"(?is)<(?:html|body|div|p|table|tr|td|th|br|span|strong)\b", text):
        errors.append("Document contains raw HTML markup.")
    for bot in model.bots:
        if str(sanitize(bot.name)) not in text:
            errors.append(f"Missing bot section: {bot.name}")
        phases = design.phases.get(bot.key, [])
        if Counter(sequence for phase in phases for sequence in phase.sequences) != Counter(action.sequence for action in bot.actions):
            errors.append(f"Process phases do not cover each source action exactly once for {bot.name}.")
        if report_level == "detailed" or bot.key in model.entries or len(model.bots) == 1:
            pages = scopes.get(f"workflow:{bot.key}", [])
            if not pages or Counter(item for page in pages for item in page.get("items", [])) != Counter(phase.key for phase in phases):
                errors.append(f"Process maps do not show every phase exactly once for {bot.name}.")
        for phase in phases:
            if phase.title in GENERIC_STAGE_TITLES:
                errors.append(f"Process map for {bot.name} contains a generic phase: {phase.title}")
            if not phase.summary:
                errors.append(f"Process map for {bot.name} has an empty phase summary: {phase.title}")
    for resource in model.resources:
        if resource.kind == "Unresolved task/subtask reference" and str(sanitize(display_path(resource.target))) not in text:
            errors.append("Document omits an unresolved task/subtask reference.")
    if output.stat().st_size < 10_000:
        errors.append("Generated Word document is unexpectedly small.")
    return errors


def default_output(source: Path) -> Path:
    if source.is_dir():
        base = source.name
        parent = Path.cwd()
    else:
        base = source.stem
        parent = Path.cwd()
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("_") or "AA360_Export"
    return parent / "AA360_Documentation" / f"{safe_name}_AA360_Documentation.docx"


def documentation_output(model: ExportModel, output_dir: Path, report_level: str) -> Path:
    """Dated, versioned, mode-specific report path inside a process-specific folder."""
    process = process_slug(model)
    suffix = "High_Level" if report_level == "high-level" else "Detailed"
    filename = f"{process}_AA360_Documentation_{model.generated_at:%Y%m%d}_v{PARSER_VERSION}_{suffix}.docx"
    return output_dir / f"{process}_Documentation" / filename


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="AA360 export ZIP, extracted export folder, or task-bot file")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output", type=Path, help="Output .docx path")
    destination.add_argument(
        "--output-dir", type=Path,
        help="Folder in which Sherlock creates <Process>_Documentation and names a dated, versioned, mode-specific report",
    )
    parser.add_argument(
        "--report-level", choices=(*REPORT_LEVELS, "pad"), default="detailed",
        help="high-level: purpose, maps and subtasks only; detailed: overview plus all actions (default); "
             "pad: AI-translated Power Automate Desktop migration guide",
    )
    parser.add_argument("--cache-dir", type=Path, help="Normalized-model cache directory")
    parser.add_argument("--no-cache", action="store_true", help="Disable normalized-model cache reads and writes")
    parser.add_argument(
        "--max-json-mb",
        type=int,
        default=DEFAULT_MAX_JSON_BYTES // 1024 // 1024,
        help="Maximum size of a selected manifest/task JSON entry (default: 50 MB)",
    )
    parser.add_argument("--evidence-bundle", type=Path, help="Write a small sanitized JSON evidence bundle for remote analysis")
    parser.add_argument(
        "--bundle-redaction",
        choices=("strict", "secrets"),
        default="strict",
        help="Evidence-bundle redaction profile (default: strict)",
    )
    parser.add_argument("--bundle-only", action="store_true", help="Create the evidence bundle without generating DOCX")
    parser.add_argument(
        "--design-brief", action="store_true",
        help="Write a redacted design brief from which the chat model authors diagrams and narrative, instead of a report",
    )
    parser.add_argument(
        "--brief-redaction", choices=BRIEF_REDACTIONS, default="secrets",
        help="Design-brief redaction: secrets removes literal secrets only (default); strict also removes "
             "emails, paths, servers and SQL",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source = args.source.expanduser().resolve()
    output = None if args.output_dir else (args.output or default_output(source)).expanduser().resolve()
    if args.bundle_only and not args.evidence_bundle:
        print("ERROR: --bundle-only requires --evidence-bundle.", file=sys.stderr)
        return 2
    if args.max_json_mb < 1:
        print("ERROR: --max-json-mb must be at least 1.", file=sys.stderr)
        return 2
    try:
        with prepare_input(
            source,
            cache_dir=args.cache_dir,
            use_cache=not args.no_cache,
            max_json_bytes=args.max_json_mb * 1024 * 1024,
        ) as prepared:
            model = load_export(source, prepared)
            if args.evidence_bundle:
                bundle_path = args.evidence_bundle.expanduser().resolve()
                write_evidence_bundle(model, bundle_path, args.bundle_redaction)
                print(f"Evidence bundle: {bundle_path} ({bundle_path.stat().st_size:,} bytes, {args.bundle_redaction} redaction)")
            if not args.bundle_only and args.report_level == "pad":
                from sherlock_aa360 import pad
                if output is None:
                    output = pad.pad_output(model, args.output_dir.expanduser().resolve())
                return pad.run(model, source, output)
            if not args.bundle_only:
                if output is None:
                    output = documentation_output(model, args.output_dir.expanduser().resolve(), args.report_level)
                brief_path, design_path = design_paths(output, model)
                if args.design_brief:
                    write_design_brief(model, brief_path, design_path, args.brief_redaction)
                    print(f"Design brief: {brief_path} ({brief_path.stat().st_size:,} bytes, {args.brief_redaction} redaction)")
                    print(f"Map design target: {design_path}")
                    print(f"Design fingerprint: {design_fingerprint(model)}")
                    return 0
                try:
                    design, design_origin = load_map_design(model, design_path)
                except MapDesignError as exc:
                    for error in exc.errors:
                        print(f"ERROR: {error}", file=sys.stderr)
                    return 1
                map_pages = write_document(model, output, args.report_level, design)
                errors = validate_document(model, output, args.report_level, design)
                if errors:
                    for error in errors:
                        print(f"ERROR: {error}", file=sys.stderr)
                    return 1
            print(f"Task bots: {len(model.bots)}")
            print(f"Entry bots: {', '.join(model.bot_by_key[key].name for key in model.entries)}")
            print(f"Task relationships: {len(model.task_edges)}")
            for edge in model.task_edges:
                print(f"  {model.bot_by_key[edge.source].name} --{edge.kind}--> {model.bot_by_key[edge.target].name}")
            print(f"Resource dependencies: {len(model.resources)}")
            actions = [action for bot in model.bots for action in bot.actions]
            print(f"Actions: {len(actions)}")
            if not args.bundle_only:
                print(f"Report level: {args.report_level}")
                print(f"Action rows rendered: {len(actions) if args.report_level == 'detailed' else 0}")
                print(f"Recorder rows rendered: {sum(action.package == 'Recorder' for action in actions) if args.report_level == 'detailed' else 0}")
                phases = [phase for bot_phases in design.phases.values() for phase in bot_phases]
                print(f"Map design: {design_origin}")
                print(f"Process phases: {sum(not p.exception for p in phases)} normal, {sum(p.exception for p in phases)} Catch")
                print(f"Systems: {len(design.systems)} ({', '.join(spec.name for spec in design.systems)})")
                print(f"Map pages: {map_pages}")
                if design.narrative:
                    count = sum(len(items) for items in design.narrative.findings.values())
                    print(f"Narrative: AI-authored (validated), {count} findings, "
                          f"{sum(bool(p.narrative) for p in phases)} phase narratives")
                else:
                    print("Narrative: rule-based (no AI narrative in the design)")
            unresolved = [resource for resource in model.resources if resource.kind == "Unresolved task/subtask reference"]
            print(f"Unresolved task references: {len(unresolved)}")
            for resource in unresolved:
                print(f"  {str(sanitize(display_path(resource.target)))}")
            print(f"Input mode: {model.input_mode}")
            if model.input_mode == "zip-stream":
                archive_size = source.stat().st_size
                percentage = (model.selected_bytes_read / archive_size * 100) if archive_size else 0
                print(f"Archive entries indexed: {model.input_entries:,}")
                print(f"Selected bytes read: {model.selected_bytes_read:,} of {archive_size:,} ({percentage:.4f}%)")
                print("Full extraction: avoided")
                print(f"Normalized cache: {'hit' if model.cache_hit else ('disabled' if args.no_cache else 'miss/write')}")
            if not args.bundle_only:
                print("Validation: passed")
                print(f"Word: {output} ({output.stat().st_size:,} bytes)")
            return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
