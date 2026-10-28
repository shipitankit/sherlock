# Multi-Bot Coverage and Limitations

## Discovery order

1. Read the nearest export `manifest.json`.
2. Load every manifest file whose content type is `application/vnd.aa.taskbot`.
3. Scan `Automation Anywhere/Bots` for additional JSON task definitions containing `nodes` and `variables`.
4. Treat each discovered definition as one independently documented bot.

## Relationship resolution

The generator builds a directed task graph using two evidence sources:

- Manifest `manualDependencies` and `scannedDependencies` produce **Depends on** relationships.
- Action configurations from commands whose package or command name includes run, execute, task, subtask, or bot produce **Calls** relationships when their repository path or unique bot name matches a discovered task bot.

When both exist for the same source and target, **Calls** takes precedence because it represents executable evidence.

## Entry bot selection

Bots with no incoming task relationship are entry candidates. Names containing Master, Main, Parent, or Orchestrator are prioritized. More than one entry bot is supported and displayed.

## Shared, nested, and cyclic subtasks

- Shared subtasks remain one document section with multiple incoming arrows.
- Nested subtasks are assigned successive graph levels.
- Cycles do not cause recursive expansion; each bot is documented once and each detected relationship remains recorded.

## Non-task dependencies

Templates, workbooks, scripts, database drivers, configuration files, and other non-task manifest files remain resource dependencies. Their file contents are not interpreted as AA360 actions.

## Incomplete exports

A task's steps can be documented only when its task-bot JSON definition is present. If an action points to a repository bot path that is not bundled, the document labels it **Unresolved task/subtask reference**. Re-export the master process with dependencies or include the referenced task bot in the same export for full coverage.

## Process-map derivation

Per-bot stages are inferred in this order:

1. Assignments to result variables whose name contains `stage`.
2. AA360 Step titles.
3. Detected subtask calls.
4. Fallback grouping by command domain, such as initialization, file preparation, workbook processing, data transformation, database work, notifications, and exception handling.

The action sections remain the authoritative complete sequence when a generated phase map is necessarily higher-level.
