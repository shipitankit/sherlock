# Sherlock

![Version](https://img.shields.io/badge/version-2026.10.29-17365D)
![Python](https://img.shields.io/badge/python-3.11%2B-2F75B5)

**Sherlock** is a custom GitHub Copilot agent and Python package that investigates Automation Anywhere 360 exports and produces concise, validated Word documentation with detailed business-process maps.

![Sherlock workflow](docs/sherlock-workflow.svg)

## Capabilities

- Reads original AA360 ZIPs, extracted exports, or individual task-bot definitions.
- Streams ZIP64 exports in place; it does not extract multi-gigabyte archives.
- Reads only the manifest and selected task-bot JSON while indexing other resources by metadata.
- Caches normalized bot models using archive/task fingerprints for repeated runs.
- Produces a small strictly redacted evidence bundle when remote-only analysis is necessary.
- Discovers master bots, subtasks, shared components, resources, and unresolved references.
- Reconstructs bot calls from manifests and action configurations.
- Builds an orchestration map and a detailed process map for every bot.
- Identifies business purpose, bot role, applications, SQL operations, files, email subjects, Recorder interactions, outputs, and exception paths.
- Produces compact AA360 List-style action rows with complete readable configuration.
- Removes encoded Recorder blobs and raw HTML while retaining actionable details.
- Preserves Credential Vault references and redacts literal secrets.
- Validates every action, rendered configuration, process map, and security constraint.

## Output policy

Operational Word documents and AA360 exports are **local only**. They are saved in process-specific documentation folders beside this repository in the shared workspace and are excluded from Git.

Example layout:

```text
Projects/
├── Sherlock/                         # version-controlled source
└── Bpay_IDPS_2.0_Documentation/      # local generated output
    └── Bpay_IDPS_2.0_AA360_Documentation.docx
```

## Quick start

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

Select the **Sherlock** agent in Copilot Chat and ask:

> Export.20261028_131926.axs219.zip is in Downloads. Create the AA360 Word documentation in the local shared workspace.

Install or refresh Sherlock in the personal VS Code profile:

```powershell
.\scripts\install-personal-agent.ps1
```

Or run the local wrapper:

```powershell
.\scripts\run-sherlock.ps1 -Source "$HOME\Downloads\Export.zip" -ProcessName "My Process"
```

Direct CLI usage:

```powershell
python -m sherlock_aa360 "$HOME\Downloads\Export.zip" --output "..\My_Process_Documentation\My_Process_AA360_Documentation.docx"
```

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

See [large-export architecture](docs/large-export-architecture.md) for safety, caching and remote-analysis details.

## Business workflow

```mermaid
flowchart LR
    A[AA360 export] --> B[Discover bots and dependencies]
    B --> C[Build bot orchestration graph]
    C --> D[Infer business stages and applications]
    D --> E[Render detailed process maps]
    B --> F[Render compact action steps]
    E --> G[Assemble Word document]
    F --> G
    G --> H[Validate completeness and security]
    H --> I[Save DOCX to local shared folder]
```

See [architecture](docs/architecture.md) for component and data-boundary details.

## Customizations

- Repository agent: `.github/agents/sherlock.agent.md`
- Repository skill: `.github/skills/aa360-bot-documentation/SKILL.md`
- Generator: `src/sherlock_aa360/generator.py`

The agent and skill are also suitable for personal-profile installation so Sherlock is available in every VS Code workspace.

## Testing

```powershell
python -m pip install -e ".[dev]"
python -m pytest
```

The v2026.10.29 suite contains six tests, including a synthetic large ZIP with an ignored multi-megabyte binary payload and path-traversal entry, plus compression-ratio rejection.

An optional [GitHub Actions CI template](docs/github-actions-ci-template.yml) is included. Copy it to `.github/workflows/ci.yml` using credentials that have GitHub's separate `workflow` scope to enable hosted CI.

## Versioning

Sherlock uses calendar versions:

- Package/release version: `YYYY.MM.DD`
- Git tag: `vYYYY.MM.DD`
- Release history: [CHANGELOG.md](CHANGELOG.md)
- Generated file metadata records its generation date and source hash.

## Security

Do not commit exports, generated documents, credentials, internal process data, or tokens. See [SECURITY.md](SECURITY.md).

## License

Proprietary internal-use license. See [LICENSE.md](LICENSE.md).
