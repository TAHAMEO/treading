import { motion } from "motion/react";
import { CircleSlash } from "lucide-react";
import { DirectionIcon } from "../design/components";
import { EVIDENCE_STAGGER, time } from "../design/motion";
import { useUi } from "../lib/store";
import type { Groups, Instrument, Overview, Reading } from "../lib/types";

export function useInstrument(o: Overview): Instrument {
  const symbol = useUi((s) => s.symbol);
  return o.instruments.find((i) => i.symbol === symbol) ?? o.instruments[0]!;
}

const WORDS: [keyof Groups, string][] = [["up", "point up"], ["down", "point down"], ["none", "show no direction"], ["missing", "could not be checked"]];
/** Counts groups, not readings, so ten versions of one signal are not mistaken for ten signals. */
export function GroupSummary({ groups }: { groups: Groups }) {
  return (
    <ul className="small stack-2">
      {WORDS.filter(([k]) => groups[k].length > 0).map(([k, words]) => (
        <li key={k} className="row" style={{ alignItems: "baseline" }}><strong className="num">{groups[k].length}</strong><span>{words}: <span className="muted">{groups[k].join(", ")}</span></span></li>
      ))}
    </ul>
  );
}

export function EvidenceList({ readings }: { readings: Reading[] }) {
  const names = [...new Set(readings.map((r) => r.group))];
  let n = 0;
  return names.map((g) => (
    <section key={g} style={{ marginBottom: 16 }}>
      <h3 className="faint">{g}</h3>
      {readings.filter((r) => r.group === g).map((r) => {
        const ok = r.availability === "VERIFIED";
        return (
          <motion.div key={r.id} className={`evidence ${ok ? "" : "off"}`} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ ...time.quick, delay: n++ * EVIDENCE_STAGGER }}>
            {ok ? <DirectionIcon dir={r.direction} /> : <CircleSlash size={16} aria-label="Could not be checked" />}
            <span>{r.name}</span><span /><span className="txt">{r.text}</span>
          </motion.div>
        );
      })}
    </section>
  ));
}

export const TIMEFRAME_OPTIONS = [["1m", "1m"], ["5m", "5m"], ["15m", "15m"], ["1h", "1h"], ["4h", "4h"], ["1d", "1D"]] as const;
