# Large AA360 Export Processing

## Default behavior

Treat the original export as a local data source, not a chat attachment. Accept its filesystem path and invoke Sherlock locally.

For ZIP or ZIP64 inputs:

1. Index the central directory.
2. Read the shallowest manifest.
3. Resolve task entries from manifest content types.
4. Stream only bounded task-bot JSON.
5. Index other resources by metadata.
6. Build or restore the normalized process model.
7. Generate DOCX and optional evidence bundles locally.

Never extract the complete archive.

## Cache behavior

The normalized cache is keyed by parser version, archive size/mtime, manifest CRC and selected task CRC/size metadata. It must not require hashing the complete archive.

Use the default per-user cache unless the user supplies `--cache-dir`. Respect `--no-cache` for forced fresh parsing.

## Remote-only evidence bundle

Create an evidence bundle only when another system cannot access the local ZIP. The strict profile is the safe default.

A bundle may contain normalized bot names, roles, stages, applications, action titles and redacted configuration. It must not include:

- raw task JSON
- package JARs
- screenshots or Recorder images
- encoded UI-object blobs
- workbooks or reports
- literal credentials
- local/UNC/repository paths in strict mode
- email addresses, SQL statements, server names or IP addresses in strict mode

## Safeguards

- Reject encrypted selected entries.
- Reject archives over the entry-count limit.
- Reject selected JSON over the configured size.
- Reject suspicious selected-entry compression ratios.
- Bound every selected read.
- Never write archive entry paths to disk.
- Use atomic cache writes.
- Fail clearly for invalid manifest-declared task JSON.
- Skip unrelated invalid fallback candidates.

## Completion report

For ZIP inputs, report:

- input mode `zip-stream`
- archive size and entry count
- selected bytes read and percentage
- extraction avoided
- cache state
- bots, relationships, resources, actions and output paths
