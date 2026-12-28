import { useState } from "react";
import { CheckRow, Chip, DirectionIcon, Empty, Field, LiveNumber, Note, Panel, Result, Segmented, Skeleton, Stat, StatusChip, Switch, Unavailable } from "../design/components";
import type { Status } from "../lib/types";

const ALL: Status[] = ["VERIFIED", "COLLECTING", "STALE", "INVALID", "NOT_CONNECTED", "NOT_SUPPORTED_FOR_INSTRUMENT"];
export function Gallery() {
  const [seg, setSeg] = useState<"a" | "b">("a");
  const [on, setOn] = useState(true);
  const [n, setN] = useState(3600.5);
  return (
    <div className="page"><header><h1>Component gallery</h1></header>
      <div className="cols two">
        <Panel title="Status" help="health"><div className="row wrap">{ALL.map((s) => <StatusChip key={s} status={s} />)}<Chip tone="lab">Not proven</Chip></div></Panel>
        <Panel title="Controls"><div className="row wrap"><button className="btn solid">Main</button><button className="btn">Normal</button><button className="btn danger">Danger</button><button className="btn" disabled>Off</button><Segmented label="Choice" value={seg} onChange={setSeg} options={[["a", "One"], ["b", "Two"]] as const} /><Switch on={on} onChange={setOn} label="Example" /></div><div style={{ marginTop: 16 }}><Field label="Field" hint="A hint"><input defaultValue="100" /></Field></div></Panel>
        <Panel title="Numbers"><dl className="stats"><Stat label="Live"><LiveNumber value={n} text={n.toFixed(2)} /></Stat><Stat label="Gain"><Result value={12.5} /></Stat><Stat label="Loss"><Result value={-12.5} /></Stat><Stat label="Unknown"><Result value={null} /></Stat></dl><button className="btn sm" style={{ marginTop: 12 }} onClick={() => setN(n + (Math.random() - 0.5))}>Change</button></Panel>
        <Panel title="Directions and checks"><div className="row"><DirectionIcon dir="up" /><DirectionIcon dir="down" /><DirectionIcon dir="none" /></div><CheckRow ok>Passed</CheckRow><CheckRow ok={false}>Did not pass</CheckRow></Panel>
        <Panel title="No data"><Unavailable status="NOT_CONNECTED" text="The source has not answered." /></Panel><Panel title="Empty"><Empty>Nothing here yet.</Empty></Panel>
        <Panel title="Loading"><Skeleton height={90} /></Panel><Panel title="Notes"><div className="stack-2"><Note>Information</Note><Note tone="warn">Warning</Note><Note tone="bad">Problem</Note></div></Panel>
      </div>
    </div>
  );
}
