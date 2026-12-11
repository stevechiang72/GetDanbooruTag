# Undo history for the active list, and a live Prompt preview

Only 「清空重選」 could be undone. A mis-click that removed a tag lost its weight and its place in the order, and the user could not see the final Prompt String until after copying it.

**Every change to the active list can be undone and redone.** That covers adding, removing, moving, a weight change, clearing and importing a text file or a PNG. `frontend/src/history.ts` keeps pure undo and redo stacks of whole-list snapshots: both sections in order, plus weights. Each entry is the list as it was before a step, with a label such as 「加入「微笑」」. The stack keeps the newest 50 steps. Quick repeats with the same key within 1.5 s merge into one step, so pressing ＋ three times undoes in one go.

- **Controls:** Ctrl+Z undoes and Ctrl+Y or Ctrl+Shift+Z redoes. The keys are ignored while the user is typing in a text field, so it keeps its own undo, and while the settings dialog is open. A focused checkbox, radio button or drop-down list has no undo of its own and does not block them. The tray also has ↶ and ↷ buttons whose tooltip names the step.
- **How a step is undone:** the snapshot is sent with `PUT /api/tag-list/state`, which replaces the list atomically, so no per-step inverse operations are needed.
- **When the stack is cleared:** switching lists, restoring a backup or recovering from a failed request reloads the list from the server. The stack is cleared then, because its snapshots belong to another list or can no longer be trusted. An import reloads too, but records the list from before it as one step.
- **Recent and Favorite Tags are not part of the history.**

**All list changes share one queue.** Weight changes used to be sent with `PUT /api/tag-list/weights` through a separate queue in `TagListPanel`. An undo pressed right after ＋ could then reach the server before the weight change and be overwritten by it. Weight changes now go through `App.tsx`, as a whole-list `PUT /api/tag-list/state`, in the same serial queue as every other list change. `App.tsx` keeps the newest list in a ref, so each quick click builds on the previous one.

**The preview shows exactly what 「複製」 copies.** Above the copy buttons, the tray shows the positive Prompt String and, if there are negative tags, the negative one. The text comes from the same `GET /api/tag-list/export` with the same options that copying uses, so escaping, weights, group weight, prefixes and the order of 「依分類排列」 are identical. The preview is requested 300 ms after the list or the options change. It runs in the list queue, after any change still being sent, so it never shows a list the server has not saved yet. A long preview scrolls inside its box and does not push the buttons away.
