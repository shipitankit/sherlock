# Sherlock Repository Instructions

- Sherlock documents Automation Anywhere 360 exports as local-only Word files.
- Multi-gigabyte ZIPs must be streamed locally by path; never upload or fully extract them.
- Read only manifest/task JSON, cache normalized models, and leave binary resources unread.
- Strict evidence bundles are the only supported remote-analysis artifact for large exports.
- Keep the package cross-platform and compatible with Python 3.11+.
- Preserve execution order and complete action/configuration coverage.
- Keep generated documents, exports, credentials, internal business data, and temporary images out of Git.
- Process maps must be application-aware, evidence-based, visually polished, and separate normal flow from Catch branches.
- Recorder formatting must omit encoded blobs and retain readable control/action/selector information.
- Add tests for every parsing or rendering defect fixed.
- Use calendar versions (`YYYY.MM.DD`), update `VERSION`, package version, `CHANGELOG.md`, and Git tag together.
- Generated operational documents remain in process-specific folders beside this repository in the local shared workspace.
