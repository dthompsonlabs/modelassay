import type { Result, Sample } from "./api";
import { seconds, shortModel } from "./format";

const TICKS = [100, 200, 500, 1000, 2000, 5000, 10_000, 20_000, 60_000, 120_000, 300_000, 600_000];

/** Every measured answer time, on a scale where each step doubles or so. */
export function Times({ rows, samples }: { rows: Result[]; samples: Sample[] }) {
  const answered = samples.filter((sample) => sample.outcome !== "error" && sample.outcome !== "timeout");
  if (answered.length === 0) return <p className="muted">Times appear here once a model has answered.</p>;
  const all = answered.map((sample) => sample.total_ms);
  const low = TICKS.findLast((tick) => tick <= Math.min(...all)) ?? 50;
  const high = TICKS.find((tick) => tick >= Math.max(...all)) ?? Math.max(...all);
  const place = (ms: number) => (Math.log(ms / low) / Math.log(high / low)) * 100;
  const ticks = TICKS.filter((tick) => tick >= low && tick <= high);

  return (
    <figure className="times">
      <figcaption className="muted">Each dot is one answer. The scale is stretched so quick and slow answers both fit.</figcaption>
      {rows.map((row) => {
        const mine = answered.filter((sample) => sample.model === row.model && sample.connection === row.connection);
        return (
          <div className="times-row" key={`${row.connection}/${row.model}`}>
            <span className="times-name">{shortModel(row.model)}</span>
            <div className="track" role="img" aria-label={`${shortModel(row.model)}: half of answers within ${seconds(row.p50_ms)}, 95% within ${seconds(row.p95_ms)}`}>
              {ticks.map((tick) => <i key={tick} className="tick" style={{ left: `${place(tick)}%` }} />)}
              {mine.map((sample) => (
                <i key={`${sample.case_id}/${sample.repeat}`} className="dot" style={{ left: `${place(sample.total_ms)}%` }} />
              ))}
              {row.p50_ms !== null && <i className="mark" style={{ left: `${place(row.p50_ms)}%` }} />}
            </div>
            <span className="times-value">{seconds(row.p50_ms)}</span>
          </div>
        );
      })}
      <div className="times-row axis" aria-hidden="true">
        <span />
        <div className="track">{ticks.map((tick) => <span key={tick} style={{ left: `${place(tick)}%` }}>{tick < 1000 ? `${tick} ms` : `${tick / 1000} s`}</span>)}</div>
        <span className="times-value">Typical</span>
      </div>
    </figure>
  );
}
