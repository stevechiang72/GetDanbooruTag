import { describe, expect, it } from "vitest";
import { LIST_NAME_LIMIT, copyName } from "./listName";

describe("copyName", () => {
  it("adds 副本, then a number when that is taken", () => {
    expect(copyName("角色 A", ["角色 A"])).toBe("角色 A 副本");
    expect(copyName("角色 A", ["角色 A", "角色 A 副本"])).toBe("角色 A 副本 2");
    expect(copyName("角色 A", ["角色 A", "角色 A 副本", "角色 A 副本 2"])).toBe("角色 A 副本 3");
  });

  it("stays within the name limit", () => {
    const long = "長".repeat(LIST_NAME_LIMIT);
    const first = copyName(long, [long]);
    expect(first.length).toBe(LIST_NAME_LIMIT);
    expect(first.endsWith(" 副本")).toBe(true);
    const second = copyName(long, [long, first]);
    expect(second.length).toBe(LIST_NAME_LIMIT);
    expect(second.endsWith(" 副本 2")).toBe(true);
  });
});
