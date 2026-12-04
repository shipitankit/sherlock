# Changelog

All notable changes use calendar versions in `YYYY.MM.DD` format.

## [2026.12.03] - 2026-12-03

### Added

- `--report-level pad`: an AI-translated Power Automate Desktop migration guide (`<Process>_PAD_Migration_<date>_v<version>.docx`) with flows, subflows, every action with exact PAD parameters, variables, a UI element repository, error handling, an AA360-to-PAD mapping summary, complexity ratings, cloud trigger suggestions and appendices for skipped disabled actions, test-only steps and gaps.
- `pad.py`. The translation is AI-authored only: Sherlock calls GitHub Models (`GITHUB_TOKEN`, `SHERLOCK_PAD_MODEL`, default `anthropic/claude-opus-5.5`) in one call with one correction round, falls back to per-phase calls, and otherwise exits with code 3 so the chat model writes `<Process>_PAD_Design.json` (part files allowed). Saved designs are reused on reruns.
- PAD validation: every enabled action translated exactly once, disabled actions listed once as skipped, PAD action names from a known-action list, declared variables, existing subflows, placeholder-only sensitive variables, no HTML or secrets, and safe SVG subflow diagrams.
- `pad-migration.md` skill reference and `tests/test_pad.py`.
- Colour-coded PAD step tables: disabled AA360 actions appear as grey "Skipped – disabled in AA360" rows where they sat in the source flow, beside yellow test-only and red gap rows, with a legend; the Skipped appendix is grey too.

### Changed

- PAD uses the existing report command form, so the extended auto-approval rule adds no approval prompt, and PAD requests (PAD, Power Automate, migration) need no question.
- Synchronized package, parser, README and release metadata to `2026.12.03`.

### Security

- With `GITHUB_TOKEN` set, the secrets-redacted PAD brief is sent to GitHub Models over HTTPS. The token is read from the environment only and never printed or saved; model output is validated before use.

## [2026.12.02] - 2026-12-02

### Added

- Model-designed diagrams. `--design-brief` writes a strictly redacted brief (action outlines, system evidence and a candidate design). The chat model writes `<Process>_Map_Design.json` with business phases, named systems and flows, and hand-draws the solution architecture and process maps as SVG pages.
- `diagrams.py`, which accepts only static SVG (no scripts, foreign objects, images, external references, entities or event handlers), enforces 1500 px width, at most 1850 px height and fonts of at least 26 px, reads `data-sherlock` coverage keys and renders each page in headless Edge or Chrome as an isolated image.
- Design validation against the source: every action owned by exactly one phase, Catch actions only in exception phases, evidenced phase kinds and systems, and a named system and flow for every evidenced system kind. Every bot, system and phase must appear exactly once in the drawings with its name or title.
- A Solution Architecture section, phase-grouped action rows, and `Map design:`, `Process phases:`, `Systems:` and `Map pages:` summary lines.
- The `model-drawn-diagrams.md` skill reference and tests for the SVG contract, design validation, fallback and the brief.
- AI-written report narrative in the design file: bot purposes, phase narratives, an executive summary, a process overview, and evidence-cited inputs, outputs, business rules, controls and risks, plus improvement suggestions and an AI Opportunities section. Sherlock validates length, HTML, secret-like text, completeness and action-evidence ranges, renders them as new sections and phase introductions, and prints a `Narrative:` summary line.
- `--brief-redaction {secrets,strict}`. The default `secrets` keeps business names so the narrative can be specific; `strict` also removes emails, paths, servers and SQL (and now also server names inside candidate system names).

### Changed

- Process maps show business phases instead of fine-grained stages (the 304-action reference export dropped from 12 map pages to 3 diagram pages).
- The agent and skill run two commands, the brief and the report, with the model designing the diagrams in between. The auto-approval rule also matches the brief command.
- Without a design file, or with one written for a different export, Sherlock falls back to its own deterministic phase and architecture maps.
- Word section numbers are assigned in order, so reports with and without an AI narrative are both numbered consecutively.
- Synchronized package, parser, README and release metadata to `2026.12.02`.

## [2026.11.25] - 2026-11-25

### Changed

- The Sherlock agent and skill now ask only for the report level (when the request does not state it), then run one generator command and rely on its built-in validation. They no longer run dependency checks, `--help`, ZIP inspection, custom validation scripts or clean-up commands, which previously caused about ten terminal approval prompts per report.
- The personal installer writes the shared workspace path into the personal agent and skill command, writes the personal `SKILL.md` as UTF-8 without a BOM, and fails if the command placeholder is missing.
- Synchronized package, parser, README and release metadata to `2026.11.25`.

### Added

