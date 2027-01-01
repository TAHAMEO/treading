import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import type { AppHealth, Challenge, ChartData, Connections, Diagnostics, Evidence, Expect, Flow, ForecastRecord, Frames, HeatRow, IndicatorLines, Indicators, LargeTraders, Live, Models, News, Overview, OwnTrades, Paper, Plan, PlanFit, Prediction, Records, Report, Research, Risk, Setups, Study, Timeframe, Today, TradeRow } from "./types";
import { useUi } from "./store";

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(`/api/${path}`);
  if (!r.ok) throw new Error(`The app answered with an error (${r.status}).`);
  return (await r.json()) as T;
}

function useApi<T>(path: string, every: number, enabled = true) {
  return useQuery({ queryKey: [path], queryFn: () => get<T>(path), refetchInterval: every, enabled, placeholderData: (old) => old });
}

export const useOverview = () => useApi<Overview>("overview", 1500);
export const useSetups = () => useApi<Setups>("setups", 2000);
export const usePaper = (l: "PAPER" | "PRACTICE") => useApi<Paper>(`paper/${l}`, 1500);
export const useRecords = () => useApi<Records>("records", 5000);
export const useResearch = () => useApi<Research>("research", 2000);
/** A finished test never changes, so it is fetched once. */
export const useStudy = (id: number | undefined) => useQuery({ queryKey: ["study", id], queryFn: () => get<Study>(`study/${String(id)}`), enabled: id !== undefined, staleTime: Infinity, placeholderData: (old) => old });
export const useLargeTraders = (on: boolean) => useApi<LargeTraders>("large-traders", 60000, on);
export const useNews = () => useApi<News>("news", 10000);
export const useRisk = (l: "PAPER" | "PRACTICE") => useApi<Risk>(`risk/${l}`, 2000);
export const useConnections = () => useApi<Connections>("connections", 3000);
export const useOwnTrades = () => useApi<OwnTrades>("journal", 15000);
export const useToday = () => useApi<Today>("today", 2000);
export const useForecasts = (s: string) => useExact<ForecastRecord>(`forecasts/${s}`, 15000, (d) => d.symbol === s);
export const useModels = () => useApi<Models>("models", 15000);
export const useChallenge = () => useApi<Challenge>("challenge", 2000);
export const useHealth = () => useApi<AppHealth>("health", 5000);
/** A report is made when it is asked for, and made again every minute while it is open. */
export const useReport = (ledger: string, kind: string, range: string, on: boolean) => useQuery({ queryKey: ["report", ledger, kind, range], queryFn: () => get<Report>(`report/${ledger}/${kind}${range}`), refetchInterval: 60_000, enabled: on });
export const useReplay = (s: string, t: Timeframe, until: number | null) => useQuery({ queryKey: ["replay", s, t, until], queryFn: () => get<ChartData & { ideas: PlanFit[] }>(`replay/${s}/${t}?until=${String(until)}`), enabled: until !== null, staleTime: Infinity, gcTime: 30_000, placeholderData: (old) => old });
export const useDiagnostics = () => useApi<Diagnostics>("diagnostics", 2000);

/** Charts are never shown for the wrong market while a new one loads. */
function useExact<T extends { symbol?: string }>(path: string, every: number, match: (d: T) => boolean) {
  const q = useApi<T>(path, every);
  return { ...q, data: q.data && match(q.data) ? q.data : undefined };
}
export const useChart = (s: string, t: Timeframe) => useExact<ChartData>(`chart/${s}/${t}`, 2000, (d) => d.symbol === s && d.timeframe === t);
export const useEvidence = (s: string, t: Timeframe) => useExact<Evidence>(`evidence/${s}/${t}`, 2000, (d) => d.symbol === s && d.timeframe === t);
export const usePlan = (s: string, t: Timeframe) => useExact<Plan>(`plan/${s}/${t}`, 3000, (d) => d.symbol === s && d.timeframe === t);
export const usePrediction = (s: string) => useExact<Prediction>(`prediction/${s}`, 5000, (d) => d.symbol === s);
export const useFrames = (s: string) => useExact<Frames>(`frames/${s}`, 4000, (d) => d.symbol === s);
export const useIndicators = (s: string, t: Timeframe) => useExact<Indicators>(`indicators/${s}/${t}`, 4000, (d) => d.symbol === s && d.timeframe === t);
/** Asked for only while an indicator is shown on the chart. */
export function useIndicatorLines(s: string, t: Timeframe, id: string | null) {
  const { data: d } = useApi<IndicatorLines>(`indicator-lines/${s}/${t}/${id ?? ""}`, 4000, id !== null);
  return id !== null && d?.symbol === s && d.timeframe === t && d.id === id ? d : undefined;
}
/** Drawn from results that never change while the app runs. */
export const useExpect = (idea: string, risk: string) => useQuery({ queryKey: ["expect", idea, risk], queryFn: () => get<Expect>(`expect/${idea}?risk_pct=${risk}`), staleTime: Infinity, placeholderData: (old) => old });
export function useFlow(s: string, t: "1m" | "5m" | "15m") {
  return useQuery({ queryKey: ["flow", s, t], queryFn: () => get<Flow>(`flow/${s}/${t}`), refetchInterval: 1500 });
}

