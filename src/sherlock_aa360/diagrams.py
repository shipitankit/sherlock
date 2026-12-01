"""Validate and rasterize model-authored SVG diagrams.

A chat model designs the process map and solution architecture as SVG pages. Sherlock never trusts
that markup: it accepts only a small static SVG vocabulary (no scripts, links, external resources,
images, CSS imports, entities or event handlers), checks page bounds and font sizes, reads the
``data-sherlock`` coverage keys, and rasterizes the page in a headless Chromium browser as an
``<img>``, where image documents can neither run scripts nor load external resources.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image

from sherlock_aa360.maps import MAX_PAGE_HEIGHT, MIN_FONT_SIZE, PAGE_WIDTH

SVG_NS = "http://www.w3.org/2000/svg"
MAX_SVG_BYTES = 2 * 1024 * 1024
RENDER_TIMEOUT_SECONDS = 90
KEY_ATTRIBUTE = "data-sherlock"
ALLOWED_ELEMENTS = frozenset({
    "svg", "g", "defs", "title", "desc", "rect", "circle", "ellipse", "line", "polyline", "polygon", "path",
    "text", "tspan", "marker", "linearGradient", "radialGradient", "stop", "clipPath", "pattern", "symbol", "use",
    "filter", "feDropShadow", "feGaussianBlur", "feOffset", "feFlood", "feComposite", "feMerge", "feMergeNode",
    "feBlend", "feColorMatrix",
})
TEXT_ELEMENTS = frozenset({"text", "tspan"})
URL_REFERENCE = re.compile(r"url\(\s*(['\"]?)([^)'\"]*)\1\s*\)", re.IGNORECASE)
FONT_SIZE_STYLE = re.compile(r"(?:^|;)\s*font-size\s*:\s*([^;]+)", re.IGNORECASE)
LENGTH = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(px)?\s*$")


@dataclass(frozen=True)
class SvgInspection:
    width: int
    height: int
    minimum_font_size: float
    keys: tuple[str, ...]
    key_text: dict[str, str]
    texts: tuple[str, ...]


@dataclass(frozen=True)
class DiagramPage:
    file: str
    png: bytes
    inspection: SvgInspection


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _font_size(element: ET.Element, inherited: float | None) -> tuple[float | None, str | None]:
    values = [element.get("font-size")]
    style = element.get("style") or ""
    if match := FONT_SIZE_STYLE.search(style):
        values.append(match.group(1))
    size = inherited
    for value in values:
        if value is None:
            continue
        match = LENGTH.match(value)
        if not match:
            return size, f"unsupported font-size {value.strip()!r}; use a number of pixels"
        size = float(match.group(1))
    return size, None


def inspect_svg(data: bytes) -> tuple[SvgInspection | None, list[str]]:
    """Return the safe, measurable facts of an SVG page or the reasons it is rejected."""
    if len(data) > MAX_SVG_BYTES:
        return None, [f"SVG is larger than {MAX_SVG_BYTES // 1024 // 1024} MB."]
    head = data[:4096].decode("utf-8", "replace").upper()
    if "<!DOCTYPE" in head or "<!ENTITY" in data.decode("utf-8", "replace").upper():
        return None, ["SVG must not contain DOCTYPE or ENTITY declarations."]
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        return None, [f"SVG is not well-formed XML: {exc}."]
    errors: list[str] = []
    if root.tag != f"{{{SVG_NS}}}svg":
        return None, ["Root element must be <svg xmlns=\"http://www.w3.org/2000/svg\">."]
    width, height = root.get("width", ""), root.get("height", "")
    if not (width.isdigit() and height.isdigit()):
        return None, ["<svg> needs integer width and height attributes in pixels."]
    page_width, page_height = int(width), int(height)
    if page_width != PAGE_WIDTH or not 200 <= page_height <= MAX_PAGE_HEIGHT:
        errors.append(f"Page must be {PAGE_WIDTH} px wide and 200-{MAX_PAGE_HEIGHT} px high (got {width}x{height}).")
    view_box = (root.get("viewBox") or "").replace(",", " ").split()
    if view_box != ["0", "0", width, height]:
        errors.append(f"viewBox must be \"0 0 {width} {height}\" so text sizes are true pixels.")

    keys: list[str] = []
    key_text: dict[str, str] = {}
    texts: list[str] = []
    fonts: list[float] = []

    def visit(element: ET.Element, inherited: float | None) -> None:
        name = _local(element.tag)
        if not isinstance(element.tag, str) or not element.tag.startswith(f"{{{SVG_NS}}}"):
            errors.append(f"Element {element.tag!r} is outside the SVG namespace.")
            return
        if name not in ALLOWED_ELEMENTS:
            errors.append(f"Element <{name}> is not allowed; use static shapes, paths and text only.")
            return
        for attribute, value in element.attrib.items():
            local = _local(attribute).casefold()
            if local.startswith("on"):
                errors.append(f"Event-handler attribute {local!r} is not allowed.")
            elif local == "href" and not value.startswith("#"):
                errors.append("Only internal '#id' references are allowed.")
            elif local == "style" and ("@import" in value.casefold() or "expression(" in value.casefold()):
                errors.append("Inline style must not import or evaluate resources.")
            for match in URL_REFERENCE.finditer(value):
                if not match.group(2).startswith("#"):
                    errors.append("url() references must point to an internal '#id'.")
        size, problem = _font_size(element, inherited)
        if problem:
            errors.append(problem)
        if name in TEXT_ELEMENTS:
            own = " ".join(part.strip() for part in (element.text,) if part and part.strip())
            if own:
                if size is None:
                    errors.append(f"Text {own[:40]!r} has no font-size.")
                else:
                    fonts.append(size)
                texts.append(own)
        key = element.get(KEY_ATTRIBUTE)
        if key is not None:
            if not re.fullmatch(r"[A-Za-z0-9:_-]{1,40}", key):
                errors.append(f"Invalid {KEY_ATTRIBUTE} value {key!r}.")
            keys.append(key)
            key_text[key] = " ".join(
                " ".join("".join(node.itertext()).split()) for node in element.iter() if _local(node.tag) == "text"
            )
        for child in element:
            visit(child, size)
            if child.tail and child.tail.strip() and name in TEXT_ELEMENTS:
                tail = child.tail.strip()
                texts.append(tail)
                if size is not None:
                    fonts.append(size)

    visit(root, None)
    if not texts:
        errors.append("SVG page contains no text.")
    if fonts and min(fonts) < MIN_FONT_SIZE:
        errors.append(f"Smallest font is {min(fonts):g} px; use at least {MIN_FONT_SIZE} px for Word legibility.")
    if errors:
        return None, list(dict.fromkeys(errors))
    return SvgInspection(page_width, page_height, min(fonts), tuple(keys), key_text, tuple(texts)), []


def find_browser() -> Path | None:
    configured = os.environ.get("SHERLOCK_BROWSER")
    candidates = [Path(configured)] if configured else []
    for root in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if root:
            candidates += [
                Path(root, "Microsoft", "Edge", "Application", "msedge.exe"),
                Path(root, "Google", "Chrome", "Application", "chrome.exe"),
            ]
    for name in ("msedge", "chrome", "chromium", "google-chrome"):
        if found := shutil.which(name):
            candidates.append(Path(found))
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def rasterize_svg(data: bytes, width: int, height: int) -> bytes:
    """Render a validated SVG page to PNG as an isolated image inside a headless browser."""
    browser = find_browser()
    if browser is None:
        raise RuntimeError("No Microsoft Edge or Chrome executable was found to render SVG diagrams; set SHERLOCK_BROWSER.")
    with tempfile.TemporaryDirectory(prefix="sherlock-svg-", ignore_cleanup_errors=True) as folder:
        source = Path(folder, "page.svg")
        page = Path(folder, "page.html")
        target = Path(folder, "page.png")
        source.write_bytes(data)
        # Loading the SVG as an <img> adds browser-enforced isolation: image documents never run scripts
        # or fetch external resources, in addition to the allow-list checks in inspect_svg.
        page.write_text(
            "<!DOCTYPE html><html><head><meta charset=\"utf-8\"></head>"
            f"<body style=\"margin:0;background:#fff\"><img src=\"page.svg\" width=\"{width}\" height=\"{height}\" "
            "style=\"display:block\" alt=\"\"></body></html>",
            encoding="utf-8",
        )
        command = [
            str(browser), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--disable-extensions", "--disable-sync", "--no-default-browser-check", "--force-device-scale-factor=1",
            f"--user-data-dir={Path(folder, 'profile')}",
            f"--window-size={width},{height}", f"--screenshot={target}", page.as_uri(),
        ]
        try:
            subprocess.run(command, capture_output=True, timeout=RENDER_TIMEOUT_SECONDS, check=False)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Headless browser timed out while rendering an SVG diagram.") from exc
        if not target.is_file():
            raise RuntimeError("Headless browser did not produce a diagram image.")
        png = target.read_bytes()
    with Image.open(BytesIO(png)) as image:
        if image.size != (width, height):
            raise RuntimeError(f"Rendered diagram is {image.size[0]}x{image.size[1]}, expected {width}x{height}.")
        extrema = image.convert("L").getextrema()
        if extrema[0] == extrema[1]:
            raise RuntimeError("Rendered diagram is blank.")
    return png
