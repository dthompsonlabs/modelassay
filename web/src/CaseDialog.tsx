import { useEffect, useRef } from "react";
import type { Case, Report, Result } from "./api";
import { seconds, shortModel } from "./format";

const pretty = (text: string) => {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
};

/** One task: what was asked, what was expected, and what each model really said. */
export function CaseDialog({ report, rows, item, onClose }: { report: Report; rows: Result[]; item: Case; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  const expected = item.check.type === "exact" ? item.check.accepted.join("\nor ") : JSON.stringify(item.check.expected, null, 2);

  return (
    <dialog ref={dialog} className="case" aria-labelledby="case-title" onClose={onClose} onClick={(event) => event.target === dialog.current && dialog.current.close()}>
      <div className="case-body">
        <div className="case-head">
          <div>
            <p className="muted">{report.dataset.suites.find((suite) => suite.id === item.suite)?.name}</p>
            <h2 id="case-title">{item.title}</h2>
          </div>
          <button type="button" onClick={() => dialog.current?.close()}>Close</button>
        </div>
        <div className="case-ask">
          <div>
            <h3>Message to the model</h3>
            <pre>{item.prompt}</pre>
            {item.system && <details><summary>Standing instructions</summary><pre>{item.system}</pre></details>}
          </div>
          <div>
            <h3>Right answer</h3>
            <pre>{expected}</pre>
          </div>
        </div>
        <h3>What each model said</h3>
        <ul className="answers">
          {rows.map((row) => {
            const mine = report.samples.filter((s) => s.case_id === item.id && s.model === row.model && s.connection === row.connection);
            const distinct = [...new Map(mine.map((sample) => [`${sample.outcome}${sample.reply}`, sample])).values()];
            return (
              <li key={`${row.connection}/${row.model}`}>
                <h4>{shortModel(row.model)}</h4>
                {distinct.length === 0 && <p className="muted">Not run yet.</p>}
                {distinct.map((sample) => {
                  const same = mine.filter((other) => other.reply === sample.reply && other.outcome === sample.outcome).length;
                  return (
                    <div key={sample.repeat} className="answer">
                      <p>
                        <span className={`status ${sample.outcome === "passed" ? "good" : "bad"}`}>{sample.outcome === "passed" ? "Passed" : "Did not pass"}</span>
                        <span className="muted">{same} of {mine.length} attempts, {seconds(sample.total_ms)}</span>
                      </p>
                      {sample.reply && <pre>{pretty(sample.reply)}</pre>}
                      {sample.outcome !== "passed" && <p className="reason">{sample.reason}</p>}
                    </div>
                  );
                })}
              </li>
            );
          })}
        </ul>
      </div>
    </dialog>
  );
}
