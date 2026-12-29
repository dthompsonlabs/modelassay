import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import type { Case, Report as ReportData, Result } from "../api";
import { api } from "../api";
import { CaseDialog } from "../CaseDialog";
import { dollars, headline, percent, ranked, seconds, shortModel } from "../format";
import { Grid, GridKey } from "../Grid";
import { Times } from "../Times";
import { active, Empty, Loading, ORIGIN, Page, PLACE, Problem, Status } from "../ui";

export function LatestReport() {
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs });
  if (runs.error) return <Page title="Results"><Problem error={runs.error} retry={() => void runs.refetch()} /></Page>;
  if (!runs.data) return <Loading what="results" />;
  const latest = runs.data.find((run) => run.status === "done");
  if (!latest)
    return (
      <Page title="Results">
        <Empty title="No finished runs yet">
          <p>Pick a test set and one or more models. Results appear here when the run finishes.</p>
          <Link className="button primary" to="/runs/new">Start a run</Link>
        </Empty>
      </Page>
    );
  return <Report id={latest.id} />;
}

export function RunReport() {
  const { id = "" } = useParams();
  return <Report id={id} key={id} />;
}

function Scoreboard({ rows }: { rows: Result[] }) {
  return (
    <div className="scroll" role="region" aria-label="Scores by model" tabIndex={0}>
      <table className="scores">
        <thead>
          <tr>
            <th>Model</th>
            <th>Tasks passed</th>
            <th className="wide">Likely range on similar tasks</th>
            <th className="num">Typical answer</th>
            <th className="num">Slow answer</th>
            <th className="num">Tokens per second</th>
            <th className="num">API cost</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={`${row.connection}/${row.model}`}>
              <th scope="row">{shortModel(row.model)}<small>{PLACE[row.connection]}</small></th>
              <td><b>{row.passed}</b> of {row.total}</td>
              <td className="wide">
                {row.total > 0 && (
                  <div className="range">
                    <span className="range-track">
                      <i className="range-span" style={{ left: `${row.low * 100}%`, width: `${(row.high - row.low) * 100}%` }} />
                      <i className="range-point" style={{ left: `${(row.pass_rate ?? 0) * 100}%` }} />
                    </span>
                    <span>{percent(row.low)} to {percent(row.high)}</span>
                  </div>
                )}
              </td>
              <td className="num">{seconds(row.p50_ms)}</td>
              <td className="num">{seconds(row.p95_ms)}</td>
              <td className="num">{row.tokens_per_second === null ? "Unknown" : Math.round(row.tokens_per_second)}</td>
              <td className="num">{dollars(row.cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RunActions({ report }: { report: ReportData }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [confirming, setConfirming] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const running = active(report.status);
  useEffect(() => {
    // Buttons swap when a run ends or a delete is confirmed. Keep keyboard users in place.
    if (document.activeElement === document.body) box.current?.querySelector<HTMLElement>("button, a")?.focus();
  }, [running, confirming]);
  const refresh = () => client.invalidateQueries();
  const cancel = useMutation({ mutationFn: () => api.cancel(report.id), onSuccess: refresh });
  const resume = useMutation({ mutationFn: () => api.resume(report.id), onSuccess: refresh });
  const remove = useMutation({
    mutationFn: () => api.remove(report.id),
    onSuccess: async () => {
      client.removeQueries({ queryKey: ["run", report.id] });
      await navigate("/runs");
      await client.invalidateQueries({ queryKey: ["runs"] });
    },
  });
  const error = cancel.error ?? resume.error ?? remove.error;
  return (
    <div className="actions" ref={box}>
      {running && <button type="button" onClick={() => !cancel.isPending && cancel.mutate()}>Stop run</button>}
      {["cancelled", "interrupted", "failed"].includes(report.status) && (
        <button type="button" className="primary" disabled={resume.isPending} onClick={() => resume.mutate()}>Resume run</button>
      )}
      {report.status === "done" && report.origin !== "replay" && <a className="button" href={`/api/runs/${report.id}/export.json`} download>Save recording</a>}
      {report.completed > 0 && <a className="button" href={`/api/runs/${report.id}/export.csv`} download>Save CSV</a>}
      {!running && (confirming ? (
        <>
          <button type="button" className="danger" disabled={remove.isPending} onClick={() => remove.mutate()}>Delete this run for good</button>
          <button type="button" onClick={() => setConfirming(false)}>Keep it</button>
        </>
      ) : (
        <button type="button" className="quiet" onClick={() => setConfirming(true)}>Delete</button>
      ))}
      {error && <Problem error={error} />}
    </div>
  );
}

function Report({ id }: { id: string }) {
  const [picked, setPicked] = useState<Case | null>(null);
  const query = useQuery({
    queryKey: ["run", id],
    queryFn: () => api.run(id),
    refetchInterval: (state) => (state.state.data && active(state.state.data.status) ? 700 : false),
  });
  if (query.error) return <Page title="Results"><Problem error={query.error} retry={() => void query.refetch()} /></Page>;
  if (!query.data) return <Loading what="results" />;
  const report = query.data;
  // Scores are only comparable once every model has answered every task.
  const rows = report.status === "done" ? ranked(report.results) : report.results;
  const running = active(report.status);
  const title = running ? `Testing ${report.models.length === 1 ? "1 model" : `${report.models.length} models`}` : report.status === "done" ? headline(report.results) : `Stopped after ${report.completed} of ${report.planned} answers`;

  return (
    <Page
      title={title}
      lead={
        <>
          {report.name}. {ORIGIN[report.origin]}{report.hardware && report.origin !== "replay" ? ` (${report.hardware})` : ""}, {day(report.created_at)}.
        </>
      }
      actions={<RunActions report={report} />}
    >
      {running && (
        <div className="progress" role="status">
          <progress max={report.planned} value={report.completed} aria-label="Answers collected" />
          <span>{report.completed} of {report.planned} answers</span>
        </div>
      )}
      {report.status !== "done" && !running && <div className="notice"><Status value={report.status} /><p>{report.note}</p></div>}
      <section className="block">
        <div className="block-head">
          <h2>Every task, every model</h2>
          <GridKey />
        </div>
        <Grid report={report} rows={rows} onPick={setPicked} />
        <p className="muted">Select a square to read the task and what each model said.</p>
      </section>
      <section className="block">
        <h2>Scores</h2>
        <Scoreboard rows={rows} />
        <p className="muted">
          A task passes only if every attempt is right ({report.repeats === 1 ? "1 attempt" : `${report.repeats} attempts`} each). A slow answer is the time that 95% of answers beat.
          API cost leaves out the electricity a local model uses.
        </p>
      </section>
      <section className="block">
        <h2>Time to answer</h2>
        <Times rows={rows} samples={report.samples} />
      </section>
      {picked && <CaseDialog report={report} rows={rows} item={picked} onClose={() => setPicked(null)} />}
    </Page>
  );
}

const day = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric", timeZone: iso.endsWith("T00:00:00+00:00") ? "UTC" : undefined });
