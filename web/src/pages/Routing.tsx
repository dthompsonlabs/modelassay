import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import type { ModelRef, Routing as RoutingData, RouteResult } from "../api";
import { api } from "../api";
import { seconds, shortModel } from "../format";
import { Empty, Loading, Page, Problem } from "../ui";

type Ready = Exclude<RoutingData, { policy: null }>;

function Rules({ data }: { data: Ready | null }) {
  const client = useQueryClient();
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs });
  const finished = runs.data?.filter((run) => run.status === "done" && run.origin !== "replay") ?? [];
  const [evidence, setEvidence] = useState(data?.policy.experiment_id ?? "");
  const [minimum, setMinimum] = useState(Math.round((data?.policy.min_pass_rate ?? 0.85) * 100));
  const [limit, setLimit] = useState(data?.policy.max_p95_ms ? String(data.policy.max_p95_ms / 1000) : "");
  const [local, setLocal] = useState(data?.policy.local_only ?? true);
  const save = useMutation({ mutationFn: api.savePolicy, onSuccess: (next) => client.setQueryData(["routing"], next) });
  const run = evidence || finished[0]?.id || "";
  if (runs.data && finished.length === 0)
    return <Empty title="Routing needs a finished run"><p>Rules are checked against measured results.</p><Link className="button primary" to="/runs/new">Start a run</Link></Empty>;

  return (
    <form
      className="rules"
      aria-label="Routing rules"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate({ experiment_id: run, min_pass_rate: minimum / 100, max_p95_ms: limit ? Number(limit) * 1000 : null, local_only: local });
      }}
    >
      <label>
        Based on
        <select value={run} onChange={(event) => setEvidence(event.target.value)}>
          {finished.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>
      <label>
        Must pass at least (%)
        <input type="number" required min="0" max="100" value={minimum} onChange={(event) => setMinimum(event.target.valueAsNumber || 0)} />
      </label>
      <label>
        Slowest answer allowed (seconds)
        <input type="number" min="0.1" max="600" step="0.1" placeholder="No limit" value={limit} onChange={(event) => setLimit(event.target.value)} />
      </label>
      <label className="check">
        <input type="checkbox" checked={local} onChange={(event) => setLocal(event.target.checked)} />
        Keep all work on this computer
      </label>
      <button type="submit" className="primary" disabled={save.isPending || !run}>Apply rules</button>
      {save.error && <Problem error={save.error} />}
      <p className="muted" role="status">{data ? `Rules version ${data.policy.version} in use.` : "No rules saved yet."}</p>
    </form>
  );
}

function Outcome({ result }: { result: RouteResult }) {
  return (
    <div className="trace" role="status">
      <h3>{result.title}</h3>
      <ol>
        {result.steps.map((step) => (
          <li key={`${step.connection}/${step.model}`} className={step.result}>
            <b>{shortModel(step.model)}</b>
            <span>{step.result === "answered" ? "Answered" : step.result === "failed" ? "Failed, so the next model was tried" : "Offline, so the next model was tried"}</span>
            <small>{step.detail}</small>
          </li>
        ))}
        {result.outcome === "refused" && <li className="refused"><b>Refused</b><span>No model that meets the rules was available.</span></li>}
      </ol>
      {result.reply !== null && <pre>{result.reply}</pre>}
      {result.total_ms !== null && <p className="muted">{result.live ? "Sent to a live model" : "Used a saved answer"}, {seconds(result.total_ms)}.</p>}
    </div>
  );
}

function TryRoute({ data }: { data: Ready }) {
  const [caseId, setCaseId] = useState(data.cases[0]?.id ?? "");
  const [live, setLive] = useState(false);
  const [offline, setOffline] = useState<ModelRef[]>([]);
  const test = useMutation({ mutationFn: api.testRoute });
  return (
    <section className="block">
      <h2>Try a route</h2>
      <p className="muted">Send one task and see who handles it. Mark a model as offline to see what happens next.</p>
      <div className="try">
        <form onSubmit={(event) => { event.preventDefault(); test.mutate({ case_id: caseId, live, unavailable: offline }); }}>
          <label>
            Task
            <select value={caseId} onChange={(event) => setCaseId(event.target.value)}>
              {data.suites.map((suite) => (
                <optgroup key={suite.id} label={suite.name}>
                  {data.cases.filter((item) => item.suite === suite.id).map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
                </optgroup>
              ))}
            </select>
          </label>
          <fieldset>
            <legend>Treat as offline</legend>
            {data.experiment.models.map((ref) => {
              const checked = offline.some((item) => item.model === ref.model && item.connection === ref.connection);
              return (
                <label className="check" key={`${ref.connection}/${ref.model}`}>
                  <input type="checkbox" checked={checked} onChange={() => setOffline(checked ? offline.filter((item) => item.model !== ref.model || item.connection !== ref.connection) : [...offline, ref])} />
                  {shortModel(ref.model)}
                </label>
              );
            })}
          </fieldset>
          <label className="check">
            <input type="checkbox" checked={live} onChange={(event) => setLive(event.target.checked)} />
            Ask the live model instead of using its saved answer
          </label>
          <button type="submit" className="primary" disabled={test.isPending}>{test.isPending ? "Waiting for the model" : "Send task"}</button>
          {test.error && <Problem error={test.error} />}
        </form>
        {test.data ? <Outcome result={test.data} /> : <p className="trace-empty">The path the task takes appears here.</p>}
      </div>
    </section>
  );
}

export function Routing() {
  const routing = useQuery({ queryKey: ["routing"], queryFn: api.routing });
  if (routing.error) return <Page title="Routing"><Problem error={routing.error} retry={() => void routing.refetch()} /></Page>;
  if (!routing.data) return <Loading what="routing" />;
  const data = routing.data.policy === null ? null : (routing.data as Ready);
  return (
    <Page title="Routing" lead="Set the standard once. Each kind of work goes to the cheapest, then fastest, model that meets it.">
      <Rules data={data} />
      {data && (
        <>
          <section className="block">
            <h2>Who handles what</h2>
            <ul className="routes">
              {data.decisions.map((decision) => {
                const suite = data.suites.find((item) => item.id === decision.suite);
                const [first, ...backup] = decision.order;
                return (
                  <li key={decision.suite}>
                    <div className="route-work"><h3>{suite?.name}</h3><p className="muted">{suite?.description}</p></div>
                    <div className={first ? "route-to" : "route-to refused"}>
                      <b>{first ? shortModel(first.model) : "Refused"}</b>
                      {backup.length > 0 && <span>Backup: {backup.map((ref) => shortModel(ref.model)).join(", then ")}</span>}
                      <p className="muted">{decision.why}</p>
                    </div>
                    <details>
                      <summary>Compare the candidates</summary>
                      <ul>
                        {decision.candidates.map((item) => (
                          <li key={`${item.connection}/${item.model}`}>
                            <b>{shortModel(item.model)}</b>: {item.reasons.length ? item.reasons.join(". ") : `Meets the rules (${item.passed} of ${item.total}, typical ${seconds(item.p50_ms)})`}.
                          </li>
                        ))}
                      </ul>
                    </details>
                  </li>
                );
              })}
            </ul>
          </section>
          <TryRoute data={data} key={data.policy.version} />
        </>
      )}
    </Page>
  );
}
