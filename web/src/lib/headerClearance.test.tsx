import { act, fireEvent, render, screen } from "@testing-library/react";
import { useRef } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { focusQuietly, useHeaderClearance } from "./headerClearance";

let headerHeight: number;
let position: string;
let top: number; // where the page's items are in the window
let scrollBy: ReturnType<typeof vi.fn>;

// jsdom has no layout, so the header and the items get their boxes here.
beforeEach(() => {
  headerHeight = 57;
  position = "sticky";
  top = 30;
  scrollBy = vi.fn();
  vi.stubGlobal("scrollBy", scrollBy);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const isHeader = this.tagName === "HEADER";
    const height = isHeader ? headerHeight : this.getAttribute("role") === "alertdialog" ? 160 : 40;
    const at = isHeader ? 0 : this.getAttribute("role") === "alertdialog" ? top - 100 : top;
    return { top: at, bottom: at + height, height, left: 0, right: 100, width: 100, x: 0, y: at, toJSON: () => null };
  });
});

function Page() {
  const header = useRef<HTMLElement>(null);
  useHeaderClearance(header);
  return (
    <>
      <header ref={header} style={{ position: position as "sticky" }}><button>Menu</button></header>
      <button>Approve</button>
      <div role="alertdialog"><button>Cancel</button></div>
    </>
  );
}
const padding = () => document.documentElement.style.getPropertyValue("--header-clearance");
const frame = () => act(() => new Promise<void>((r) => requestAnimationFrame(() => r())));
const button = (name: string) => screen.getByRole("button", { name });

it("follows the real height of the header, and cleans up", () => {
  const { unmount } = render(<Page />);
  expect(padding()).toBe("65px");
  headerHeight = 112;
  fireEvent(window, new Event("resize"));
  expect(padding()).toBe("120px");
  unmount();
  expect(padding()).toBe("");
});

it("needs no room when the header scrolls away in a short window", async () => {
  position = "relative";
  render(<Page />);
  expect(padding()).toBe("0px");
  button("Approve").focus();
  await frame();
  expect(scrollBy).not.toHaveBeenCalled();
});

it("moves a focused item out from under the header", async () => {
  render(<Page />);
  button("Approve").focus();
  await frame();
  expect(scrollBy).toHaveBeenCalledWith(0, 30 - 65);
});

it("shows the question too when a confirm button gets focus", async () => {
  top = 150;
  render(<Page />);
  button("Cancel").focus();
  await frame();
  expect(scrollBy).toHaveBeenCalledWith(0, 50 - 65);
});

it("leaves the page alone when nothing is covered", async () => {
  top = 300;
  render(<Page />);
  button("Approve").focus();
  await frame();
  button("Menu").focus();
  await frame();
  expect(scrollBy).not.toHaveBeenCalled();
});

it("does not move the page under the pointer, or against code that placed it", async () => {
  render(<Page />);
  fireEvent.mouseDown(button("Approve"));
  button("Approve").focus();
  fireEvent.mouseUp(button("Approve"));
  await frame();
  button("Menu").focus();
  focusQuietly(button("Approve"));
  await frame();
  expect(button("Approve")).toHaveFocus();
  expect(scrollBy).not.toHaveBeenCalled();
});
