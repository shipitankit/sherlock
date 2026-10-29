---
name: aa360-bot-documentation
description: 'Generate compact Word documentation and process maps from Automation Anywhere 360 (AA360) bot exports. Use when asked to document, convert, explain, map, or create a DOCX from an AA360 ZIP/BXR export, extracted export folder, task bot, master bot, subtasks, dependencies, or multi-bot process.'
argument-hint: 'AA360 export ZIP, extracted folder, or task-bot file'
user-invocable: true
disable-model-invocation: false
---

# AA360 Bot Documentation

Create one concise Word document from an Automation Anywhere 360 export. The document must resemble AA360's List view: numbered action rows, nested indentation, compact complete configuration, and process maps. Do not create PDF or Markdown output.

## Inputs

Accept any of these:

- Original AA360 export ZIP — preferred because it retains the manifest and bundled dependencies.
- Extracted AA360 export folder.
- Individual task-bot JSON file when no complete export is available.

If the user gives only a filename, locate it in Downloads. Prefer the ZIP over an extracted folder with the same export name.

Never ask the user to attach or upload a large AA360 ZIP. Process it locally by filesystem path. ZIP inputs must be streamed selectively; never extract the complete archive.

## Procedure

1. Identify the export input and a workspace output path ending in `.docx`.
2. Ensure Python dependencies are available:
   - `python-docx`
   - `pillow`
3. Run the installed Sherlock package with an explicit output path:

   `python -m sherlock_aa360 <export> --output <local-shared-output.docx>`

4. Read the command summary and confirm:
   - task-bot count
   - entry/master bot selection
   - task relationships
   - resource dependency count
   - total action count
   - input mode and archive entries indexed
   - selected bytes read and extraction avoided
   - normalized-cache hit/miss state
   - output path
5. If an unresolved task/subtask reference is reported in the generated component section, tell the user that the referenced bot was not bundled in the export. Recommend re-exporting the process with dependencies or adding that task bot to the same export.
6. Save generated Word documents outside this Git repository, in a process-specific folder beside the `Sherlock` project in the local shared workspace. Leave only the requested Word document in that output folder.
7. Link the generated Word document in the final response and summarize bot/action/dependency coverage.

## Large Export Processing

- Open ZIP and ZIP64 exports locally; do not upload them to chat or copy their content into the model context.
- Read the central directory, manifest and selected task-bot JSON entries only.
- Do not read or extract package JARs, screenshots, Recorder PNGs, workbooks, drivers or unrelated binary resources.
- Use normalized-model caching for repeated runs. Cache fingerprints must use archive/manifest/task metadata rather than hashing the complete archive.
- Enforce selected-entry size, encryption, entry-count, compression-ratio and bounded-read safeguards.
- Use `--no-cache` only for troubleshooting or parser validation.
- For remote-only analysis, generate a strict thin evidence bundle with `--evidence-bundle`, `--bundle-redaction strict` and `--bundle-only`.
- A strict bundle must redact emails, paths, server names, IP addresses, SQL text and literal secrets, and must not contain raw task JSON or binary data.

See [large-export processing](./references/large-export-processing.md) for architecture and safety details.

## Required Document Layout

1. **End-to-End Process Map**
   - Single bot: derive sequence-preserving, business-specific stages from process-stage assignments, Step titles, Recorder navigation, database operations, files, reports, emails, and subtask calls.
   - Multiple bots: show entry/master bots, subtask/dependent bots, call/dependency arrows, business purpose, applications, and action coverage.
   - Identify the overall business process, each bot's role and purpose, the responsible application/system for every stage, the concrete operation, and the expected output or hand-off.
   - Use polished cards, application color coding and badges, clear arrows, shadows, meaningful headings, and a separate business-continuity path. Do not generate a rudimentary generic flowchart.
2. **Process Components and Dependencies**
   - Identify entry bots, subtasks, task relationships, unresolved task references, and non-task resources.
   - Do not include AA360 package inventories.
