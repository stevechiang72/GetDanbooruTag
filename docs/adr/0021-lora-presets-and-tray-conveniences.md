# LoRA presets, and smaller conveniences around the tray

**LoRA presets are stored on the server, next to Prompt presets.** The same LoRA's trigger words were retyped in every list that used it. A LoRA preset is a name and a trigger text (`lora_presets`, migration 8), served by `/api/lora-presets` and kept in the Personal Data Backup with the usual add-only, conflict-reporting restore. It lives on the server rather than in `localStorage` so the standalone edition, another browser and a backup all see the same ones. Picking one in the dropdown and pressing 套用 appends its comma-separated terms that the active list's trigger words do not already have (whole terms, so `sks` is not taken as present in `sks2`) and saves through the same path as typing, so linking (ADR 0018) and undo behave as they do for typed text. It is a separate kind from Prompt presets: those hold output options, this holds words that go into one list.

**Conveniences that need no decision of their own, recorded here so they are not undone by accident:**

- Clicking the Prompt preview copies that part (positive or negative); it uses the same `copy()` as the buttons.
- The left column ends with a legend of group colors, using the same hue formula as the chips.
- The tray can be dragged wider (or narrowed with ←/→ on its edge; double-click resets). The width is a browser preference (`trayWidth`), and CSS still leaves the middle column at least 420px when the window shrinks.
- Conflict hints offer one button per tag to remove it. They only remove, through the normal removal, so each is undoable; the hints themselves still never change anything (prompt_rules).
- Chips in the middle carry a ☆ (shown on hover, or always once favorited; F on a focused chip). The star is outside the Tab order so a page of chips does not double its tab stops.
- Several PNGs can be imported at once, from the file picker or by dropping them on the tray. They are sent one by one through the existing endpoint after pending list changes, reported together, and the whole batch is one undo step. File drops elsewhere on the page are ignored instead of letting the browser open the image.
- A tag's weight can be typed (Enter or leaving the field applies it, Esc cancels, 1 or nothing resets), stepped by 0.1 with ↑/↓ or the mouse wheel over the field, or changed with −/＋ (`weight.ts`, `WeightInput.tsx`). The wheel listener is not passive so the tray does not scroll at the same time. Changes to the same tag less than 1.5 s apart (wheel ticks, arrows, −/＋) merge into one undo step (`history.ts`, `MERGE_WINDOW`), so one Ctrl+Z goes back to the weight before them.
- Deleting a LoRA preset or a Prompt preset asks first, like deleting a list; presets have no undo.
