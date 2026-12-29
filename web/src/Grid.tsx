import type { CSSProperties, KeyboardEvent } from "react";
import { useMemo, useRef, useState } from "react";
import type { Case, Report, Result, Sample } from "./api";
import type { CellState } from "./format";
import { cellState, shortModel } from "./format";

const WORDS: Record<CellState, string> = {
  pass: "passed",
  mixed: "passed only some of the time",
  fail: "failed",
  none: "gave no answer",
  waiting: "not run yet",
};

export const keyOf = (item: { connection: string; model: string; case_id: string }) =>
  `${item.connection}\n${item.model}\n${item.case_id}`;

/** Every task and every model at once. One square is one task; failures stand out. */
export function Grid({ report, rows, onPick }: { report: Report; rows: Result[]; onPick: (picked: Case) => void }) {
  const groups = useMemo(() => {
    const map = new Map<string, Sample[]>();
    for (const sample of report.samples) {
      const key = keyOf(sample);
      const list = map.get(key);
      if (list) list.push(sample);
      else map.set(key, [sample]);
    }
    return map;
  }, [report.samples]);
  const [at, setAt] = useState("0-0-0");
  const box = useRef<HTMLDivElement>(null);

  function move(event: KeyboardEvent) {
    const buttons = [...(box.current?.querySelectorAll<HTMLButtonElement>("button.cell") ?? [])];
    const here = (event.target as HTMLElement).dataset.at ?? at;
    const index = buttons.findIndex((button) => button.dataset.at === here);
    const [suite = 0, model = 0, place = 0] = here.split("-").map(Number);
    const beside = (step: number) =>
      buttons.findLast((button) => {
        const [s, m, p] = (button.dataset.at ?? "").split("-").map(Number);
        return s === suite + step && m === model && (p ?? 0) <= place;
      });
    const targets: Record<string, HTMLButtonElement | undefined> = {
      ArrowRight: buttons[index + 1],
      ArrowLeft: buttons[index - 1],
      ArrowDown: beside(1),
      ArrowUp: beside(-1),
    };
    if (!(event.key in targets)) return;
    event.preventDefault();
    targets[event.key]?.focus();
  }

  return (
    <div
      className="grid"
      ref={box}
      onKeyDown={move}
      role="group"
      aria-label="Every task by model. Use the arrow keys to move between squares."
      style={{ "--models": rows.length } as CSSProperties}
    >
      <div className="grid-head" aria-hidden="true">
        <span />
        {rows.map((result) => <b key={`${result.connection}/${result.model}`}>{shortModel(result.model)}</b>)}
      </div>
      {report.dataset.suites.map((suite, suiteIndex) => (
        <section key={suite.id} className="grid-suite">
          <div className="grid-name">
            <h3>{suite.name}</h3>
            <p className="muted">{suite.description}</p>
          </div>
          {rows.map((result, modelIndex) => {
            const summary = result.suites[suite.id];
            return (
              <div className="grid-model" key={`${result.connection}/${result.model}`}>
                <span className="grid-label">{shortModel(result.model)}</span>
                <span className="grid-score">{summary ? `${summary.passed} of ${summary.total}` : ""}</span>
                <div className="cells">
                  {report.dataset.cases.filter((item) => item.suite === suite.id).map((item, place) => {
                    const state = cellState(groups.get(keyOf({ ...result, case_id: item.id })) ?? []);
                    const spot = `${suiteIndex}-${modelIndex}-${place}`;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        className={`cell ${state}`}
                        data-at={spot}
                        tabIndex={at === spot ? 0 : -1}
                        title={item.title}
                        aria-label={`${item.title}: ${shortModel(result.model)} ${WORDS[state]}`}
                        onFocus={() => setAt(spot)}
                        onClick={() => onPick(item)}
                      />
                    );
                  })}
                </div>
              </div>
            );
          })}
        </section>
      ))}
    </div>
  );
}

export function GridKey() {
  return (
    <ul className="key" aria-label="What the squares mean">
      <li><i className="cell pass" />Passed</li>
      <li><i className="cell mixed" />Passed some attempts</li>
      <li><i className="cell fail" />Wrong</li>
      <li><i className="cell none" />No answer</li>
    </ul>
  );
}
