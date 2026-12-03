# Security

- Keep AA360 export ZIPs and generated Word documents outside version control.
- Never upload multi-gigabyte source exports to chat; process local paths with selective streaming.
- Use strict evidence bundles for remote analysis and review them before transfer.
- Normalized caches remain in the local user profile and are excluded from Git.
- Do not commit credentials, tokens, internal emails, server names, SQL content, or business data.
- Sherlock preserves Credential Vault references but redacts literal secret-like values.
- `--report-level pad` sends the secrets-redacted PAD brief (bot configuration including paths, servers, mailboxes, SQL and selectors) to GitHub Models only when `GITHUB_TOKEN` is set. Use it only where that is approved. The token is read from the environment, sent only to the fixed HTTPS endpoint, never printed or saved, and must never be committed. Model output is validated as untrusted input.
- Report security issues privately to the repository owner rather than opening a public issue.
