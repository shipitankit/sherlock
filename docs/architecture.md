# Sherlock Architecture

## Repository workflow

```mermaid
flowchart LR
    A[AA360 ZIP or extracted export] --> B[Secure input preparation]
    B --> C[Manifest and Bots-tree discovery]
    C --> D[Task and resource dependency graph]
    D --> E[Business-stage and application inference]
    E --> F[Detailed orchestration and per-bot maps]
    C --> G[Compact action and configuration rendering]
    F --> H[DOCX assembly]
    G --> H
    H --> I[Completeness and security validation]
    I --> J[Local shared output folder]

    K[Credential and secret policy] -.-> G
    L[Calendar version] -.-> H
    M[Sherlock agent and AA360 skill] -.-> B
```

## Components

- **Sherlock custom agent** — user-facing investigation and documentation workflow.
- **AA360 documentation skill** — operational rules and quality gates.
- **Generator package** — export parsing, dependency analysis, process inference, graphics, Word assembly, and validation.
- **Local output wrapper** — saves dated Word documents beside the repository in the shared workspace.
- **Tests and CI template** — protect dependency, Recorder, HTML, process-map, and document completeness behavior.

## Data boundary

AA360 exports and generated Word files remain local. Git tracks only source, tests, instructions, diagrams, and release metadata.
