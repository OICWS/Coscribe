import { chat } from "../../lib/chatCopy";
import { useState } from "react";
import { list, object, word, type Settings } from "./interactiveData";
import { Checkbox } from "../Checkbox";

type ListItem = { label: string; detail: string; time: string; status: string };

export function readListItems(settings: Settings): ListItem[] | null {
  const items = list(settings.items, 24).flatMap((item) => {
    const value = object(item);
    const label = word(value?.label);
    return label ? [{ label, detail: word(value?.detail), time: word(value?.time, 50), status: word(value?.status, 50) }] : [];
  });
  return items.length ? items : null;
}

export function StepList({ kind, items }: { kind: string; items: ListItem[] }) {
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  const [current, setCurrent] = useState<number | null>(null);
  const active = current === null ? null : items[current];
  return <div className="visual-stack">
    {active && current !== null ? (
      <div className="visual-stack">
        <p className="visual-note">{chat("currentStep", { step: current + 1, total: items.length })}</p>
        <h4 className="visual-question">{active.label}</h4>
        {active.detail && <p>{active.detail}</p>}
        <div className="visual-actions">
          <button type="button" disabled={current === 0} onClick={() => setCurrent(current - 1)}>{chat("back")}</button>
          <button type="button" disabled={current + 1 === items.length} onClick={() => setCurrent(current + 1)}>{chat("next")}</button>
          <button type="button" onClick={() => setCurrent(null)}>{chat("allSteps")}</button>
        </div>
      </div>
    ) : <>
      <ol className={`visual-steps${kind === "timeline" ? " visual-timeline" : ""}`}>{items.map((item, i) => (
        <li key={i}>
          {kind === "checklist" ? <label><Checkbox checked={!!checked[i]}
            onChange={(on) => setChecked({ ...checked, [i]: on })} />{item.label}</label>
            : <strong>{item.time && `${item.time} · `}{item.label}</strong>}
          {item.status && <span className="visual-step-status">{item.status}</span>}
          {item.detail && <p>{item.detail}</p>}
        </li>
      ))}</ol>
      {kind === "steps" && <div className="visual-actions">
        <button type="button" onClick={() => setCurrent(0)}>{chat("oneStep")}</button>
      </div>}
    </>}
  </div>;
}
