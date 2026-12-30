export type Item = { id: string; name: string; packed: boolean };

const KEY = "packing-list";

export function addItem(items: Item[], name: string): Item[] {
  const trimmed = name.trim();
  if (!trimmed) return items;
  return [...items, { id: crypto.randomUUID(), name: trimmed, packed: false }];
}

export function toggleItem(items: Item[], id: string): Item[] {
  return items.map((item) => (item.id === id ? { ...item, packed: !item.packed } : item));
}

export function removeItem(items: Item[], id: string): Item[] {
  return items.filter((item) => item.id !== id);
}

export function packedCount(items: Item[]): number {
  return items.filter((item) => item.packed).length;
}

function isItem(value: unknown): value is Item {
  if (typeof value !== "object" || value === null) return false;
  const item = value as Record<string, unknown>;
  return (
    typeof item.id === "string" && typeof item.name === "string" && typeof item.packed === "boolean"
  );
}

/** The saved list, or an empty one when nothing usable is saved. */
export function loadItems(storage: Storage = localStorage): Item[] {
  try {
    const saved: unknown = JSON.parse(storage.getItem(KEY) ?? "[]");
    return Array.isArray(saved) ? saved.filter(isItem) : [];
  } catch {
    return [];
  }
}

export function saveItems(items: Item[], storage: Storage = localStorage): void {
  storage.setItem(KEY, JSON.stringify(items));
}
