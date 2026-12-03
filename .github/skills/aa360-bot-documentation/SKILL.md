---
name: aa360-bot-documentation
description: 'Generate high-level or detailed Word reports and process maps from Automation Anywhere 360 (AA360) bot exports. Use when asked to document, convert, explain, map, summarize, or create a DOCX from an AA360 ZIP/BXR export, extracted export folder, task bot, master bot, subtasks, dependencies, or multi-bot process.'
argument-hint: 'AA360 export ZIP, extracted folder, or task-bot file; high-level or detailed report'
user-invocable: true
disable-model-invocation: false
---

# AA360 Bot Documentation

Create one evidence-based Word report from an Automation Anywhere 360 export. Offer a high-level business/architecture overview or a detailed report with that same overview plus complete AA360 List-style action documentation. Do not create PDF or Markdown output.

## Inputs

Accept any of these:

- Original AA360 export ZIP — preferred because it retains the manifest and bundled dependencies.
- Extracted AA360 export folder.
- Individual task-bot JSON file when no complete export is available.

If the user gives only a filename, locate it in Downloads. Prefer the ZIP over an extracted folder with the same export name.

Never ask the user to attach or upload a large AA360 ZIP. Process it locally by filesystem path. ZIP inputs must be streamed selectively; never extract the complete archive.

## Report-Level Chat Choice

- Resolve the mode for every report request. If unspecified, ask **"Which report would you like: High-level or Detailed?"**, briefly explain the scope below, and wait for the answer. Do not silently default or carry over a previous request's choice.
- Treat explicit **high-level**, **overview**, or **summary only** as `high-level`; treat **detailed** or **full** as `detailed`. Honor the choice without asking again.
- This is a chat choice, not a native arbitrary VS Code agent toggle.
- Always pass `--report-level high-level` or `--report-level detailed` explicitly when acting as the agent. Direct CLI/API calls retain the backward-compatible `detailed` default.
- **High-level:** only brief evidence-based process/bot descriptions, process/architecture maps, and subtasks with call/dependency semantics and unresolved-reference warnings. No action rows, configuration dumps, resource inventories, or technical Documentation Notes section.
- **Detailed:** the same high-level overview plus resource dependencies, detailed per-bot workflow/stage maps, all action/configuration evidence including disabled/Catch/Else actions, and technical Documentation Notes.
- Mode changes presentation, not discovery: retain the full source model, resource/dependency resolution, security checks, and unresolved-reference warnings in both modes.
- **PAD migration guide:** a request mentioning **PAD**, **Power Automate** or **migration** selects `pad` without asking (plus a report only when one is also requested). It needs one command, with no design brief step:

   `python -m sherlock_aa360 "<export>" --report-level pad --output-dir "<shared workspace>"`

   Follow [PAD migration](./references/pad-migration.md). The command uses GitHub Models when `GITHUB_TOKEN` is set; exit code 3 means you, the chat model, must write the PAD design and rerun the same command.

## Procedure

A report request needs at most one question (the report level) and two terminal commands: a design brief and the report. The chat model designs the process map and architecture diagram in between.

1. Identify the export input with the file search and read tools, not the terminal, and resolve the report-level choice above.
2. Write the strictly redacted design brief, using the shared workspace folder that contains the `Sherlock` project:

   `python -m sherlock_aa360 "<export>" --design-brief --output-dir "<shared workspace>"`

