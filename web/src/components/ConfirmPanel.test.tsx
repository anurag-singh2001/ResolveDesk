import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode, useRef, useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ConfirmPanel } from "./ConfirmPanel";

const onConfirm = vi.fn();

/** `swap`: the panel takes the opener's place, so the opener is a new element after closing. */
function Page({ swap = false, busy = false }: { swap?: boolean; busy?: boolean }) {
  const [open, setOpen] = useState(false);
  const back = useRef<HTMLButtonElement>(null);
  return (
    <>
      <button type="button">Before</button>
      {!(swap && open) && <button type="button" ref={back} onClick={() => setOpen(true)}>Reject</button>}
      {open && (
        <ConfirmPanel title="Reject this refund?" confirmLabel="Yes, reject" busy={busy} onConfirm={onConfirm} onCancel={() => setOpen(false)} returnFocusRef={back}>
          <label>Note <input /></label>
        </ConfirmPanel>
      )}
      <button type="button">After</button>
    </>
  );
}

const open = async () => userEvent.click(screen.getByRole("button", { name: "Reject" }));

describe("<ConfirmPanel>", () => {
  it("is named, and starts on the safe choice", async () => {
    render(<Page />);
    await open();
    expect(screen.getByRole("alertdialog", { name: "Reject this refund?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
  });

  it("keeps Tab and Shift+Tab inside, also after a click elsewhere", async () => {
    render(<Page />);
    await open();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Yes, reject" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByLabelText("Note")).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(screen.getByRole("button", { name: "Yes, reject" })).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "After" }));
    await userEvent.tab();
    expect(screen.getByLabelText("Note")).toHaveFocus();
  });

  it.each([
    ["the opener", false],
    ["the opener's replacement", true],
  ])("closes on Escape and returns focus to %s", async (_name, swap) => {
    render(<StrictMode><Page swap={swap} /></StrictMode>);
    await open();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toHaveFocus();
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("while busy says so, holds focus, and cannot be closed or sent again", async () => {
    onConfirm.mockClear();
    const { rerender } = render(<Page />);
    await open();
    rerender(<Page busy />);
    const panel = screen.getByRole("alertdialog");
    expect(panel).toHaveFocus();
    expect(screen.getByRole("status")).toHaveTextContent("Sending…");
    expect(screen.getByRole("button", { name: "Sending…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    await userEvent.keyboard("{Escape}{Enter}");
    expect(panel).toBeInTheDocument();
    expect(onConfirm).not.toHaveBeenCalled();
    rerender(<Page />); // refused: the choice is open again
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
  });

  it("confirms only on the confirm button", async () => {
    onConfirm.mockClear();
    render(<Page />);
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Yes, reject" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });
});
