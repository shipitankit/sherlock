# Process and Architecture Map Design

## Objective

Maps must explain the business workflow and bot architecture rather than merely group AA360 command packages. A reader should understand each bot's evidence-based responsibility, its applications, supported hand-offs, and the meaning of every relationship. Prefer an honest statement of limited evidence to invented business intent.

Sherlock uses **C4/flowchart-inspired conventions**, not BPMN compliance. Bot cards are not assertions that bots map to C4 containers/components, and a diagram arrow is not automatically a BPMN sequence flow.

The repository's README workflow image and Mermaid architecture must stay synchronized with this report-mode contract during maintenance. Show shared local discovery/cache handling before presentation branches, and keep explicitly requested strict evidence bundles separate from the Word-report path. Publish only reviewed source/diagram changes, never generated operational maps or reports.

## Report modes and scope

- **High-level:** only brief process/bot descriptions, process/architecture maps, and subtasks with call/dependency semantics and unresolved-reference warnings. No action rows, configuration dumps, resource inventories, or technical Documentation Notes.
- **Single-bot high-level:** use a business-specific workflow map, with source/runtime caveats where necessary.
- **Multi-bot high-level:** use the caller-scoped architecture atlas below, not one globally shrinking graph.
- **Detailed:** include the same high-level overview, then resource dependencies, detailed per-bot stage/workflow maps, all action/configuration evidence including disabled/Catch/Else actions, and technical notes.
- Both modes discover the full source model and enforce security/map checks. High-level omits action rows, not bots, relationships, unresolved targets, or discovery.

## Architecture atlas for multi-bot exports

1. Assign stable bot IDs once per discovered bot. Reuse the same IDs on every sheet and in relationship descriptions.
2. Render page-bounded sheets per caller, identifying the caller and every supported target. Label each directional source-to-target link with its evidence-based meaning, such as an action call or manifest dependency.
3. Split high fan-out callers across continuation sheets. Repeat the caller card/ID and show the sheet scope and continuation header; do not drop links.
4. Repeat shared-subtask cards with the same stable IDs across callers. Represent cyclic/self references with those IDs rather than recursively expanding the graph.
5. Include inventory sheets for isolated bots so every bot is visible even without a relationship. These are bot descriptions, not resource inventories.
6. Retain every discovered relationship across the atlas. Where an explicit action call supersedes a matching generic dependency, preserve that provenance without inventing a second execution.
7. Show unresolved targets as warnings with the source caller and available reference. Never invent missing bot actions or hide unresolved references in high-level output.

Each atlas card includes the stable ID, bot name, entry/subtask/shared/isolated role as supported, concise purpose, principal applications, and source-action count. Relationship labels and the legend must distinguish **calls** from **depends on**; a manifest dependency alone proves neither execution order nor runtime invocation.

## Stage derivation

Preserve serialized source order and nesting; do not describe source order as an unconditional runtime trace. Derive stage boundaries from:

1. Process-stage variable assignments and AA360 Step titles.
2. Task-bot calls and dependency hand-offs.
3. Recorder menu paths and interaction intent:
   - deposit or transaction navigation
   - creation and modification
   - member allocation
   - report generation and save dialogs
4. SQL operation and table combinations, including server names.
5. File type, path and operation, including input CSVs, PDFs and logs.
6. Email subject, recipients and attachment purpose.
7. Workbook and worksheet operations.
8. Remaining date, variable and decision logic.

Do not pre-collect subtasks or globally deduplicate phases because either can change order. Never merge across application or business boundaries merely to force a 16-stage limit. Split into additional sheets instead.

## Branch handling

- Exclude Error Handler Catch descendants from the normal-path stage sequence. Detailed reports show these on separate, bot-specific Catch evidence pages with continuation headers as needed.
- Include actual failure activities only when present: context capture, error logging, failure email, database status update, stop or rethrow.
- Preserve source-backed If/Else alternatives, loops and nesting. Explicitly state that serialized source order is not proof that every branch executes, or that a loop runs exactly once.
- Never imply both Else alternatives always execute sequentially. Where runtime control flow cannot be resolved, label the sequence as source order rather than inventing a runtime edge.
- Add conditional labels/decision symbols only when an actual condition/decision is evidenced. Repeated stage names alone do not prove a conditional path.
- Retain disabled actions in source coverage and detailed rows, but do not portray them as executed work. Source-action counts describe coverage, not observed runtime activity.

## Application discovery

