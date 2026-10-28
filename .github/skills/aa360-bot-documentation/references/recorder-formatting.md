# Recorder and UI Automation Formatting

## Purpose

AA360 Recorder actions contain a serialized UI-object blob and capture metadata intended for the runtime. Those fields are not useful in process documentation and can make one action span multiple pages. The documenter must retain the human-meaningful interaction while suppressing machine-only payloads.

## Readable action title

Derive the title from the configured action and control:

- Button `CLICK` or `LEFTCLICK` → **Click Button "target"**
- Menu `SELECTITEMBYTEXT` → **Select item by text "value" from Menu bar "target"**
- Text box `SETTEXT` → **Set text Text box "target"**
- Text box or label `GETPROPERTY` → **Get property "property" from Control "target"**
- Unknown action → **Capture Control "target"**

## Fields to retain

- Control type and best available target name
- Window/session expression
- Automation technology and meaningful browser type
- Enabled selector criteria, including path and enabled names
- Useful populated target metadata: name, item name, description, ID, class, parent, value, state, default action, and index
- Interaction type and configured input/property/menu item
- Run-in-background, input type, wait, and delay options
- Screenshot rectangle coordinates and dimensions as a screen region
- Elevated or secure-recording flags when true
- Return variable or result mappings

## Fields to suppress

- `blob` and other base64/encoded UI-object payloads
- Full serialized `uiObject` dictionaries
- Thumbnail and screenshot metadata paths
- Thumbnail rectangle
- Empty/default type-wrapper fields
- Raw HTML tags

## HTML behavior

Convert HTML configuration strings into plain readable text. Preserve visible text, table cell separation, line breaks, variables, and expressions; discard tags and inline styling.

## Validation

- Recorder action count must remain unchanged.
- No Recorder row may contain `Blob:` or a long `eyJ...`-style encoded payload.
- Recorder rows should remain below 2,500 characters.
- Every field emitted by the specialized Recorder formatter must appear in the Word action row.
- The complete Word document must not contain raw HTML element markup.
