# Changelog

All notable changes use calendar versions in `YYYY.MM.DD` format.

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
