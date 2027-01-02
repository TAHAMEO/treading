import { AnimatePresence, motion } from "motion/react";
import { Activity, AlertTriangle, ArrowDown, ArrowUp, Check, CircleDashed, CircleHelp, CircleSlash, Clock, Minus, Plug, X } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { HELP, type HelpId } from "../lib/help";
import { DASH, signed } from "../lib/format";
import type { Dir, Status } from "../lib/types";
import { SLIDE, spring, time } from "./motion";

const ICON = 16;

export function Panel({ title, help, actions, children, flush, label }: { title: ReactNode; help?: HelpId; actions?: ReactNode; children: ReactNode; flush?: boolean; label?: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <section className="panel" aria-label={label ?? (typeof title === "string" ? title : undefined)}>
      <div className="head">
        <h2>{title}</h2>
        {help && (
          <button className="icon-btn" aria-label="What is this?" title="What is this?" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
            <CircleHelp size={ICON} />
          </button>
        )}
        <div className="grow" />
        {actions}
      </div>
      {help && open && <p id={id} className="help-text">{HELP[help]}</p>}
      <div className={flush ? "body flush" : "body"}>{children}</div>
    </section>
  );
}

const STATUS: Record<Status, { word: string; tone: string; icon: typeof Check }> = {
  VERIFIED: { word: "Live", tone: "ok", icon: Check },
  COLLECTING: { word: "Collecting", tone: "info", icon: CircleDashed },
  STALE: { word: "Out of date", tone: "warn", icon: Clock },
  INVALID: { word: "Problem", tone: "bad", icon: AlertTriangle },
  NOT_CONNECTED: { word: "Not connected", tone: "", icon: Plug },
  NOT_SUPPORTED_FOR_INSTRUMENT: { word: "Not available", tone: "", icon: CircleSlash },
};

export function StatusChip({ status, text }: { status: Status; text?: string }) {
  const s = STATUS[status];
  const Icon = s.icon;
  return <span className={`chip ${s.tone}`} title={text}><Icon size={12} />{s.word}</span>;
}

export function Chip({ tone = "", children, title }: { tone?: "ok" | "warn" | "bad" | "info" | "lab" | ""; children: ReactNode; title?: string }) {
  return <span className={`chip ${tone}`} title={title}>{children}</span>;
}

/** Shown instead of a chart when the data does not exist or cannot be trusted. */
export function Unavailable({ status, text, children }: { status: Status; text: string; children?: ReactNode }) {
  return <div className="empty"><StatusChip status={status} /><p>{text}</p>{children}</div>;
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <motion.div className="empty" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={time.standard}>
      <svg className="art" width="104" height="48" viewBox="0 0 104 48" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
        <path d="M2 40h100" opacity=".5" /><path d="M16 30V14M16 18h-4v8h8v-8zM36 36V20M32 24h8v8h-8zM56 28V8M52 13h8v10h-8z" />
        <path d="M76 26V10M72 14h8v8h-8z" strokeDasharray="2 3" /><path d="M94 20V8M90 10h8v7h-8z" strokeDasharray="1 4" opacity=".6" />
      </svg>
      <div>{children}</div>{action}
    </motion.div>
  );
}

export function Skeleton({ height, children }: { height: number; children?: ReactNode }) {
  return <div className="skeleton" style={{ height }} role="status">{children ?? "Loading"}</div>;
}

/** A live number. It changes at once; only a short background tint marks the change. */
export function LiveNumber({ value, text, className = "" }: { value: number | null; text: string; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const last = useRef(value);
  useEffect(() => {
    const before = last.current;
    last.current = value;
    const el = ref.current;
    if (!el || before === null || value === null || before === value) return;
    el.classList.remove("flash-up", "flash-down");
    el.getBoundingClientRect(); // restarts the tint
    el.classList.add(value > before ? "flash-up" : "flash-down");
  }, [value]);
  return <span ref={ref} className={`num ${className}`}>{text}</span>;
}

/** Profit or loss with a sign and a colour, so colour is never the only clue. */
export function Result({ value, places = 2, text }: { value: string | number | null | undefined; places?: number; text?: string }) {
  const shown = text ?? signed(value, places);
  // The colour follows what is shown, so a result that rounds to zero stays neutral.
  return <span className={`num ${shown.startsWith("+") ? "up" : shown.startsWith("\u2212") ? "down" : ""}`}>{shown}</span>;
}

export function DirectionIcon({ dir }: { dir: Dir }) {
  if (dir === "up") return <ArrowUp size={ICON} className="up" aria-label="Points up" />;
  if (dir === "down") return <ArrowDown size={ICON} className="down" aria-label="Points down" />;
  return <Minus size={ICON} className="faint" aria-label="No direction" />;
}

export function Stat({ label, children, title }: { label: string; children: ReactNode; title?: string }) {
  return <div className="stat" title={title}><dt>{label}</dt><dd>{children ?? DASH}</dd></div>;
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: readonly (readonly [T, string])[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([v, text]) => <button key={v} aria-pressed={v === value} onClick={() => onChange(v)}>{text}</button>)}
    </div>
  );
}

