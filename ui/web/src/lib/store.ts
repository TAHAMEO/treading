import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Language } from "../words/say";
import type { Zone } from "./format";
import type { Answered, Timeframe } from "./types";

export type Screen = "home" | "chart" | "news" | "prediction" | "indicators" | "flow" | "setups" | "paper" | "risk" | "trades" | "research" | "records" | "connections" | "settings" | "gallery" | "challenge" | "ask" | "reports" | "health";
const SCREENS: Screen[] = ["home", "chart", "news", "prediction", "indicators", "flow", "setups", "paper", "risk", "trades", "research", "records", "connections", "settings", "gallery", "challenge", "ask", "reports", "health"];
export type OverlayName = "bands" | "averages" | "structure" | "zones" | "value" | "keltner" | "donchian" | "plan" | "past" | "forecast";
export type Accent = "iris" | "teal" | "rose" | "gold";
export const ACCENTS: [Accent, string][] = [["iris", "Iris"], ["teal", "Teal"], ["rose", "Rose"], ["gold", "Gold"]];
export interface Toast { id: string; kind: string; text: string }

const OVERLAYS: Record<OverlayName, boolean> = { plan: true, past: true, forecast: true, bands: false, averages: false, structure: false, zones: false, value: false, keltner: false, donchian: false };

interface Ui {
  screen: Screen; symbol: string; timeframe: Timeframe; theme: "dark" | "light"; motion: boolean; expert: boolean; welcomed: boolean; account: "PAPER" | "PRACTICE"; idea: string; indicator: string; indicatorOn: boolean; accent: Accent; zone: Zone; language: Language;
  overlays: Record<OverlayName, boolean>; palette: boolean; drawer: boolean; toasts: Toast[]; solid: boolean; asked: Answered[];
  go: (s: Screen) => void; set: (x: Partial<Ui>) => void; toggle: (o: OverlayName) => void; toast: (kind: string, text: string, id?: string) => void; dismiss: (id: string) => void;
}

const fromHash = (): Screen => {
  const h = location.hash.slice(1) as Screen;
  return SCREENS.includes(h) ? h : "home";
};

export const useUi = create<Ui>()(
  persist(
    (set) => ({
      screen: fromHash(), symbol: "XAU-PERP", timeframe: "4h", theme: "dark", motion: true, expert: false, welcomed: false, account: "PRACTICE", idea: "smart_breakout", indicator: "channel55", indicatorOn: false, accent: "iris", zone: "PKT", language: "en",
      overlays: OVERLAYS,
      palette: false, drawer: false, toasts: [], solid: false, asked: [],
      go: (screen) => {
        if (location.hash !== `#${screen}`) history.pushState(null, "", `#${screen}`);
        set({ screen, palette: false, drawer: false });
      },
      set: (x) => set(x),
      toggle: (o) => set((s) => ({ overlays: { ...s.overlays, [o]: !s.overlays[o] } })),
      toast: (kind, text, id = crypto.randomUUID()) =>
        set((s) => (s.toasts.some((t) => t.id === id) ? s : { toasts: [...s.toasts, { id, kind, text }].slice(-3) })),
      dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
    }),
    {
      name: "marketmind",
      version: 4,
      // Version 2 of the chart leads with the trade zones, version 3 with the scored idea, version 4 adds the forecast. Everything else the owner chose stays.
      migrate: (old, version) => ({ ...(old as Ui), ...(version < 3 ? { idea: "smart_breakout" } : {}), overlays: version < 2 ? OVERLAYS : { ...OVERLAYS, ...(old as Ui).overlays } }),
      partialize: ({ symbol, timeframe, theme, motion, expert, welcomed, account, overlays, idea, indicator, indicatorOn, accent, zone, language }) => ({ symbol, timeframe, theme, motion, expert, welcomed, account, overlays, idea, indicator, indicatorOn, accent, zone, language }),
    },
  ),
);

window.addEventListener("popstate", () => useUi.setState({ screen: fromHash(), drawer: false, palette: false }));