3. Read the brief and [model-drawn diagrams](./references/model-drawn-diagrams.md). With the file edit tools, write `<Process>_Map_Design.json` at the printed target, including the AI narrative (bot purposes, phase narratives, executive summary, process overview, inputs, outputs, business rules, controls, risks, improvements and AI opportunities), and hand-draw the SVG pages it lists: a solution architecture and a process map (with a separate error-handling view) for each entry bot, or each bot for detailed reports. Design each layout for this process rather than reusing a template.
4. Run the report with an explicit report level:

   `python -m sherlock_aa360 "<export>" --report-level high-level --output-dir "<shared workspace>"`

   For detailed output, use `--report-level detailed`. Sherlock creates `<Process>_Documentation\<Process>_AA360_Documentation_<yyyyMMdd>_v<version>_<High_Level|Detailed>.docx` in that folder, outside this Git repository, so the two reports never overwrite each other. Keep exactly these forms, with double-quoted paths and nothing chained before or after them, so the commands can be approved automatically. If the command prints design or diagram `ERROR:` lines, fix the JSON/SVG files and rerun it.

5. Run no other command: no dependency checks (a missing dependency makes the command fail with install instructions), `--help`, ZIP inspection, validation or review scripts, or clean-up. Never delete existing reports, design files or requested evidence bundles.
6. The command enforces [Security and Quality Rules](#security-and-quality-rules) on the design, the SVG pages and the finished document, and exits non-zero with `ERROR:` lines if any check fails. Exit code 0 with `Validation: passed` means the report is complete. On a non-design failure, report the errors and stop; investigate only if the user asks.
7. Report from the command summary:
   - task-bot count
   - entry/master bot selection
   - task relationships
   - resource dependency count
   - selected report level, total source action count, and rendered action-row count (zero for high-level; source count for detailed)
   - map design origin (model-authored with model-drawn SVG pages, or deterministic fallback) and narrative origin (AI-authored or rule-based)
   - input mode and archive entries indexed
   - selected bytes read and extraction avoided
   - normalized-cache hit/miss state
   - output path
8. Surface every unresolved task/subtask reference in either mode and in the final response. Explain that the target could not be resolved from the supplied export; recommend re-exporting with dependencies or checking the referenced path/name. Never hide the warning because the report is high-level.
9. Link the generated Word document from the `Word:` line in the final response and summarize the selected mode and bot/action/dependency coverage. Distinguish source actions discovered from action rows rendered.

The sections below describe what the generator produces and enforces. Use them to explain results or to maintain Sherlock; they are not extra steps during report generation.

## Large Export Processing

- Open ZIP and ZIP64 exports locally; do not upload them to chat or copy their content into the model context.
- Read the central directory, manifest and selected task-bot JSON entries only.
- Do not read or extract package JARs, screenshots, Recorder PNGs, workbooks, drivers or unrelated binary resources.
- Use normalized-model caching for repeated runs. Cache fingerprints must use archive/manifest/task metadata rather than hashing the complete archive.
- Enforce selected-entry size, encryption, entry-count, compression-ratio and bounded-read safeguards.
- Use `--no-cache` only for troubleshooting or parser validation.
- For remote-only analysis, generate a strict thin evidence bundle with `--evidence-bundle`, `--bundle-redaction strict` and `--bundle-only`.
- A strict bundle must redact emails, paths, server names, IP addresses, SQL text and literal secrets, and must not contain raw task JSON or binary data.

Maintainer reference, not needed during report generation: [large-export processing](./references/large-export-processing.md).

## Required Document Layout

### Shared high-level overview (both modes)

1. **Executive Summary and Process Overview** — AI-written when the design has a narrative; otherwise brief rule-based descriptions of the process and each bot's role, purpose, applications, and supported hand-offs. Do not speculate about missing business intent.
2. **Solution Architecture** — a model-drawn diagram of the AA360 platform (Control Room, Credential Vault, Bot Runner), every bot, and every system the bots use with its real name, data objects and labelled interactions.
3. **End-to-End Process Map**
   - Each entry bot: a model-drawn map of its business phases in source order, with systems, loops/decisions and a separate error-handling view.
   - Multiple bots: also a page-bounded architecture atlas per caller with labelled source-to-target call/dependency links. Reuse stable bot IDs across shared/cyclic references and continuation sheets; add bot inventory sheets for isolates.
   - Keep all bots and relationships. Never force one unreadable global graph or treat dependencies as proof of execution order.
   - Bot inventory sheets contain bot descriptions, not resource inventories.
4. **Subtasks and Relationships** — entry bots, subtasks, shared/cyclic relationships, call-versus-dependency semantics, and all unresolved-reference warnings. (In the Word document this is "Bots and Subtasks".)
5. **AI analysis** (with an AI narrative) — Inputs, Outputs and Business Rules; Controls, Risks and Improvements; and AI Opportunities, each item citing its source actions.

High-level stops here: no Action Steps, configuration dumps, resource inventories, or technical Documentation Notes.

### Detailed additions only

6. **Resource Dependencies** — included non-task files such as templates, scripts, drivers, and configuration resources; no AA360 package inventory.
7. **Per-Bot Workflow Maps and Action Steps**
   - Include business-phase process maps for every task bot, with a separate error-handling view, and group action rows under phase headings, each introduced by its AI phase narrative when present.
   - Include every nested action, Catch/Else branch, disabled action, attribute, and return mapping.
   - Use compact AA360 List-style paragraphs with nesting rather than per-action tables.
   - Render Recorder actions as readable control interactions rather than serialized UI-object data.
8. **Documentation Notes** — technical evidence for redaction, dependency resolution, coverage, map-design origin, source hash, streaming, and cache behavior.

## Multi-Bot and Dependency Rules

- Discover all manifest entries with content type `application/vnd.aa.taskbot`.
- Also scan the exported Bots tree for valid task-bot JSON definitions, so missing or incomplete manifests do not hide included subtasks.
- Resolve bot-to-bot relationships from both:
  - manifest `manualDependencies` and `scannedDependencies`
  - task/run/bot command attributes containing repository paths or bot names
- Prefer an explicit action call over a generic manifest dependency when both describe the same relationship.
- Require task-specific evidence for calls. Generic run/execute commands and application/script file paths alone are not task calls or unresolved subtasks; retain genuine missing-task warnings in both modes.
- Determine entry bots as task bots with no incoming relationship, prioritizing names such as Master, Main, Parent, or Orchestrator.
- Discover non-task files such as templates, scripts, drivers, and configuration files as resource dependencies in both modes; do not expand them as bots. Display resource inventories only in detailed reports.
- In detailed reports, group high-volume generated assets, such as GUID-named recorder PNG files, by folder and file type instead of listing every filename.
- If a referenced task bot is absent, label it as an unresolved task/subtask reference. Never invent its steps.
- Support shared subtasks, multiple entry bots, nested subtasks, isolated bots, and cyclic references. Describe every discovered bot; repeat its stable ID/card across atlas sheets as needed without inventing duplicate bots.

Maintainer reference, not needed during report generation: [multi-bot coverage](./references/multi-bot-coverage.md).

## Process Map Quality

- Preserve serialized source order and nesting, but distinguish them from runtime branch/loop execution. Do not collect subtask calls first or globally deduplicate stages in a way that changes sequence.
- Use explicit business terms from bot names, stage variables, Step titles, Recorder menu paths and controls, SQL tables and operations, file names, email subjects, workbook names, and called task bots.
- Distinguish normal-path actions from Error Handler Catch descendants. Put detailed Catch evidence on separate, bot-specific pages, never inline as unconditional normal flow.
- Identify applications such as ASIS, SQL Server and its server name, Microsoft Excel, Outlook/email, shared drives/file systems, browsers, and Automation Anywhere 360.
- Stage cards include specific titles, concise evidence-based detail, application/system badges, and source-action coverage counts; counts do not prove runtime execution.
- Multi-bot atlas cards show stable ID, bot role, purpose, principal applications, source-action count, and labelled source-to-target call/dependency relationships.
- Avoid generic labels such as “Execute business rules,” “Initialise runtime values,” “Read or update database,” or “Send notifications” when the source provides more specific evidence.
- Do not label repeated stages as conditional without source evidence. Preserve actual branch/loop context and never imply both Else alternatives always execute.
- Use top-to-bottom sheets, measured card heights/text wrapping, and approximately 8.7 pt minimum text at 7-inch Word width. Each image is at most 1500 x 1850 pixels; add continuation headers and more sheets instead of shrinking.
- Never merge across application/business boundaries merely to force 16 stages. Retain all relationships/bots across multiple atlas sheets.
- Use C4/flowchart-inspired conventions with explicit legends; do not claim BPMN compliance or fabricate actions, decisions, or conditional labels.

Maintainer reference, not needed during report generation: [process-map design](./references/process-map-design.md). Needed during report generation: [model-drawn diagrams](./references/model-drawn-diagrams.md).

## Recorder and UI Automation Formatting

- Replace generic `Recorder: Capture` headings with the actual interaction, such as clicking a button, selecting a menu item, setting text, or reading a property.
- Show the control type and useful target name, application window variable, automation technology, enabled selector criteria, action value/input, wait/delay options, and screen region.
- Keep useful non-selector metadata such as class, parent, state, and index only when populated.
- Omit base64/binary UI-object blobs, raw serialized objects, thumbnail paths, screenshot paths, and other machine-only capture metadata.
- Convert HTML-formatted messages to readable plain text while preserving message content.
- In detailed reports, never omit a Recorder action merely because its internal capture metadata is suppressed. High-level reports intentionally render no action rows.

Maintainer reference, not needed during report generation: [Recorder formatting](./references/recorder-formatting.md).

## Security and Quality Rules

The generator applies these rules and checks them automatically on every run; a failed check makes the command exit non-zero. Do not re-check them with extra commands or scripts.

- Preserve Credential Vault names, locker names, and attribute names because they are configuration references.
- Redact literal password, token, secret, private-key, and API-key values.
- Retain disabled actions in the discovered model and detailed action rows; do not imply they execute.
- Do not list variables or package versions separately; detailed reports show their usage in action rows.
- Do not use detailed action tables.
- Validate the full source bot/action/dependency model regardless of report level.
- For detailed reports, validate that the Word action-row count equals the combined source action count and every compact configuration value is present, including disabled/Catch/Else actions.
- For high-level reports, validate zero action rows and no configuration dumps, resource inventories, or technical Documentation Notes. All source bots, relationships, and unresolved-reference warnings must still be represented.
- Where Recorder rows are rendered, validate that they contain no encoded blob data, are reasonably compact, and still include actionable control details.
- Validate that the finished document contains no raw HTML markup.
- Validate map scope, stable IDs, relationship completeness/semantics, specific titles, application context, wrapping, legibility, page bounds and continuation headers. Reject unsupported branch labels or invented activities/decisions.
- Validate that detailed normal maps contain no Catch descendants, empty UI stages, or prohibited generic labels; check separate Catch evidence pages.
- For ZIP inputs, validate that full extraction was avoided and report the selected-byte ratio.
- Validate strict evidence bundles for schema, size, required bot/action coverage and sensitive-value redaction.
- Validate model-authored designs against the source: every action owned by exactly one phase, Catch actions only in exception phases, evidenced phase kinds and systems, and a named system and flow for every evidenced system kind.
- Accept model-drawn SVG pages only when they are static (no scripts, foreign objects, external references, entities or event handlers), 1500 px wide and at most 1850 px high, use fonts of at least 26 px, and tag every bot, system and phase exactly once with text showing its name or title. Render them locally in a headless browser as isolated images.
- Validate AI narratives: non-empty, within length limits, no HTML, redaction placeholders or secret-like text, a purpose per bot and a narrative per phase, and valid bot/action evidence on every input, output, business rule, control and risk. Recommendations and AI opportunities are labelled as suggestions for review.
- Never commit design briefs, design JSON or SVG diagrams; they contain internal process content.
- Ensure at least one process-map image is embedded and no tables are present.
