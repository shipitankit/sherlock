# Large-Export Architecture

## Objective

Process multi-gigabyte AA360 exports without uploading them to an agent, extracting them to temporary storage, or reading binary resources that are irrelevant to process documentation.

## Local-first data flow

```mermaid
flowchart LR
    A[Local AA360 ZIP path] --> B[ZIP64 central-directory index]
    B --> C[Read manifest only]
    C --> D[Resolve task-bot entries]
    D --> E[Stream bounded task JSON]
    B --> F[Index resource metadata only]
    E --> G[Normalized process model]
    F --> G
    G --> H[Local DOCX generation]
    G --> I[Strict thin evidence bundle]
    I -. optional small upload .-> J[Remote agent]
    G --> P[Secrets-redacted PAD brief]
    P -. only when GITHUB_TOKEN is set .-> Q[GitHub Models PAD translation]
    K[JARs, PNGs, workbooks and binaries] --> L[Remain unread inside ZIP]
```

## Selective reads

Sherlock never calls archive extraction for ZIP inputs. It:

1. Reads the ZIP central directory with ZIP64 support.
2. Locates the shallowest `manifest.json`.
3. Reads and validates the manifest within a bounded size.
4. Resolves entries declared as `application/vnd.aa.taskbot`.
5. Optionally inspects only plausible fallback task definitions when a manifest is incomplete.
6. Streams each selected task JSON through a bounded read.
7. Records non-task resources from manifest and central-directory metadata.
8. Generates the normalized process model, maps and DOCX locally.

## Cache fingerprint

The cache does not hash the complete archive. Its fingerprint uses:

- parser version
- archive filename, byte size and modified timestamp
- manifest name, CRC, uncompressed size and compressed size
- selected task-entry names, CRCs and sizes

A cache hit still reads the small manifest but reconstructs bot definitions from the local normalized-model cache.

Default cache location:

- Windows: `%LOCALAPPDATA%/Sherlock/cache`
- Other platforms: `~/.cache/sherlock`

## Thin evidence bundle

The evidence bundle is normalized JSON rather than a copy of raw AA360 task files. It contains:

- archive and parser fingerprints
- bot names, roles and purposes
- task relationships and resource summaries
- detailed business stages and applications
- compact readable action configuration
- unresolved references and validation metrics

It excludes binary resources, raw UI-object blobs, screenshots, package JARs and raw task JSON.

### Redaction profiles

- **strict**: redacts literal secrets, emails, local/UNC/repository paths, configured server names, IP addresses and SQL text.
- **secrets**: preserves business configuration but redacts literal password/token/key material.

Use strict mode whenever a bundle may leave the local machine.

## Safety controls

- Maximum archive entry count: 100,000.
- Maximum selected JSON entry size: 50 MB by default; configurable.
- Maximum selected-entry compression ratio: 500:1.
- Encrypted selected entries are rejected.
- Reads are bounded to the configured maximum plus one byte.
- No archive paths are written to disk, preventing path traversal.
- Invalid fallback JSON is skipped; invalid manifest-declared task JSON fails explicitly.
- Atomic cache writes avoid partially written models.

## Validated benchmark

AA360 export tested on 29 October 2026:

- archive size: 1,117,021,438 bytes
- uncompressed archive size: 1,146,079,784 bytes
- central-directory entries: 142
- task bots: 5
- actions: 494
- selected bytes read on cache hit: 44,287 bytes
- archive percentage read: 0.0040%
- strict evidence bundle: approximately 343 KB
- full extraction: avoided
