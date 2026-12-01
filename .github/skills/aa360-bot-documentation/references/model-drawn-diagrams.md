# Model-Drawn Diagrams and AI Narrative

Sherlock's AI is the chat model running the Sherlock agent. The model writes the report narrative and designs the process maps and solution architecture; Sherlock itself calls no AI service. Sherlock supplies a redacted brief, checks the model's design and prose against the source evidence, checks each SVG page for safety and legibility, then renders the pages locally and embeds everything in Word. Without a design file, Sherlock falls back to rule-based text and its own Pillow maps.

## Workflow

1. `python -m sherlock_aa360 "<export>" --design-brief --output-dir "<shared workspace>"` writes `<Process>_Map_Design_Brief.json` in `<Process>_Documentation` and prints the design target and fingerprint. The default `--brief-redaction secrets` removes literal passwords, tokens and keys but keeps file, sheet, table, server and email names so the narrative can be specific; `--brief-redaction strict` also removes emails, paths, servers and SQL.
2. Read the brief. It contains the process name, bot ids (`B01`...), roles, relationships, resources, per-bot action outlines (`sequence|depth|package.command|flags|title|configuration`, flag `C` = Catch, `D` = disabled), system evidence by kind, a deterministic `candidate_design` to improve and a `narrative_template`.
3. Write `<Process>_Map_Design.json` and the SVG pages it lists, in the same folder.
4. Run the report command. Fix any design or diagram `ERROR:` lines and rerun it.

A design whose fingerprint does not match the export is ignored (Sherlock falls back to its own maps and says so). A matching but invalid design stops the report with errors.

## Design JSON (`sherlock-map-design/v1`)

```json
{
 "schema": "sherlock-map-design/v1",
 "fingerprint": "<from the brief>",
 "bots": [{"bot": "B01", "purpose": "...",
   "phases": [{"title": "...", "kind": "process|decision|loop|subtask", "systems": ["S1"], "actions": [[1, 7]], "summary": "...", "narrative": "..."}],
   "exception": [{"title": "...", "kind": "process", "systems": [], "actions": [[8, 9]], "summary": "...", "narrative": "..."}]}],
 "architecture": {
  "systems": [{"id": "S1", "name": "...", "kind": "database", "detail": "..."}],
  "flows": [{"from": "B01", "to": "S1", "label": "..."}]},
 "narrative": {
  "executive_summary": "paragraph\nparagraph",
  "process_overview": "paragraph\nparagraph",
  "inputs": [{"title": "...", "detail": "...", "bot": "B01", "actions": [[23, 25]]}],
  "outputs": [], "business_rules": [], "controls": [], "risks": [],
  "improvements": [], "ai_opportunities": []},
 "diagrams": [
  {"scope": "architecture", "file": "<Process>_Architecture.svg"},
  {"scope": "process", "bot": "B01", "file": "<Process>_Process_1.svg"}]
}
```

- Phases are business steps in source order, typically 5-12 per bot. Normal phases own every non-Catch action exactly once; `exception` phases own every Catch action exactly once. Ranges are inclusive.
- `kind` must be evidenced: `decision` needs an If, `loop` a Loop, `subtask` a TaskBot run.
- A phase lists every system its enabled actions use (the Credential Vault is optional) and no system they do not use.
- Every evidenced system kind needs a named system and a flow from each bot that uses it. Names and details describe the real system (for example "SQL Server run log" or "Monthly report workbook (Excel)"), not the AA360 package.
- Titles are business verb phrases (at most 70 characters); summaries say what happens to which data (at most 160). No HTML, redaction placeholders, secrets or invented steps.

## AI narrative

The `narrative` section is optional for Sherlock but required of the agent. When present, Sherlock requires all of it:

- `purpose` for every bot (at most 600 characters) and `narrative` for every phase (at most 700): what happens to which data and why, including loops, decisions, disabled steps and anything that may not run.
- `executive_summary` (2-4 paragraphs, at most 1400 characters) for managers: what the process achieves, for whom, systems, outputs, failure handling and the main weaknesses.
- `process_overview` (3-6 paragraphs, at most 2400) walking through the flow in business order.
- `inputs`, `outputs`, `business_rules`, `controls`, `risks`: 1-12 items each, with `title` (at most 90), `detail` (at most 600), and evidence `bot` plus `actions` ranges. Sherlock prints the evidence beside each item.
- `improvements` and `ai_opportunities`: 1-12 recommendations each; cite evidence where it applies. AI opportunities cover where AI could improve this automation (anomaly detection, generated commentary, failure triage, fuzzy matching, document understanding, self-healing selectors, AI-assisted refactoring) and only where the process supports it.
- Paragraphs are separated by newlines. No HTML, redaction placeholders, passwords, tokens or keys. State facts only from the outline and say when something is an inference.

Word layout with a narrative: Executive Summary, Process Overview, Bots and Subtasks, Solution Architecture, End-to-End Process Map, Inputs/Outputs/Business Rules, Controls/Risks/Improvements, AI Opportunities, then (detailed only) Resource Dependencies, Action Steps with phase narratives, and Documentation Notes.

## SVG contract

Sherlock rejects any page that breaks these rules:

- Root `<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="H" viewBox="0 0 1500 H">`, with H between 200 and 1850.
- Static elements only: `g`, `defs`, `title`, `desc`, `rect`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, `path`, `text`, `tspan`, `marker`, gradients, `stop`, `clipPath`, `pattern`, `symbol`, `use`, and filter primitives such as `feDropShadow`. No `script`, `foreignObject`, `image`, `a`, `style` elements, event attributes, external `href`/`url()`, DOCTYPE or entities.
- Every text has a pixel `font-size` of at least **26** (set on the text or an ancestor). This is about 8.7 pt in a 7-inch-wide Word image.
- Coverage keys use `data-sherlock` on the group that contains the item's text:
  - Architecture page: each bot id (`B01`) once, with text that includes the bot name; each system id (`S1`) once, with text that includes the system name.
  - Process pages for a bot: every phase key once across that bot's pages, `B01:phase:1`... and `B01:catch:1`..., with text that includes the phase title (wrapping across `tspan` lines is fine).
  - No other `data-sherlock` keys.
- Text contains no HTML, redaction placeholders or secrets.

## Design guidance

- Design for the process in front of you; choose the layout that explains it best (grid of phase cards, swimlanes, a data lifecycle strip, a guarded-scope bracket). Do not reuse a previous report's layout by rote.
- Process map: start and end events, numbered phase cards in source order with directional connectors, action ranges, loop/decision markers, system chips with consistent colours, and a legend. Group phases into a few named stages when it helps.
- Put error handling on its own sheet: show which phases each Try/Catch guards, the Catch steps in order, disabled handlers as dashed or grey, and steps after a re-throw as "may not run". Never draw an unconditional edge from success into a Catch.
- Architecture: AA360 platform (Control Room, Credential Vault, Bot Runner and bots), each external system with its real name, kind, the data or objects involved (tables, worksheets, files, email subjects) and labelled interaction arrows; for multi-bot exports, show bot-to-bot calls with stable ids.
- Keep text short enough to fit its card at 26-28 px; allow roughly 15 px per character at 26 px. Keep 40 px page margins. Use a white background, restrained shadows and a clear hierarchy (title 40-44 px, card titles 27-30 px).
- Describe only evidenced behaviour. Source order is not runtime proof: say "may not run" or "source order" where control flow is uncertain.
