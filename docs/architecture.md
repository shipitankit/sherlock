# Sherlock Architecture

## Repository workflow

The [README workflow image](sherlock-workflow.svg) illustrates the same shared discovery and two-mode presentation contract. Its optional strict-bundle branch is separate from Word output; neither exports nor generated reports are source-publication artifacts.

```mermaid
flowchart TB
    A[Local AA360 ZIP or extracted export] --> B[ZIP64 index or folder scan]
    B --> C[Selective manifest and task discovery]
    C --> K[Fingerprint-keyed normalized-model cache]
    C --> D[Full bot, action and resource dependency model]
    K --> D
    D --> E[Evidence-based business and application overview]
    D --> X[Secrets-redacted design brief]
    X --> Y[Chat model writes narrative, phase/system design and SVG diagrams]
    Y --> Z[Evidence, SVG safety and legibility checks; headless-browser rendering]
    Z --> F
    E --> F[Solution architecture, phase process maps and caller atlas]
    F --> R{Explicit report level}
    R -->|high-level| Q[Overview, maps, subtasks and unresolved warnings only]
    R -->|detailed| G[Same overview plus resources, per-bot stage maps, all actions and notes]
    Q --> H[DOCX assembly]
    G --> H
    H --> I[Mode-aware coverage, map and security validation]
    I --> J[Local shared output folder]
    D -. explicit optional request .-> N[Strict thin evidence bundle]
    N -. only approved remote-analysis artifact .-> O[Remote analysis]
    R -->|pad| PB[Secrets-redacted PAD brief]
    PB --> PA{GITHUB_TOKEN set?}
    PA -->|yes| PM[GitHub Models: one call, then per-phase calls]
    PA -->|no or API failure, exit 3| PC[Chat model writes PAD design and SVG]
    PM --> PV[PAD coverage, action-name, variable, subflow and secret checks]
    PC --> PV
    PV --> PD[PAD migration guide DOCX]
    PD --> J

    S[Credential and secret policy] -.-> E
    S -.-> G
    S -.-> I
    L[Calendar version] -.-> H
    M[Sherlock agent and AA360 skill: chat choice if unspecified, design brief, model design, report command] -.-> R
    P[Large binaries remain unread] -.-> B
```

## Components

