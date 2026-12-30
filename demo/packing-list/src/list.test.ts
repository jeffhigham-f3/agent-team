import { beforeEach, describe, expect, it } from "vitest";
import { addItem, loadItems, packedCount, removeItem, saveItems, toggleItem } from "./list";

describe("the list", () => {
  it("adds a trimmed, unpacked item, and ignores a blank name", () => {
    const items = addItem([], "  Passport ");
    expect(items).toMatchObject([{ name: "Passport", packed: false }]);
    expect(addItem(items, "   ")).toBe(items);
  });

  it("counts packed items as they are ticked and deleted", () => {
    let items = addItem(addItem([], "Passport"), "Charger");
    items = toggleItem(items, items[0].id);
    expect(packedCount(items)).toBe(1);
    items = removeItem(items, items[0].id);
    expect(items).toMatchObject([{ name: "Charger" }]);
    expect(packedCount(items)).toBe(0);
  });
});

describe("saving", () => {
  beforeEach(() => localStorage.clear());

  it("loads what was saved", () => {
    const items = addItem([], "Passport");
    saveItems(items);
    expect(loadItems()).toEqual(items);
  });

  it("starts empty when the saved data is damaged", () => {
    localStorage.setItem("packing-list", "{not json");
    expect(loadItems()).toEqual([]);
    localStorage.setItem("packing-list", '[{"id": 1}, null]');
    expect(loadItems()).toEqual([]);
  });
});