3. **Action Steps**
   - Create a subsection for every task bot.
   - For multi-bot exports, include a process map for each bot.
   - Include every nested action, Catch/Else branch, disabled action, attribute, and return mapping.
   - Use compact AA360-style paragraphs rather than per-action tables.
   - Render Recorder actions as readable control interactions rather than serialized UI-object data.
4. **Documentation Notes**
   - Explain redaction, dependency resolution, coverage, and source hash.

## Multi-Bot and Dependency Rules

- Discover all manifest entries with content type `application/vnd.aa.taskbot`.
- Also scan the exported Bots tree for valid task-bot JSON definitions, so missing or incomplete manifests do not hide included subtasks.
- Resolve bot-to-bot relationships from both:
  - manifest `manualDependencies` and `scannedDependencies`
  - task/run/bot command attributes containing repository paths or bot names
- Prefer an explicit action call over a generic manifest dependency when both describe the same relationship.
- Determine entry bots as task bots with no incoming relationship, prioritizing names such as Master, Main, Parent, or Orchestrator.
- Keep non-task files such as templates, scripts, drivers, and configuration files as resource dependencies; do not expand them as bots.
- Group high-volume generated assets, such as GUID-named recorder PNG files, by folder and file type instead of listing every filename.
- If a referenced task bot is absent, label it as an unresolved task/subtask reference. Never invent its steps.
- Support shared subtasks, multiple entry bots, nested subtasks, and cyclic references. Document every discovered bot once.

See [multi-bot coverage](./references/multi-bot-coverage.md) for detection details and limitations.

## Process Map Quality

- Preserve actual execution order. Do not collect subtask calls first or globally deduplicate stages in a way that changes sequence.
- Use explicit business terms from bot names, stage variables, Step titles, Recorder menu paths and controls, SQL tables and operations, file names, email subjects, workbook names, and called task bots.
- Distinguish normal-path actions from Error Handler Catch branches. Show Catch processing in a separate, bot-specific exception/business-continuity lane.
- Identify applications such as ASIS, SQL Server and its server name, Microsoft Excel, Outlook/email, shared drives/file systems, browsers, and Automation Anywhere 360.
- Every stage card must include a specific title, concise operational detail, application/system badge, and action count.
- Overall multi-bot maps must show bot role, purpose, principal applications, action count, and labelled call/dependency arrows.
- Avoid generic labels such as “Execute business rules,” “Initialise runtime values,” “Read or update database,” or “Send notifications” when the source provides more specific evidence.
- Annotate repeated stages as conditional paths rather than presenting unexplained duplicates.

See [process-map design](./references/process-map-design.md) for derivation and graphics standards.

## Recorder and UI Automation Formatting

- Replace generic `Recorder: Capture` headings with the actual interaction, such as clicking a button, selecting a menu item, setting text, or reading a property.
- Show the control type and useful target name, application window variable, automation technology, enabled selector criteria, action value/input, wait/delay options, and screen region.
- Keep useful non-selector metadata such as class, parent, state, and index only when populated.
- Omit base64/binary UI-object blobs, raw serialized objects, thumbnail paths, screenshot paths, and other machine-only capture metadata.
- Convert HTML-formatted messages to readable plain text while preserving message content.
- Never omit a Recorder action merely because its internal capture metadata is suppressed.

See [Recorder formatting](./references/recorder-formatting.md) for the extraction rules.

## Security and Quality Rules

- Preserve Credential Vault names, locker names, and attribute names because they are configuration references.
- Redact literal password, token, secret, private-key, and API-key values.
- Do not omit disabled actions.
- Do not list variables or package versions separately; their usage appears in action rows.
- Do not use detailed action tables.
- Validate that the Word action-row count equals the combined source action count and that every compact configuration value is present.
- Validate that Recorder rows contain no encoded blob data, are reasonably compact, and still include their actionable control details.
- Validate that the finished document contains no raw HTML markup.
- Validate that process-map stages have specific titles, operational details and application context, and that normal maps contain no empty UI stages or prohibited generic labels.
- For ZIP inputs, validate that full extraction was avoided and report the selected-byte ratio.
- Validate strict evidence bundles for schema, size, required bot/action coverage and sensitive-value redaction.
- Ensure at least one process-map image is embedded and no tables are present.
