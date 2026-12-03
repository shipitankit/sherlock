# PAD Migration Guide

`--report-level pad` writes `<Process>_Documentation\<Process>_PAD_Migration_<yyyyMMdd>_v<version>.docx`: a Power Automate Desktop (PAD) rebuild guide with flows, subflows, every action with exact parameters, variables, UI elements, error handling, complexity, cloud trigger suggestions and appendices for skipped, test-only and gap steps.

An AI model always writes the translation; Sherlock never maps actions with rules. Sherlock only checks the translation and renders it.

## One command, fewest approvals

```powershell
python -m sherlock_aa360 "<export>" --report-level pad --output-dir "<shared workspace>"
```

The README auto-approval rule covers this form. The command:

1. Writes `<Process>_PAD_Brief.json` (secrets removed; full action configuration, phase hints, the PAD action list and the design template).
2. If no `<Process>_PAD_Design.json` exists and `GITHUB_TOKEN` is set, asks GitHub Models (`SHERLOCK_PAD_MODEL`, default `anthropic/claude-opus-5.5`) for the full translation in one call, with one correction round. If that call fails or hits the output limit, it switches to one call per group of business phases (`SHERLOCK_PAD_CHUNK_ACTIONS`, default 40 actions) plus a closing call, then asks for one subflow diagram per flow. The result is saved as the design file, so reruns reuse it without calling the API again.
3. Validates the design and renders the Word guide.

Exit codes: `0` passed; `1` `ERROR:` lines in the design (fix the JSON or SVG, rerun); `3` the API is unavailable, so the chat model writes the design.

## When the chat model writes the design (exit code 3)

Read the brief with the file tools. Write `<Process>_PAD_Design.json` at the printed target following `design_template` and the brief instructions. For large bots split it into `<Process>_PAD_Design.part1.json`, `.part2.json`, ... (merged in order: flows by bot, subflows by name, lists concatenated); only the first part needs the schema and fingerprint. Draw one or more SVG subflow pages per flow (`B01:sf:n` keys, SVG contract from [model-drawn diagrams](./model-drawn-diagrams.md)) and list them in `diagrams`. Then rerun the same command. Ask the user nothing.

## Rules Sherlock enforces

- Every enabled AA360 action is in exactly one step (`aa` ranges) of its bot's flow; disabled actions, and everything nested under them, appear only in `skipped`, each exactly once.
- `module`/`action` are exact PAD designer names from `pad_actions`, or `GAP`/`GAP` with a `note` and cited actions. The guide shows the original AA360 configuration beside each gap and proposes nothing.
- Every `%Variable%` referenced and every output is declared with a PAD type. Sensitive variables hold only an empty value or a `{{PLACEHOLDER}}`.
- Every `Run subflow` names an existing subflow in `Call`; each flow has `Main`.
- Steps without AA360 source (other than End, Else and End region) state why they were `added`, for example suggested `On block error` handlers.
- Only `Display message` can be `test_only`; those steps are tagged "Test only - remove before production" and listed in an appendix.
- No HTML, redaction placeholders or secrets anywhere. `prerequisites`, `error_handling`, `cloud_triggers` and a complexity rating (Low/Medium/High with reasons) for each flow are required.

## Security

The brief sent to GitHub Models contains the bot configuration with literal secrets removed (file paths, servers, mailboxes, SQL and selectors remain). Only use the API where sending this content to GitHub Models is approved. The token is read from the environment, sent only to the fixed HTTPS endpoint and never written to disk or printed. Model output is treated as untrusted: it is validated before use, and SVG pages go through the same safety checks as map diagrams.
