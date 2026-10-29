# Sherlock Architecture

## Repository workflow

```mermaid
flowchart LR
    A[Local AA360 ZIP or extracted export] --> B[ZIP64 index or folder scan]
    B --> C[Selective manifest and task discovery]
    C --> D[Task and resource dependency graph]
    C --> K[Normalized-model cache]
    K --> D
    D --> E[Business-stage and application inference]
    E --> F[Detailed orchestration and per-bot maps]
    C --> G[Compact action and configuration rendering]
    F --> H[DOCX assembly]
    G --> H
    H --> I[Completeness and security validation]
    I --> J[Local shared output folder]
    D --> N[Strict thin evidence bundle]
    N -. optional small upload .-> O[Remote analysis]

    K[Credential and secret policy] -.-> G
    L[Calendar version] -.-> H
    M[Sherlock agent and AA360 skill] -.-> B
    P[Large binaries remain unread] -.-> B
```

## Components

- **Sherlock custom agent** — user-facing investigation and documentation workflow.
- **AA360 documentation skill** — operational rules and quality gates.
- **Generator package** — export parsing, dependency analysis, process inference, graphics, Word assembly, and validation.
- **Selective archive reader** — indexes ZIP64 archives and streams only manifest/task JSON without extraction.
- **Normalized cache** — reuses parsed bot models based on manifest/task CRC fingerprints.
- **Evidence-bundle writer** — produces a small strict or secret-only normalized JSON bundle for remote analysis.
- **Local output wrapper** — saves dated Word documents beside the repository in the shared workspace.
- **Tests and CI template** — protect dependency, Recorder, HTML, process-map, and document completeness behavior.

## Data boundary

AA360 exports, caches and generated Word files remain local. Strict evidence bundles are optional and contain no binary resources or raw task files. Git tracks only source, tests, instructions, diagrams, and release metadata.
