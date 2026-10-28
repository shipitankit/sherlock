# Detailed Process-Map Design

## Objective

Process maps must explain the business workflow rather than merely group AA360 command packages. A reader should understand what happens, in which application, why the step exists, which bot performs it, and where outputs or errors go.

## Stage derivation

Preserve serialized execution order and derive boundaries from:

1. Process-stage variable assignments and AA360 Step titles.
2. Task-bot calls and dependency hand-offs.
3. Recorder menu paths and interaction intent:
   - deposit or transaction navigation
   - creation and modification
   - member allocation
   - report generation and save dialogs
4. SQL operation and table combinations, including server names.
5. File type, path and operation, including input CSVs, PDFs and logs.
6. Email subject, recipients and attachment purpose.
7. Workbook and worksheet operations.
8. Remaining date, variable and decision logic.

Do not pre-collect subtasks or globally deduplicate phases because either can change execution order.

## Branch handling

- Exclude Error Handler Catch branches from the normal business path.
- Derive a separate exception/business-continuity lane from the actual Catch descendants.
- Include actual failure activities when present: context capture, error logging, failure email, database status update, stop or rethrow.
- Repeated non-error stages must be marked as conditional paths.

## Application discovery

Infer the responsible system from action evidence:

- Recorder, Application, Window and keystroke actions: use object/window text and known application names such as ASIS, SAP, Salesforce, ServiceNow, Oracle, Chrome or Edge.
- Database actions: show SQL Server and configured server name.
- Excel actions: Microsoft Excel.
- Email actions: Outlook/email.
- File, folder, CSV and logging actions: shared drive/file system.
- Task-bot calls and internal orchestration: Automation Anywhere 360.

## Per-bot map content

The map header must contain:

- business process name
- bot name
- bot role
- bot purpose

Every stage card must contain:

- sequence number
- business-specific operation title
- concise evidence-based detail
- application/system badge and color
- source action count

## Overall orchestration map

Every bot card must contain:

- entry, subtask or shared-subtask role
- bot name
- concise business purpose
- principal applications
- action count
- labelled call/dependency arrows

## Visual standards

- Use a clean light background, consistent alignment and spacing.
- Use rounded cards, subtle shadows, thick directional arrows and strong visual hierarchy.
- Color-code applications consistently and include short application badges.
- Keep normal processing distinct from the red exception lane.
- Wrap or truncate text cleanly; never allow labels to overflow cards.
- Prefer two-column serpentine stage layouts for readable Word-page scaling.

## Validation

Reject generated documentation when:

- a stage uses a prohibited generic title despite available specific evidence
- a UI stage contains zero Recorder interactions
- a stage lacks operational detail or application context
- encoded Recorder blobs or raw HTML remain
- the action count, configuration coverage or embedded map count is incomplete
