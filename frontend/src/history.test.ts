import { describe, expect, it } from "vitest";
import { HISTORY_LIMIT, MERGE_WINDOW, changed, emptyHistory, record, redo, undo } from "./history";
import type { ActiveList } from "./types";

const list = (tags: string[], weights: Record<string, number> = {}): ActiveList => ({
  tags,
  negative_tags: [],
  weights,
  trigger: "",
  trigger_links: {},
});

describe("undo history", () => {
  it("undoes and redoes steps in order", () => {
    let history = record(emptyHistory, list([]), "加入 a", 0);
    history = record(history, list(["a"]), "加入 b", 10);

    const first = undo(history, list(["a", "b"]), 20)!;
    expect(first.list).toEqual(list(["a"]));
    expect(first.label).toBe("加入 b");
    const second = undo(first.history, first.list, 30)!;
    expect(second.list).toEqual(list([]));
    expect(undo(second.history, second.list, 40)).toBeNull();

    const again = redo(second.history, second.list, 50)!;
    expect(again.list).toEqual(list(["a"]));
    expect(redo(again.history, again.list, 60)!.list).toEqual(list(["a", "b"]));
  });

  it("a new step drops what could be redone", () => {
    const history = record(emptyHistory, list([]), "加入 a", 0);
    const undone = undo(history, list(["a"]), 10)!;

    expect(record(undone.history, list([]), "加入 c", 20).redo).toEqual([]);
  });

  it("merges quick repeats of the same key into one step that goes back to before the first", () => {
    let history = record(emptyHistory, list(["a"]), "a 的權重", 0, "weight:a");
    history = record(history, list(["a"], { a: 1.1 }), "a 的權重", MERGE_WINDOW - 1, "weight:a");
    history = record(history, list(["a"], { a: 1.2 }), "a 的權重", 2 * MERGE_WINDOW - 2, "weight:a");

    expect(history.undo).toHaveLength(1);
    expect(undo(history, list(["a"], { a: 1.3 }), 0)!.list).toEqual(list(["a"]));
    // After a pause, or for another tag, it is a new step.
    expect(record(history, list(["a"], { a: 1.3 }), "a 的權重", 10 * MERGE_WINDOW, "weight:a").undo).toHaveLength(2);
    expect(record(history, list(["a"], { a: 1.3 }), "b 的權重", 2 * MERGE_WINDOW, "weight:b").undo).toHaveLength(2);
  });

  it("keeps only the newest steps and never changes its input", () => {
    let history = emptyHistory;
    for (let index = 0; index < HISTORY_LIMIT + 5; index += 1) history = record(history, list([String(index)]), "x", index * 10_000);

    expect(history.undo).toHaveLength(HISTORY_LIMIT);
    expect(history.undo[0].list).toEqual(list(["5"]));
    expect(emptyHistory.undo).toEqual([]);
  });

  it("tells whether a step changed the list", () => {
    expect(changed(list(["a"]), list(["a"]))).toBe(false);
    expect(changed(list(["a"]), list(["a"], { a: 1.2 }))).toBe(true);
  });
});
