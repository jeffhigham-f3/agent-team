import { type FormEvent, useEffect, useState } from "react";
import { addItem, loadItems, packedCount, removeItem, saveItems, toggleItem } from "./list";

export function App() {
  const [items, setItems] = useState(() => loadItems());
  const [name, setName] = useState("");

  useEffect(() => saveItems(items), [items]);

  function add(event: FormEvent) {
    event.preventDefault();
    setItems(addItem(items, name));
    setName("");
  }

  return (
    <main>
      <h1>Packing List</h1>
      <p role="status">
        {items.length === 0
          ? "Nothing on the list yet. Add your first item."
          : `${packedCount(items)} of ${items.length} packed`}
      </p>
      <form onSubmit={add}>
        <input
          aria-label="New item"
          placeholder="Passport"
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <button type="submit" disabled={!name.trim()}>
          Add
        </button>
      </form>
      <ul>
        {items.map((item) => (
          <li key={item.id}>
            <label className={item.packed ? "packed" : undefined}>
              <input
                type="checkbox"
                checked={item.packed}
                onChange={() => setItems(toggleItem(items, item.id))}
              />
              <span>{item.name}</span>
            </label>
            <button
              type="button"
              className="quiet"
              aria-label={`Delete ${item.name}`}
              onClick={() => setItems(removeItem(items, item.id))}
            >
              Delete
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}
