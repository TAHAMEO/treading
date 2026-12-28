import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useUi } from "../lib/store";
import { Drawer, LiveNumber, Panel, Result, StatusChip, ToastCard } from "./components";

afterEach(() => { cleanup(); vi.useRealTimers(); });

it("a result carries a sign as well as a colour, and rounds to neutral", () => {
  const { container, rerender } = render(<Result value="-3.456" />);
  expect(container.textContent).toBe("\u22123.46");
  expect(container.querySelector(".down")).toBeTruthy();
  rerender(<Result value={-0.001} />);
  expect(container.querySelector(".down,.up")).toBeNull();
});

it("a live number changes at once and tints up or down", () => {
  const { container, rerender } = render(<LiveNumber value={1} text="1" />);
  rerender(<LiveNumber value={2} text="2" />);
  expect(container.textContent).toBe("2");
  expect(container.querySelector(".flash-up")).toBeTruthy();
  rerender(<LiveNumber value={1} text="1" />);
  expect(container.querySelector(".flash-down")).toBeTruthy();
});

it("problems stay until closed, other messages leave by themselves", () => {
  vi.useFakeTimers();
  const bad = vi.fn();
  const ok = vi.fn();
  render(<><ToastCard kind="bad" text="Problem" onClose={bad} /><ToastCard kind="ok" text="Saved" onClose={ok} /></>);
  act(() => { vi.advanceTimersByTime(60_000); });
  expect(ok).toHaveBeenCalledTimes(1);
  expect(bad).not.toHaveBeenCalled();
});

it("a toast's countdown is not restarted by new prices arriving", () => {
  vi.useFakeTimers();
  const close = vi.fn();
  const { rerender } = render(<ToastCard kind="ok" text="Saved" onClose={() => { close(); }} />);
  for (let i = 0; i < 7; i++) { act(() => { vi.advanceTimersByTime(1000); }); rerender(<ToastCard kind="ok" text="Saved" onClose={() => { close(); }} />); }
  expect(close).toHaveBeenCalled();
});

it("help opens from a button and missing data is named", () => {
  render(<Panel title="Prices" help="chart"><StatusChip status="NOT_CONNECTED" /></Panel>);
  expect(screen.getByText("Not connected")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "What is this?" }));
  expect(screen.getByText(/Each candle shows/)).toBeTruthy();
});

it("Escape closes the drawer and focus returns", () => {
  const close = vi.fn();
  render(<button>before</button>);
  screen.getByText("before").focus();
  const { rerender } = render(<Drawer open title="Evidence" onClose={close}><button>inside</button></Drawer>);
  expect(document.activeElement?.getAttribute("aria-label")).toBe("Close");
  fireEvent.keyDown(window, { key: "Escape" });
  expect(close).toHaveBeenCalled();
  rerender(<Drawer open={false} title="Evidence" onClose={close}><button>inside</button></Drawer>);
  expect(document.activeElement?.textContent).toBe("before");
});

it("shows at most three toasts and never the same one twice", () => {
  const { toast } = useUi.getState();
  for (const id of ["a", "b", "b", "c", "d"]) toast("ok", id, id);
  expect(useUi.getState().toasts.map((t) => t.id)).toEqual(["b", "c", "d"]);
});