- `--output-dir`, which creates `<Process>_Documentation\<Process>_AA360_Documentation_<yyyyMMdd>_v<version>_<High_Level|Detailed>.docx` (the wrapper's naming), and a `Validation: passed` summary line. `--output` and `--output-dir` are mutually exclusive.
- A README `chat.tools.terminal.autoApprove` rule that matches only the agent's exact command shape, with tests that keep it in sync with the agent and skill and reject chained commands, subexpressions, escapes and smart quotes.

## [2026.11.24] - 2026-11-24

### Changed

- Replaced the outdated README workflow image with a top-to-bottom diagram showing shared discovery/cache handling, explicit High-level and Detailed paths, validation and local-only output.
- Separated explicitly requested strict evidence bundles from Word report generation in the visual architecture.
- Saved the source-only maintenance/publishing workflow in repository and personal-agent instructions, including synchronized documentation, remote-commit confirmation and 30-60 second progress updates.
- Synchronized package, parser, README and release metadata to `2026.11.24`.

### Added

- Regression coverage for release metadata consistency and workflow-diagram structure, report boundaries and local data handling.

## [2026.11.23] - 2026-11-23

### Added

- `--report-level {high-level,detailed}` for two report scopes, with the direct CLI/API default remaining detailed.
- A chat choice whenever report level is unspecified; explicit high-level/overview/summary-only and detailed/full requests are honored without another question, and the agent always forwards the selected mode.
- High-level reports limited to brief evidence-based process/bot descriptions, process/architecture maps, and subtasks with call/dependency semantics and unresolved-reference warnings.
- Caller-scoped multi-bot architecture atlases with labelled source-to-target links, stable shared/cyclic bot IDs, continuation sheets, and inventory sheets for isolates; single-bot overviews retain a workflow map.
- Public C4, OMG BPMN and flowchart design references with original summaries and an explicit C4/flowchart-inspired, non-BPMN-compliance convention.

### Changed

- Detailed reports include the same high-level overview plus resource dependencies, per-bot workflow/stage maps, every action/configuration including disabled/Catch/Else evidence, and technical notes.
- Map sheets flow top-to-bottom, use measured card sizes/wrapping, target approximately 8.7 pt minimum text at 7-inch Word width, and remain within 1500 x 1850 pixels. Additional sheets and separate Catch evidence pages replace giant shrinking diagrams.
- Stage grouping preserves application/business boundaries rather than forcing 16 stages. Source order is distinguished from runtime branches/loops without fabricated actions, decisions, or conditional labels.
- Completeness is mode-aware: detailed action-row count equals source count; high-level count is zero, with no configuration dumps, resource inventories, or technical Documentation Notes. Both modes retain full source discovery, unresolved warnings, map coverage and security checks.
- PowerShell wrapper forwards a validated report level, defaults to detailed, and adds `High_Level`/`Detailed` suffixes to dated, versioned DOCX and evidence JSON filenames in the original sibling output folder.
- README documents report choices and regression cases rather than a hardcoded test count. Calendar metadata is synchronized to `2026.11.23` / `2026-11-23`.

### Fixed

- Personal installer reference copying now enumerates files from the bounded references directory instead of using a non-expanding wildcard with `Copy-Item -LiteralPath`; exact personal-agent skill-instruction replacement is preserved.
- Task resolution prioritizes canonical paths and manifest rename aliases, excludes ordinary input bindings, and reports missing targets in both modes.
- Generic application/script launches and file paths no longer create false task calls or missing-subtask warnings. Explicit task references, real unresolved targets, and cached-source dependency resolution remain covered in both report modes.
- Recorder selectors, window values and typed literal secrets are sanitized while Credential Vault references remain readable.
- Opposing menu branches remain distinct, application hand-offs retain their own systems, and ordinary address controls no longer imply deposit processing.

### Preserved

- Local ZIP64 streaming, selective/bounded IO, normalized caching, literal-secret redaction, Credential Vault references, and strict evidence-bundle schema/size/coverage/redaction invariants.

## [2026.10.29] - 2026-10-29

### Added

- Direct ZIP64 streaming that reads only the manifest and selected task-bot JSON entries.
- Normalized-model caching based on archive metadata, manifest CRC and task-entry CRC values.
- Strict or secret-only thin evidence bundles for remote-agent analysis without uploading the source ZIP.
- CLI controls for cache directory, cache bypass, JSON size limits, evidence bundles and bundle-only runs.
- Large-archive safeguards for entry count, encryption, selected-entry size, compression ratio and bounded reads.
- Regression tests proving multi-megabyte binary payloads and path-traversal entries are never extracted or read.

### Changed

- Original AA360 ZIPs are no longer fully extracted to temporary storage.
- Generated documentation records streaming, selected-byte, cache and archive-fingerprint evidence.
- Test suite expanded from 3 to 6 tests.

### Validation

- Real 1.117 GB export: 142 entries indexed, 44,287 selected bytes read on cache hit (0.0040%), full extraction avoided.
- Strict evidence bundle size: approximately 343 KB for 5 bots and 494 actions.

## [2026.10.28] - 2026-10-28

### Added

- Initial Sherlock custom agent and AA360 documentation skill.
- Single- and multi-bot discovery from ZIP files, extracted exports, and task definitions.
- Dependency graphs, entry-bot detection, shared subtasks, cyclic-reference protection, and unresolved-reference reporting.
- Detailed application-aware business process maps and bot orchestration graphics.
- Compact AA360 List-style action documentation with complete configuration coverage.
- Recorder action streamlining without encoded UI-object blobs or raw HTML.
- Credential-reference preservation and literal-secret redaction.
- Local-only output policy for generated business documents.
- Automated tests and a reusable GitHub Actions CI template.
