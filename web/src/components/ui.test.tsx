import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Button, ChartLegend, ErrorState, Field, ScrollRegion, focusFirstInvalid, inputClass, useInvalidFocus } from "./ui";

describe("<Button>", () => {
  it("holds room for the busy label while idle, without adding it to the name", () => {
    render(<Button busyLabel="Sending…">Approve</Button>);
    const button = screen.getByRole("button", { name: "Approve" });
    expect(button).toBeEnabled();
    // Both labels sit in one grid cell, so the button is as wide as the wider one in either state.
    const spare = screen.getByText("Sending…");
    expect(spare).toHaveClass("invisible", "col-start-1", "row-start-1");
    expect(screen.getByText("Approve")).toHaveClass("col-start-1", "row-start-1");
  });

  it("says it is busy, keeps the idle label's room, and ignores clicks", () => {
    const onClick = vi.fn();
    render(<Button loading busyLabel="Sending…" onClick={onClick}>Approve</Button>);
    const button = screen.getByRole("button", { name: "Sending…" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
    expect(screen.getByText("Approve")).toHaveClass("invisible");
    fireEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  // A browser blurs a button that becomes disabled; jsdom does not, so the test does it.
  it("takes keyboard focus back when it is no longer busy", () => {
    const { rerender } = render(<Button>Save</Button>);
    const button = screen.getByRole("button");
    button.focus();
    rerender(<Button loading>Save</Button>);
    button.blur();
    rerender(<Button>Check again</Button>);
    expect(button).toHaveFocus();
  });

  it("does not take focus it did not have, or that has moved on", () => {
    const view = (loading: boolean) => (
      <>
        <Button loading={loading}>Save</Button>
        <input aria-label="Note" />
      </>
    );
    const { rerender } = render(view(true));
    rerender(view(false));
    expect(document.body).toHaveFocus();
    screen.getByRole("button").focus();
    rerender(view(true));
    screen.getByLabelText("Note").focus();
    rerender(view(false));
    expect(screen.getByLabelText("Note")).toHaveFocus();
  });

  it.each(["solid", "outline", "soft", "quiet", "danger"] as const)("%s keeps its name and size without a busy label", (variant) => {
    const { rerender } = render(<Button variant={variant}>Save</Button>);
    expect(screen.getByRole("button").className).toMatch(/enabled:active:bg-/);
    const icons = screen.getByText("Save").querySelectorAll("svg").length;
    rerender(<Button variant={variant} loading>Save</Button>);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    expect(screen.getByText("Save").querySelectorAll("svg")).toHaveLength(icons);
    expect(screen.getByText("Save")).toHaveClass("opacity-0");
  });

  it("looks different when busy and when disabled", () => {
    render(<><Button loading>One</Button><Button disabled>Two</Button></>);
    expect(screen.getByRole("button", { name: "One" })).not.toHaveClass("disabled:opacity-60");
    expect(screen.getByRole("button", { name: "Two" })).toHaveClass("disabled:opacity-60");
  });
});

describe("<Field>", () => {
  it("links the hint and the error, and keeps the control's own description", () => {
    const field = (error?: string) => (
      <Field label="Amount" htmlFor="amt" hint="In rupees." error={error}>
        <div>
          <span>₹</span>
          <input id="amt" className={inputClass} aria-describedby="more" />
        </div>
        <p id="more">Up to 500.</p>
      </Field>
    );
    const { rerender } = render(field());
    const input = screen.getByLabelText("Amount");
    expect(input).toHaveAccessibleDescription("Up to 500. In rupees.");
    expect(input).not.toHaveAttribute("aria-invalid");
    fireEvent.change(input, { target: { value: "9999" } });

    rerender(field("Enter 500 or less."));
    expect(input).toBeInTheDocument(); // the same element, so what was typed is kept
    expect(input).toHaveValue("9999");
    expect(input).toBeInvalid();
    expect(input).toHaveAccessibleDescription("Up to 500. Enter 500 or less. In rupees.");
  });

  it("moves focus to the first invalid field once the errors are shown", async () => {
    function Form() {
      const { formRef, focusInvalid } = useInvalidFocus();
      const [bad, setBad] = useState(false);
      return (
        <form ref={formRef} onSubmit={(e) => { e.preventDefault(); setBad(true); focusInvalid(); }}>
          <Field label="Name" htmlFor="n"><input id="n" /></Field>
          <Field label="Reason" htmlFor="r" error={bad ? "Give a reason." : null}><select id="r" /></Field>
          <Field label="Note" htmlFor="t" error={bad ? "Add a note." : null}><textarea id="t" /></Field>
          <Button type="submit">Send</Button>
        </form>
      );
    }
    render(<Form />);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(screen.getByLabelText("Reason")).toHaveFocus();
    // A second try with the same errors goes back there.
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(screen.getByLabelText("Reason")).toHaveFocus();
  });

  it("reports when nothing is invalid", () => {
    expect(focusFirstInvalid(document.body)).toBe(false);
    expect(focusFirstInvalid(null)).toBe(false);
  });
});

describe("<ErrorState>", () => {
  it("reads again once per press and is busy meanwhile", async () => {
    let finish = () => {};
    const onRetry = vi.fn(() => new Promise<void>((r) => (finish = r)));
    render(<ErrorState error={new Error("x")} onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("We couldn't load this.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(screen.getByRole("button", { name: "Trying again…" })).toBeDisabled();
    finish();
    expect(await screen.findByRole("button", { name: "Try again" })).toBeEnabled();
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});

describe("<ChartLegend>", () => {
  it("writes the words in the text colour and colours only the key", () => {
    render(<ChartLegend items={[{ label: "Refunds", color: "var(--viz-1)" }, { label: "Vouchers", color: "var(--viz-2)" }]} />);
    expect(screen.getByRole("list", { name: "Chart legend" })).toHaveClass("text-foreground", "flex-wrap");
    const item = screen.getByText("Refunds");
    expect(item).not.toHaveAttribute("style");
    expect(item.firstElementChild).toHaveAttribute("aria-hidden", "true");
  });
});

describe("<ScrollRegion>", () => {
  it("is a named keyboard stop only while there is something to scroll", () => {
    const wide = vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(100);
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(100);
    const { rerender } = render(<ScrollRegion label="Orders table"><p>Fits</p></ScrollRegion>);
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
    wide.mockReturnValue(400);
    rerender(<ScrollRegion label="Orders table"><p>Wide</p></ScrollRegion>);
    expect(screen.getByRole("region", { name: "Orders table" })).toHaveAttribute("tabindex", "0");
  });
});