type Answer = { ok: boolean; error?: string } & Record<string, unknown>;
const JSON_HEADERS: Record<string, string> = { "Content-Type": "application/json", "X-MarketMind": "1" };

/** A file goes as it is, everything else as JSON. */
export async function post(path: string, body: unknown, extra: Record<string, string> = {}): Promise<Answer> {
  try {
    const file = body instanceof File;
    const r = await fetch(`/api/${path}`, { method: "POST", headers: { ...(file ? { "X-MarketMind": "1" } : JSON_HEADERS), ...extra }, body: file ? body : JSON.stringify(body) });
    if (!r.ok) return { ok: false, error: r.status === 422 ? "Some of the values are not valid." : `The app answered with an error (${r.status}).` };
    return (await r.json()) as Answer;
  } catch {
    return { ok: false, error: "MarketMind is not answering. Check that its window is still open." };
  }
}

/** Sends one change. The button that sent it stays disabled until the answer comes back. */
export function useCommand() {
  const client = useQueryClient();
  const toast = useUi((s) => s.toast);
  const [busy, setBusy] = useState(false);
  const send = useCallback(
    async (type: string, payload: object = {}, done?: string): Promise<Answer> => {
      setBusy(true);
      const answer = await post("commands", { id: crypto.randomUUID(), type, payload });
      setBusy(false);
      if (!answer.ok) toast("bad", answer.error ?? "That did not work.");
      else if (done) toast("ok", done);
      await client.invalidateQueries();
      return answer;
    },
    [client, toast],
  );
  return { send, busy };
}

const MAX_TAPE = 60;
const MAX_HEAT = 600;
export interface LiveView { live: Live | null; tape: TradeRow[]; heat: HeatRow[]; online: boolean }

/** Live prices for one market. When the connection drops, old numbers are cleared, not left looking fresh. */
export function useLive(symbol: string): LiveView {
  const [view, setView] = useState<LiveView & { symbol: string }>({ symbol, live: null, tape: [], heat: [], online: false });
  useEffect(() => {
    let stop = false;
    let socket: WebSocket | null = null;
    let timer = 0;
    let past: HeatRow[] = [];
    const blank = () => setView({ symbol, live: null, tape: [], heat: [], online: false });
    const open = () => {
      get<{ columns: HeatRow[] }>(`heat/${symbol}`).then((h) => (past = h.columns), () => (past = []));
      socket = new WebSocket(`ws://${location.host}/ws/${symbol}`);
      socket.onmessage = (m) => {
        const live = JSON.parse(m.data as string) as Live;
        setView((v) => {
          const same = v.symbol === symbol && v.online;
          const known = same && v.heat.length > 1 ? v.heat : past;
          const last = live.heat[0];
          const heat = last && (known.at(-1)?.[0] ?? 0) < last[0] ? [...known, last].slice(-MAX_HEAT) : known;
          const tape = [...live.trades].reverse().concat(same ? v.tape : []).slice(0, MAX_TAPE);
          return { symbol, live, tape, heat, online: true };
        });
      };
      socket.onclose = () => {
        if (stop) return;
        blank();
        timer = window.setTimeout(open, 1500);
      };
    };
    blank();
    open();
    return () => {
      stop = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [symbol]);
  return view.symbol === symbol ? view : { live: null, tape: [], heat: [], online: false };
}
