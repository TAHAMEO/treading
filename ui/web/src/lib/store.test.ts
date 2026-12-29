import { beforeEach, expect, it } from "vitest";
import { useUi } from "./store";

const first = useUi.getState();
beforeEach(() => {
  location.hash = "";
  useUi.setState(first, true);
});
const ui = () => useUi.getState();

it("starts on Home with the practice account and the simple view", () => {
  expect([ui().screen, ui().symbol, ui().timeframe, ui().theme, ui().account]).toEqual(["home", "XAU-PERP", "15m", "dark", "PRACTICE"]);
  expect([ui().motion, ui().expert, ui().welcomed, ui().palette, ui().drawer, ui().solid]).toEqual([true, false, false, false, false, false]);
  expect(Object.entries(ui().overlays).filter(([, on]) => on).map(([k]) => k)).toEqual(["bands", "structure"]);
});

it("moves between screens, closes what was open, and follows the back button", () => {
  ui().set({ palette: true, drawer: true });
  const before = history.length;
  ui().go("flow");
  expect([ui().screen, location.hash, ui().palette, ui().drawer]).toEqual(["flow", "#flow", false, false]);
  ui().go("flow");
  expect(history.length).toBe(before + 1);
  ui().set({ palette: true, drawer: true });
  history.replaceState(null, "", "#records");
  window.dispatchEvent(new PopStateEvent("popstate"));
  expect([ui().screen, ui().palette, ui().drawer]).toEqual(["records", false, false]);
  history.replaceState(null, "", "#no-such-screen");
  window.dispatchEvent(new PopStateEvent("popstate"));
  expect(ui().screen).toBe("home");
});

it("switches one chart line without touching the others", () => {
  ui().toggle("zones");
  expect(ui().overlays).toEqual({ ...first.overlays, zones: true });
  ui().toggle("zones");
  expect(ui().overlays).toEqual(first.overlays);
});

it("keeps the three newest messages and never shows one twice", () => {
  for (const id of ["a", "b", "c", "d"]) ui().toast("info", `text ${id}`, id);
  ui().toast("info", "again", "d");
  expect(ui().toasts).toEqual(["b", "c", "d"].map((id) => ({ id, kind: "info", text: `text ${id}` })));
  ui().dismiss("c");
  expect(ui().toasts.map((t) => t.id)).toEqual(["b", "d"]);
});

it("remembers choices but not what was open", () => {
  ui().set({ theme: "light", expert: true, drawer: true });
  const saved = JSON.parse(localStorage.getItem("marketmind") ?? "{}") as { state: Record<string, unknown> };
  expect(saved.state).toMatchObject({ theme: "light", expert: true, symbol: "XAU-PERP" });
  expect(Object.keys(saved.state).sort()).toEqual(["account", "expert", "motion", "overlays", "symbol", "theme", "timeframe", "welcomed"]);
});