export function Switch({ on, onChange, label, disabled }: { on: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return <button className="switch" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)}><i /></button>;
}

export function Setting({ title, children, control }: { title: string; children?: ReactNode; control: ReactNode }) {
  return <div className="setting"><div><h3>{title}</h3>{children && <p className="small muted">{children}</p>}</div>{control}</div>;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}{hint && <span className="hint">{hint}</span>}</label>;
}

export function Note({ tone = "", children }: { tone?: "warn" | "bad" | ""; children: ReactNode }) {
  return <div className={`note ${tone}`} role="note">{tone ? <AlertTriangle size={ICON} /> : <Activity size={ICON} />}<div>{children}</div></div>;
}

export function CheckRow({ ok, children }: { ok: boolean; children: ReactNode }) {
  return <div className="check">{ok ? <Check size={ICON} color="var(--ok)" aria-label="Yes" /> : <X size={ICON} color="var(--bad)" aria-label="No" />}<div>{children}</div></div>;
}

/** Keeps keyboard focus inside an open window and gives it back afterwards. */
function useTrap(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  const closing = useRef(close);
  useEffect(() => { closing.current = close; });
  useEffect(() => {
    if (!open) return;
    const before = document.activeElement as HTMLElement | null;
    const items = () => [...(ref.current?.querySelectorAll<HTMLElement>("button:not(:disabled),input,select,textarea,a[href],[tabindex='0']") ?? [])];
    if (!ref.current?.contains(document.activeElement)) (items()[0] ?? ref.current)?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") closing.current();
      if (e.key !== "Tab") return;
      const all = items();
      const edge = e.shiftKey ? all[0] : all.at(-1);
      if (document.activeElement === edge || !ref.current?.contains(document.activeElement)) {
        e.preventDefault();
        (e.shiftKey ? all.at(-1) : all[0])?.focus();
      }
    };
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("keydown", key); before?.focus(); };
  }, [open]);
  return ref;
}

export function Drawer({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const ref = useTrap(open, onClose);
  return (
    <AnimatePresence>
      {open && (
        <motion.div ref={ref} key="drawer" role="dialog" aria-label={title} tabIndex={-1} className="drawer glass" initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%", transition: time.exit }} transition={spring.gentle}>
          <header><h2>{title}</h2><button className="icon-btn" aria-label="Close" onClick={onClose}><X size={ICON} /></button></header>
          <div className="scroll">{children}</div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Modal({ open, onClose, label, children, className = "" }: { open: boolean; onClose: () => void; label: string; children: ReactNode; className?: string }) {
  const ref = useTrap(open, onClose);
  return (
    <AnimatePresence>
      {open && <motion.div key="scrim" className="scrim" onClick={onClose} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: time.exit }} transition={time.quick} />}
      {open && (
        <motion.div key="modal" ref={ref} role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} className={`modal glass ${className}`} initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, transition: time.exit }} transition={spring.snappy}>
          {children}
        </motion.div>
      )}
    </AnimatePresence>
  );
}

const TOAST_MS = 6000;
export function ToastCard({ kind, text, onClose }: { kind: string; text: string; onClose: () => void }) {
  const closing = useRef(onClose);
  useEffect(() => { closing.current = onClose; });
  useEffect(() => {
    // Problems and price alerts stay until they are closed.
    if (kind === "bad" || kind === "alert") return;
    const t = setTimeout(() => closing.current(), TOAST_MS);
    return () => clearTimeout(t);
  }, [kind]);
  const Icon = kind === "ok" ? Check : kind === "info" ? Activity : AlertTriangle;
  const color = kind === "ok" ? "var(--ok)" : kind === "bad" ? "var(--bad)" : kind === "alert" ? "var(--warn)" : "var(--info)";
  return (
    <motion.div layout="position" className="toast glass" role={kind === "bad" ? "alert" : "status"} initial={{ opacity: 0, x: SLIDE }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, transition: time.exit }} transition={spring.snappy}>
      <Icon size={ICON} color={color} style={{ flex: "none", marginTop: 2 }} /><div className="grow">{text}</div>
      <button className="icon-btn" aria-label="Dismiss" onClick={onClose}><X size={14} /></button>
    </motion.div>
  );
}

/** A table that may be wider than the screen. Only then can the keyboard reach it, to scroll sideways. */
export function Wide({ children }: { children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [wide, setWide] = useState(false);
  useEffect(() => {
    const el = box.current!;
    const watch = new ResizeObserver(() => setWide(el.scrollWidth > el.clientWidth));
    watch.observe(el);
    if (el.firstElementChild) watch.observe(el.firstElementChild);
    return () => watch.disconnect();
  }, []);
  return <div ref={box} className="table-wrap" tabIndex={wide ? 0 : undefined}>{children}</div>;
}