- **Sherlock custom agent** — user-facing investigation, report-level chat choice (its only question), one auto-approvable generator command with explicit `--report-level` and `--output-dir`, and documentation workflow. It relies on the generator's built-in validation instead of extra checks, scripts or clean-up commands.
- **AA360 documentation skill** — mode-specific content boundaries, operational rules, and quality gates.
- **Generator package** — export parsing, dependency analysis, process inference, graphics, Word assembly, and validation. `--output-dir` names a dated, versioned, mode-specific file in a process-specific folder, and a successful run prints `Validation: passed`.
- **Map renderer (`sherlock_aa360.maps`)** — caller-scoped architecture atlas and the deterministic fallback process and solution-architecture sheets. The personal generator script imports this installed package module; installation still copies the generator entry script, not a second map implementation.
- **Design layer (`generator.py`)** — builds the design brief (secrets-only or strict redaction), validates model-authored phase/system designs against the source (action ownership, Catch separation, evidenced kinds and systems) and the AI narrative (completeness, length, HTML, secret-like text and evidence ranges), and falls back to a deterministic design when no matching design file exists. The report narrative and map design come from the agent's chat model; only the PAD layer calls an AI service.
- **PAD layer (`sherlock_aa360.pad`)** — `--report-level pad`. Writes a secrets-redacted PAD brief, obtains an AI translation from GitHub Models (`GITHUB_TOKEN`) or, with exit code 3, from the chat model, validates it (each enabled action translated once, disabled actions skipped once, known PAD action names, declared variables, existing subflows, placeholder-only sensitive variables, no HTML or secrets, safe SVG) and renders the migration guide. Saved designs are reused, so reruns make no API calls.
- **Diagram validator (`sherlock_aa360.diagrams`)** — accepts only static SVG with page bounds, a 26 px minimum font and complete `data-sherlock` coverage keys, then renders each page in headless Edge or Chrome as an isolated `<img>`.
- **Selective archive reader** — indexes ZIP64 archives and streams only manifest/task JSON without extraction.
- **Normalized cache** — reuses parsed bot models based on manifest/task CRC fingerprints.
- **Evidence-bundle writer** — produces small normalized JSON bundles; remote analysis requires strict redaction, while secret-only bundles remain for authorized local review.
- **Local output wrapper** — forwards `--report-level` explicitly and saves dated, versioned Word documents beside the repository, with `High_Level`/`Detailed` suffixes on DOCX and evidence JSON filenames.
- **Personal installer** — replaces the exact repository skill-loading instruction for the personal agent, writes the shared workspace path (the repository's parent folder) into the personal agent and skill command, fails if that command placeholder is missing, and copies only files enumerated from the bounded references directory; it does not rely on wildcard expansion with `-LiteralPath`.
- **Tests and CI template** — protect report boundaries, dependency semantics, Recorder/HTML cleanup, maps, security, and mode-aware completeness.

## Report-mode contract

The agent asks **"Which report would you like: High-level or Detailed?"** for every request whose mode is unspecified. Explicit `high-level`, `overview`, or `summary only` selects `high-level`; `detailed` or `full` selects `detailed`, without asking again. This is a chat interaction, not a native arbitrary VS Code agent toggle. The agent always passes the chosen `--report-level {high-level,detailed}`. Direct CLI/API calls and the PowerShell wrapper retain the `detailed` default.

After the mode is known, the agent asks nothing else. It runs `python -m sherlock_aa360 "<export>" --design-brief --output-dir "<shared workspace>"`, reads the brief, writes the design JSON and SVG pages with file tools, then runs `python -m sherlock_aa360 "<export>" --report-level <level> --output-dir "<shared workspace>"`. Their fixed shape lets a narrow VS Code `chat.tools.terminal.autoApprove` rule (see the README) approve them without matching chained or unusual commands. A zero exit code with `Validation: passed` is the completion signal; design or diagram `ERROR:` lines are fixed in the design files and the report rerun, while other failures are reported instead of running diagnostics.

Report level affects presentation only: discovery, the normalized model/cache, dependency resolution, source action counts, security policy, and bounded archive IO remain complete in both modes.

- **Shared overview:** brief evidence-based process/bot descriptions, process/architecture maps, and subtasks with labelled call/dependency semantics and unresolved-reference warnings.
- **High-level:** only that overview. No action rows/configuration dumps, resource inventories, or technical Documentation Notes section.
- **Detailed:** the same overview plus resource dependencies, detailed per-bot workflow/stage maps, complete action/configuration rows including disabled actions and Catch/Else branches, and technical Documentation Notes.

## Map architecture and evidence

Every report opens its maps with a model-drawn **solution architecture** (AA360 platform, Credential Vault, bots and the named systems they use) and a model-drawn **business-phase process map** per entry bot (every bot in detailed reports), with error handling on its own sheet. Sherlock never trusts the drawings: it checks the design against source evidence and each SVG against the safety, bounds, legibility and coverage contract in the [model-drawn diagrams reference](../.github/skills/aa360-bot-documentation/references/model-drawn-diagrams.md). Without a design, Sherlock draws deterministic fallback maps from the same phase model.

Multi-bot overviews also use a **page-bounded architecture atlas per caller**. Each sheet identifies the caller and labelled source-to-target links. High fan-out is continued on additional sheets; stable bot IDs repeat for shared/cyclic references, while inventory sheets retain isolated bots. No discovered bot or relationship is removed to simplify a graph, and unresolved targets remain explicit warnings in either mode.

An action call and a manifest dependency have different meanings. A dependency does not establish runtime execution or sequencing. Detailed reports add source-derived, business/application-aware stage maps for each bot; actual Catch descendants appear on separate Catch evidence pages rather than an unconditional normal-flow path.

Action calls require explicit task references or task/bot command context; generic application/script launch paths do not become task relationships or missing-subtask warnings. Dependency classification is recomputed from cached bot definitions, so a cache hit preserves the same relationship semantics.

Sheets flow **top-to-bottom**, with card sizes based on measured text and wrapping. The maximum image size is **1500 x 1850 pixels**, with approximately **8.7 pt minimum text at 7-inch Word width** after scaling. Continuation headers identify the bot/caller, sheet scope and hand-off. More sheets replace giant canvases or illegibly shrinking global graphs.

Stage grouping preserves application/business boundaries; it never merges across them merely to force 16 stages. Serialized source order and nesting are explicitly distinguished from runtime branch/loop behavior. Both Else alternatives must not be portrayed as always executing, and repeated names are not evidence of a condition. No unsupported actions, decisions, or conditional labels may be fabricated.

The notation is **C4/flowchart-inspired, not BPMN compliance**. The [process-map design reference](../.github/skills/aa360-bot-documentation/references/process-map-design.md) records public design sources and local rendering conventions.

## Mode-aware validation

- Both modes validate full source bot/action/dependency discovery, unresolved references, source-to-target semantics, complete map/atlas coverage, image bounds, effective text size, wrapping, continuation context, redaction and raw HTML/encoded-blob removal.
- Detailed Word action-row count must equal source action count, with complete readable configuration and disabled/Catch/Else coverage.
- High-level Word action-row count must be **zero**; configuration dumps, resource inventories and technical Documentation Notes are forbidden. This does not reduce discovery or suppress unresolved-reference warnings.
- ZIP extraction avoidance, selected-byte ratio, bounded reads, cache state, and strict bundle schema/size/coverage/redaction checks remain enforced independently of report level.

## Data boundary

AA360 exports, caches and generated Word files remain local. Public design research sends no source/business data to external sites, and maps render locally. Preserve Credential Vault references while redacting literal secrets; suppress encoded Recorder blobs and raw HTML without losing detailed actionable configuration.

Strict evidence bundles are optional, generated only for an explicitly needed remote-analysis workflow, and are the only supported remote-analysis artifact for large exports. They contain no binary resources or raw task files and retain strict schema, size, coverage and sensitive-value redaction invariants. A secret-only bundle is not a substitute for the strict remote boundary.

Git tracks only source, tests, instructions, diagrams, and release metadata. Operational documents remain in process-specific sibling folders; report-level suffixes avoid overwriting the other mode while preserving dated version naming and the existing output location.

Maintenance keeps both architecture diagrams, README, skill references and calendar metadata synchronized, refreshes personal customizations, and publishes reviewed source-only commits to the configured GitHub remote. Confirm the remote commit before reporting publication; authentication or conflicts are explicit blockers. Do not force-push or create release tags without an explicit request.
