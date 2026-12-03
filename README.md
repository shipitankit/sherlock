# Sherlock

![Version](https://img.shields.io/badge/version-2026.12.03-17365D)
![Python](https://img.shields.io/badge/python-3.11%2B-2F75B5)

**Sherlock** is a custom GitHub Copilot agent and Python package that investigates Automation Anywhere 360 exports and produces validated **High-level** or **Detailed** Word reports with evidence-based business and architecture maps.

![Sherlock workflow](docs/sherlock-workflow.svg)

The diagram shows complete local discovery shared by both report levels, followed by separate High-level and Detailed presentation paths. Strict evidence bundles are a separate, explicitly requested output, not a required publishing step.

## Capabilities

- Reads original AA360 ZIPs, extracted exports, or individual task-bot definitions.
- Streams ZIP64 exports in place; it does not extract multi-gigabyte archives.
- Reads only the manifest and selected task-bot JSON while indexing other resources by metadata.
- Caches normalized bot models using archive/task fingerprints for repeated runs.
- Produces a small strictly redacted evidence bundle when remote-only analysis is necessary.
- Discovers master bots, subtasks, shared components, resources, and unresolved references.
- Reconstructs bot calls from manifests and action configurations.
- Requires task-specific evidence for action calls; ordinary application/script launches are not missing subtasks, while genuine unresolved targets remain visible in both report modes.
- Builds readable caller-scoped architecture atlases for multi-bot exports and a workflow map for single bots; detailed reports add per-bot stage maps.
- Is AI-powered through the Sherlock agent: the chat model writes the executive summary, process overview, bot purposes, phase narratives, inputs, outputs, business rules, controls, risks, improvements and an AI-opportunities section, and designs the solution architecture and business-phase process maps. Sherlock writes a secrets-redacted design brief, checks the model's prose against the source (evidence action ranges, length, HTML and secret-like text) and its phases and systems against the actions, enforces a static-SVG safety and legibility contract, and renders the diagrams locally with a headless browser. Sherlock itself calls no AI service; without a design file it falls back to rule-based text and maps.
- Identifies business purpose, bot role, applications, SQL operations, files, email subjects, Recorder interactions, outputs, and exception paths.
- Offers a brief process/bot overview or the same overview plus resources, compact AA360 List-style action rows, complete readable configuration, and technical notes.
- Removes encoded Recorder blobs and raw HTML while retaining actionable details.
- Preserves Credential Vault references and redacts literal secrets.
- Discovers the full source model in both modes and validates mode-specific content, map coverage, unresolved references, and security constraints.

## Output policy

Operational Word documents and AA360 exports are **local only**. They are saved in process-specific documentation folders beside this repository in the shared workspace and are excluded from Git.

Example layout:

```text
Projects\
├── Sherlock\                         # version-controlled source
└── My_Process_Documentation\         # local generated output
    └── My_Process_AA360_Documentation_20261202_v2026.12.02_High_Level.docx
```

## Getting started (new team member)

### 1. Prerequisites

- Windows with **VS Code** and **GitHub Copilot Chat** signed in (agent mode available).
- **Python 3.11+** on `PATH` (check with `python --version`).
- **Microsoft Edge** (installed by default on Windows) or Chrome. Sherlock uses it headlessly to render the AI-drawn diagrams. If it is not in the standard install folder, set `SHERLOCK_BROWSER` to the `msedge.exe` or `chrome.exe` path.
- Read access to the private `shipitankit/sherlock` GitHub repository, or a copy of this folder.

### 2. Put Sherlock where your reports should go

Reports are written **beside** the Sherlock folder, so clone or copy it into the folder that should hold the documentation:

```powershell
cd C:\Work\AA360                     # any folder you choose
git clone https://github.com/shipitankit/sherlock.git Sherlock
```

```text
C:\Work\AA360\
├── Sherlock\                         # this repository
└── <Process>_Documentation\          # created by Sherlock for each process
```

### 3. Install the Python package

Install into the same `python` that the VS Code terminal uses, because the agent runs `python -m sherlock_aa360` there. An editable install picks up later `git pull` updates automatically:

```powershell
cd C:\Work\AA360\Sherlock
python -m pip install -e ".[dev]"
python -m sherlock_aa360 --help      # confirms the install
```

If you prefer a virtual environment, activate it in the terminal VS Code uses for chat (or select it with **Python: Select Interpreter**), otherwise the agent cannot find the package.

### 4. Install the Sherlock agent and skill

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-personal-agent.ps1
```

This copies the agent to `%APPDATA%\Code\User\prompts\sherlock.agent.md` and the skill to `%USERPROFILE%\.copilot\skills\aa360-bot-documentation`, with your report folder (the folder that contains `Sherlock`) written into the agent's commands. Rerun it after every `git pull` or if you move the folder. Then reload VS Code (**Developer: Reload Window**).

### 5. Optional: allow Sherlock's two commands without approval prompts

Add the `chat.tools.terminal.autoApprove` rule from [Quick start](#quick-start) to your VS Code user settings. Without it, VS Code asks you to approve each of the two commands.

### 6. Generate a report

1. Export the bot from the AA360 Control Room **with dependencies** and leave the ZIP in `Downloads` (no need to unzip it or attach it to chat).
2. In Copilot Chat, open the agent picker and choose **Sherlock**. Choose a strong model (for example Claude Opus) in the model picker: the model writes the analysis and draws the diagrams.
3. Ask, for example:

   > Document Export.20261126_125827.jdoe.zip from Downloads. Detailed report.

   If you do not say **high-level** or **detailed**, Sherlock asks which one you want.
4. Sherlock then, without further questions:
   - writes a design brief with literal secrets removed;
   - writes the report narrative (executive summary, overview, inputs/outputs, business rules, controls, risks, improvements, AI opportunities) and draws the solution architecture and process maps;
   - generates the Word report and validates it.
5. It replies with a link to `<Process>_Documentation\<Process>_AA360_Documentation_<date>_v<version>_<High_Level|Detailed>.docx` and a coverage summary.

### Troubleshooting

| Symptom | Fix |
|---|---|
| **Sherlock** is not in the agent picker | Rerun step 4 and reload VS Code. |
| `No module named sherlock_aa360` | Install with the same `python` the terminal uses (step 3), or activate your virtual environment. |
| `Permission denied` on the `.docx` | Close the report in Word and ask Sherlock to run again. |
| `No Microsoft Edge or Chrome executable was found` | Install Edge or Chrome, or set `SHERLOCK_BROWSER`. |
| `Unresolved task references` in the summary | Re-export the bot with its dependencies; Sherlock never invents missing subtasks. |
| Design or diagram `ERROR:` lines | Ask Sherlock to fix the design and rerun; it corrects its own JSON/SVG. |

Never commit AA360 exports, generated reports, design briefs, design JSON or SVG files: they contain internal process details.

## Quick start

```powershell
python -m pip install -e ".[dev]"
```

Select the **Sherlock** agent in Copilot Chat and ask:

> Export.20261028_131926.axs219.zip is in Downloads. Create the AA360 Word documentation in the local shared workspace.

Sherlock asks **"Which report would you like: High-level or Detailed?"** whenever the request leaves the mode unspecified. Requests that already say **high-level**, **overview**, or **summary only** select High-level; **detailed** or **full** selects Detailed without another question. The choice is made in chat, not through a native arbitrary VS Code agent toggle.

That is the only question. Sherlock then finds the export with file search and runs two commands. The first writes a design brief with literal secrets removed (add `--brief-redaction strict` to also remove emails, paths, servers and SQL):

```powershell
python -m sherlock_aa360 "<export>" --design-brief --output-dir "<shared workspace>"
```

The chat model reads the brief, writes `<Process>_Map_Design.json` (business phases, systems, flows and the report narrative) and hand-draws the SVG pages for the solution architecture and process maps, following [model-drawn diagrams](.github/skills/aa360-bot-documentation/references/model-drawn-diagrams.md). The second command validates that design and the SVG pages, renders them, and writes and validates the report before printing the summary:

```powershell
python -m sherlock_aa360 "<export>" --report-level <high-level|detailed> --output-dir "<shared workspace>"
```

Without a design file, the report command falls back to Sherlock's own deterministic maps. Design briefs, design JSON and SVG files stay in the local process folder and are never committed.

Sherlock runs no dependency checks, ZIP inspection, review scripts or clean-up commands, and replies with the Word link plus a coverage summary. To run these two commands without an approval prompt, add this rule to your VS Code user settings (**Preferences: Open User Settings (JSON)**):

```json
{
  "chat.tools.terminal.autoApprove": {
    "/^python -m sherlock_aa360 \"[\\w .:\\\\()\\[\\],'+=#@!~%&-]+\" (?:--report-level (?:high-level|detailed|pad)|--design-brief) --output-dir \"[\\w .:\\\\()\\[\\],'+=#@!~%&-]+\"$/": {
      "approve": true,
      "matchCommandLine": true
    }
  }
}
```

The rule approves only those exact commands with plain double-quoted paths. Anything chained before or after it, and paths containing `$`, backticks, `/` or other quote characters, still require approval.

Install or refresh Sherlock in the personal VS Code profile. The installer writes the shared workspace (the folder that contains `Sherlock`) into the personal agent's command:

```powershell
.\scripts\install-personal-agent.ps1
```

Or run the local wrapper:

```powershell
.\scripts\run-sherlock.ps1 -Source "$HOME\Downloads\Export.zip" -ProcessName "My Process" -ReportLevel high-level
```

Direct CLI usage:

```powershell
python -m sherlock_aa360 "$HOME\Downloads\Export.zip" --report-level high-level `
    --output "..\My_Process_Documentation\My_Process_AA360_Documentation_High_Level.docx"

python -m sherlock_aa360 "$HOME\Downloads\Export.zip" --report-level detailed `
    --output "..\My_Process_Documentation\My_Process_AA360_Documentation_Detailed.docx"

# Or let Sherlock name it: ..\<Process>_Documentation\<Process>_AA360_Documentation_<yyyyMMdd>_v<version>_Detailed.docx
python -m sherlock_aa360 "$HOME\Downloads\Export.zip" --report-level detailed --output-dir ".."
```

## Power Automate Desktop migration guide

Ask Sherlock for a **PAD**, **Power Automate** or **migration** document. It asks nothing and runs one command, covered by the same auto-approval rule:

```powershell
python -m sherlock_aa360 "<export>" --report-level pad --output-dir "<shared workspace>"
```

This writes `<Process>_PAD_Migration_<date>_v<version>.docx`: PAD flows and subflows with every action and its exact parameters, variables with types, a UI element repository with converted selectors, error handling (On block error), an AA360-to-PAD mapping summary, Low/Medium/High complexity per flow, Power Automate cloud trigger suggestions, and appendices for skipped disabled actions, test-only debug messages and translation gaps.

The translation is always AI-authored. With `GITHUB_TOKEN` (a fine-grained token with `models:read`) set, Sherlock asks GitHub Models (`SHERLOCK_PAD_MODEL`, default `anthropic/claude-opus-5.5`) directly, switching from one call to per-phase calls if needed. Without a token, or if the API fails, the command exits with code 3 and the chat model writes the design, then reruns the same command. See [PAD migration](.github/skills/aa360-bot-documentation/references/pad-migration.md). Only use the API where sending the secrets-redacted bot configuration to GitHub Models is approved.

## Report levels

The CLI accepts `--report-level {high-level,detailed}`. Direct CLI/API calls and the PowerShell wrapper default to `detailed` for backward compatibility. The chat agent always passes the selected level explicitly.

- **High-level** contains only brief evidence-based process/bot descriptions, process/architecture maps, and subtasks with call/dependency semantics and unresolved-reference warnings. It has **zero action rows** and no configuration dumps, resource inventories, or technical Documentation Notes.
- **Detailed** includes the **same high-level overview**, plus resource dependencies, detailed per-bot workflow/stage maps, every action and configuration (including disabled actions, Catch and Else branches), and technical Documentation Notes.

Both modes discover the full source model and enforce security checks. High-level never hides unresolved references. Validation requires detailed action-row count to equal the source count and high-level action-row count to be zero.

For multi-bot overviews, Sherlock uses a page-bounded **architecture atlas per caller**, with labelled source-to-target call/dependency links. Stable bot IDs repeat for shared/cyclic references; inventory sheets retain isolated bots. A dependency is not proof of runtime execution order. Single-bot high-level reports use a workflow map.

Maps flow top-to-bottom with measured card sizes and wrapping, approximately 8.7 pt minimum text at 7-inch Word width, and sheets no larger than 1500 x 1850 pixels. Continuation sheets retain every bot/relationship; detailed Catch evidence has separate pages. Stages are never merged across application/business boundaries merely to force 16 stages. Source order is distinguished from runtime branches/loops: both Else alternatives are not presented as always executing, and no actions, decisions or conditional labels are invented.

These are **C4/flowchart-inspired conventions, not BPMN compliance**. Design sources and short summaries are in the [process-map reference](.github/skills/aa360-bot-documentation/references/process-map-design.md). Maps render locally; no source/business data is sent to external diagram services.

Model-drawn SVG pages must be static (no scripts, foreign objects, images, external references, entities or event handlers), 1500 px wide and at most 1850 px high, with fonts of at least 26 px, and must tag every bot, system and phase exactly once with `data-sherlock` keys on elements that show its name or title. Sherlock renders each accepted page inside a headless Microsoft Edge or Chrome as an `<img>`, so the browser itself also blocks scripts and external loads. Set `SHERLOCK_BROWSER` to use a specific browser executable.

The wrapper preserves the process-specific sibling output folder and dated version naming, adding `High_Level` or `Detailed` to both DOCX and evidence JSON filenames so mode outputs do not overwrite each other. Direct CLI users either choose a filename with `--output` or pass `--output-dir`, which applies the same folder and file naming using the process name from the entry bot's repository folder.

## Large exports

Do not attach multi-gigabyte AA360 exports to chat. Give Sherlock the local path or filename. The archive stays on the machine.

Sherlock opens the ZIP central directory, reads `manifest.json`, streams only task-bot JSON definitions, and leaves JARs, screenshots, workbooks, drivers and other binary resources untouched.

Create a small upload-safe evidence bundle without generating Word output:

```powershell
python -m sherlock_aa360 "$HOME\Downloads\Export.zip" `
    --evidence-bundle ".\My_Process_Evidence.json" `
    --bundle-redaction strict `
    --bundle-only
```

Available controls:

- `--cache-dir` — override the normalized-model cache location.
- `--no-cache` — force a fresh selective parse.
- `--max-json-mb` — limit each selected JSON entry.
- `--bundle-redaction strict` — redact emails, local paths, servers, SQL and literal secrets.
- `--bundle-redaction secrets` — retain business configuration while redacting literal secrets only.

Only strict bundles are supported for remote analysis; secret-only bundles are for authorized local review.

See [large-export architecture](docs/large-export-architecture.md) for safety, caching and remote-analysis details.

## Business workflow

```mermaid
flowchart TB
    A[Local AA360 export] --> B[Selective discovery and normalized cache]
    B --> C[Full bot, action and dependency model]
    C --> D[Evidence-based overview and subtask warnings]
    C --> M[Redacted design brief]
    M --> N[Chat model writes narrative, phases, systems and SVG diagrams]
    N --> O[Evidence, safety and legibility checks, local rendering]
    O --> D
    D --> E{Selected report level}
    E -->|high-level| F[Overview only: no action rows or resource inventory]
    E -->|detailed| G[Same overview plus resources, per-bot maps, all actions and notes]
    F --> H[Mode-aware coverage, map and security validation]
    G --> H
    H --> I[Save DOCX to local shared folder]
```

See [architecture](docs/architecture.md) for component and data-boundary details.

## Customizations

- Repository agent: `.github/agents/sherlock.agent.md`
- Repository skill: `.github/skills/aa360-bot-documentation/SKILL.md`
- Generator: `src/sherlock_aa360/generator.py`
- SVG diagram validation and rendering: `src/sherlock_aa360/diagrams.py`

The agent and skill are also suitable for personal-profile installation so Sherlock is available in every VS Code workspace.

## Testing

```powershell
python -m pip install -e ".[dev]"
python -m pytest
```

Regression coverage targets single/multi-bot discovery, calls and dependencies, shared/cyclic/isolated bots and unresolved references; report-level defaults and content boundaries; complete disabled/Catch/Else action evidence; atlas/stage-map coverage, wrapping and page bounds; Recorder/HTML cleanup and secret redaction. Large-export cases exercise selective streaming, unread binary payloads, path-traversal entries, compression-ratio rejection, bounded IO, caching, and strict evidence-bundle invariants.

An optional [GitHub Actions CI template](docs/github-actions-ci-template.yml) is included. Copy it to `.github/workflows/ci.yml` using credentials that have GitHub's separate `workflow` scope to enable hosted CI.

## Versioning

Sherlock uses calendar versions:

- Package/release version: `YYYY.MM.DD`
- Current release: `2026.12.03` / `2026-12-03`
- Git tag convention: `vYYYY.MM.DD` (created only when explicitly requested)
- Release history: [CHANGELOG.md](CHANGELOG.md)
- Generated file metadata records its generation date and source hash.

## Maintenance and publishing

When updating Sherlock itself, keep source, tests, README, architecture diagrams, skill references and calendar metadata synchronized. Refresh the personal agent/skill, then commit and push reviewed source-only changes to the configured GitHub repository and confirm the remote commit. Do not force-push or create release tags unless explicitly requested.

Exports, generated Word reports, caches, credentials and internal business content always remain local. If authentication or a remote conflict blocks publishing, report that clearly; a local commit is not a completed push. During multi-step maintenance, provide progress updates every 30-60 seconds while work remains.

## Security

Do not commit exports, generated documents, credentials, internal process data, or tokens. See [SECURITY.md](SECURITY.md).

## License

Proprietary internal-use license. See [LICENSE.md](LICENSE.md).
