# Security

- Keep AA360 export ZIPs and generated Word documents outside version control.
- Never upload multi-gigabyte source exports to chat; process local paths with selective streaming.
- Use strict evidence bundles for remote analysis and review them before transfer.
- Normalized caches remain in the local user profile and are excluded from Git.
- Do not commit credentials, tokens, internal emails, server names, SQL content, or business data.
- Sherlock preserves Credential Vault references but redacts literal secret-like values.
- Report security issues privately to the repository owner rather than opening a public issue.