Infer the responsible system from action evidence:

- Recorder, Application, Window and keystroke actions: use object/window text and known application names such as ASIS, SAP, Salesforce, ServiceNow, Oracle, Chrome or Edge.
- Database actions: show SQL Server and configured server name.
- Excel actions: Microsoft Excel.
- Email actions: Outlook/email.
- File, folder, CSV and logging actions: shared drive/file system.
- Task-bot calls and internal orchestration: Automation Anywhere 360.

## Per-bot map content

The map header must contain:

- business process name
- bot name
- bot role
- bot purpose
- sheet scope, source-order/runtime caveat, and continuation indicator where applicable

Every stage card must contain:

- source-stage number or range (not a claim of observed runtime execution)
- business-specific operation title
- concise evidence-based detail
- application/system badge and color
- source action count

## Visual standards

- Flow top-to-bottom. Do not use a two-column serpentine path that obscures ordering.
- Every image is bounded to **1500 x 1850 pixels maximum**, including headers, legends, cards, links and footers. Add sheets rather than increasing the canvas indefinitely.
- Measure text using the actual rendering font before laying out cards; wrap titles, details and relationship labels, then size cards for their measured content and padding. No overflow or silent loss of relationship evidence.
- Maintain approximately **8.7 pt minimum text at 7-inch Word width**, assessed after image scaling. Pixel font size alone is not a legibility check. Do not shrink a giant graph to meet page bounds.
- Use explicit continuation headers with bot/caller ID and sheet number/scope. Repeat relevant IDs at cross-sheet hand-offs so readers can follow the atlas without guessing.
- Use a clean light background, consistent alignment/spacing, rounded cards, restrained shadows, clear directional arrows and strong visual hierarchy.
- Color-code applications consistently with short application badges. Explain shapes, line styles, colors and abbreviations in a legend; do not rely on color alone.
- Give each sheet a meaningful title and scope. Labels must identify the direction and intent of source-to-target relationships.
- Keep detailed Catch evidence on separate pages, visually distinct from normal/source-order workflow. Do not fabricate an unconditional edge from successful processing into Catch.
- Keep descriptions concise and source-backed. Do not replace useful operations with generic filler merely to fit a card.

## Validation

Reject generated documentation when:

- any bot, relationship, isolate or unresolved-reference warning is missing from the overview/atlas
- IDs change across sheets, shared/cyclic bots are expanded as invented duplicates, or call/dependency semantics are conflated
- a sheet exceeds pixel bounds, wraps incorrectly, loses evidence, lacks continuation context, or falls below the effective text-size target
- an unsupported conditional label, fabricated action/decision, or unconditional depiction of both Else alternatives appears
- stages cross application/business boundaries merely to hit a fixed stage count
- a stage uses a prohibited generic title despite available specific evidence, lacks application/operation context, or a detailed UI stage contains zero Recorder interactions
- detailed normal-path maps contain Catch descendants instead of separate Catch evidence pages
- encoded Recorder blobs, raw HTML or literal secrets remain; preserve Credential Vault references
- detailed action-row count differs from source count or configuration evidence is incomplete
- high-level output contains action rows (required count: **0**), configuration dumps, resource inventories or technical Documentation Notes
- mode-appropriate embedded map coverage is incomplete, even if source discovery succeeded

## Public design references

Reviewed for design guidance on 2026-11-20; summaries below are original, not copied notation specifications. Fetch only public guidance: never send exports, source/business data, credentials, or map content to external diagram services.

- [C4 diagrams](https://c4model.com/diagrams) — separates structural views by audience and level of zoom, with supporting views for other questions. Sherlock borrows the idea of a scoped architecture overview separate from detailed workflows, not a requirement to use all C4 levels.
- [C4 notation](https://c4model.com/diagrams/notation) — favors self-explanatory titles, responsibilities, legends and directional, meaningful relationship labels without prescribing one notation. This informs stable bot cards and explicit call/dependency arrows.
- [OMG BPMN 2.0.2](https://www.omg.org/spec/BPMN/2.0.2/About-BPMN) — identifies the formal specification and its normative documents/schemas. Sherlock's source-derived illustrations are not BPMN models and must not claim BPMN compliance.
- [Lucidchart flowcharts](https://www.lucidchart.com/pages/flowcharts) — describes conventional symbols and connecting lines as a way to make process sequences understandable. Sherlock borrows that communication goal, renders locally, and does not upload business data to Lucidchart.
