import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Timeframe } from "./types";

export type Screen = "home" | "chart" | "flow" | "setups" | "paper" | "research" | "records" | "settings" | "gallery";
const SCREENS: Screen[] = ["home", "chart", "flow", "setups", "paper", "research", "records", "settings", "gallery"];
export type OverlayName = "bands" | "averages" | "structure" | "zones" | "value" | "keltner" | "donchian";
export interface Toast { id: string; kind: string; text: string }

interface Ui {
  screen: Screen; symbol: string; timeframe: Timeframe; theme: "dark" | "light"; motion: boolean; expert: boolean; welcomed: boolean; account: "PAPER" | "PRACTICE";
  overlays: Record<OverlayName, boolean>; palette: boolean; drawer: boolean; toasts: Toast[]; solid: boolean;
  go: (s: Screen) => void; set: (x: Partial<Ui>) => void; toggle: (o: OverlayName) => void; toast: (kind: string, text: string, id?: string) => void; dismiss: (id: string) => void;
}

const fromHash = (): Screen => {
  const h = location.hash.slice(1) as Screen;
  return SCREENS.includes(h) ? h : "home";
};

export const useUi = create<Ui>()(
  persist(
    (set) => ({
      screen: fromHash(), symbol: "XAU-PERP", timeframe: "15m", theme: "dark", motion: true, expert: false, welcomed: false, account: "PRACTICE",
      overlays: { bands: true, averages: false, structure: true, zones: false, value: false, keltner: false, donchian: false },
      palette: false, drawer: false, toasts: [], solid: false,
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
      partialize: ({ symbol, timeframe, theme, motion, expert, welcomed, account, overlays }) => ({ symbol, timeframe, theme, motion, expert, welcomed, account, overlays }),
    },
  ),
);

window.addEventListener("popstate", () => useUi.setState({ screen: fromHash(), drawer: false, palette: false }));
