import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

it("adds, packs and deletes an item", () => {
  render(<App />);
  fireEvent.change(screen.getByLabelText("New item"), { target: { value: "Passport" } });
  fireEvent.click(screen.getByText("Add"));
  expect(screen.getByRole("status").textContent).toBe("0 of 1 packed");

  fireEvent.click(screen.getByLabelText("Passport"));
  expect(screen.getByRole("status").textContent).toBe("1 of 1 packed");

  fireEvent.click(screen.getByLabelText("Delete Passport"));
  expect(screen.getByRole("status").textContent).toContain("Nothing on the list yet");
});
