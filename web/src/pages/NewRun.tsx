import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import type { ModelRef } from "../api";
import { api } from "../api";
import { shortModel } from "../format";
import { Loading, Page, Problem } from "../ui";

const same = (a: ModelRef, b: ModelRef) => a.connection === b.connection && a.model === b.model;

export function NewRun() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [setKey, setSetKey] = useState("");
  const [name, setName] = useState("");
  const [repeats, setRepeats] = useState(1);
  const [budget, setBudget] = useState("1.00");
  const [chosen, setChosen] = useState<ModelRef[]>([]);
  const [hint, setHint] = useState("");
  const sets = useQuery({ queryKey: ["datasets"], queryFn: api.datasets });
  const connections = useQuery({ queryKey: ["connections"], queryFn: api.connections });
  const current = sets.data?.find((item) => `${item.id}/${item.version}` === setKey) ?? sets.data?.[0];
  const detail = useQuery({
    queryKey: ["dataset", current?.id, current?.version],
    queryFn: () => api.dataset(current?.id ?? "", current?.version ?? 0),
    enabled: !!current,
  });
  const start = useMutation({
    mutationFn: api.startRun,
    onSuccess: async ({ id }) => {
      await client.invalidateQueries({ queryKey: ["runs"] });
      await navigate(`/runs/${id}`);
    },
  });

  const failed = sets.error ?? connections.error ?? detail.error;
  if (failed) return <Page title="New run"><Problem error={failed} /></Page>;
  if (!current || !connections.data) return <Loading what="test sets and models" />;

  const recorded: ModelRef[] = (detail.data?.recorded_models ?? []).map((model) => ({ connection: "replay", model }));
  const groups = [
    ...connections.data
      .filter((item) => item.state === "ready" && item.models.length > 0)
      .map((item) => ({ name: item.name, note: item.local ? "Runs on this computer" : "Sends the tasks to your cloud provider", models: item.models.map((m): ModelRef => ({ connection: item.id, model: m.id })) })),
    ...(recorded.length ? [{ name: "Recorded answers", note: "Scores saved answers again. Needs no AI model.", models: recorded }] : []),
  ];
  const usesReplay = chosen.some((ref) => ref.connection === "replay");
  const usesCloud = chosen.some((ref) => ref.connection === "cloud");

  return (
    <Page title="New run" lead="Every model gets the same tasks, wording and settings.">
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault();
          if (chosen.length === 0) return setHint("Choose at least one model.");
          setHint("");
          start.mutate({
            name: name.trim() || chosen.map((ref) => shortModel(ref.model)).join(" and ").slice(0, 80),
            dataset_id: current.id,
            dataset_version: current.version,
            models: chosen,
            repeats,
            budget_usd: usesCloud ? Number(budget) : 0,
          });
        }}
      >
        <label>
          Test set
          <select value={`${current.id}/${current.version}`} onChange={(event) => { setSetKey(event.target.value); setChosen([]); }}>
            {sets.data?.map((item) => <option key={`${item.id}/${item.version}`} value={`${item.id}/${item.version}`}>{item.name}, version {item.version} ({item.case_count} tasks)</option>)}
          </select>
        </label>
        {groups.length === 0 && (
          <div className="notice"><p>No models are available. Start LM Studio or Ollama, then come back. <Link to="/models">See how to connect one</Link>.</p></div>
        )}
        {groups.map((group) => (
          <fieldset key={group.name}>
            <legend>{group.name}</legend>
            <p className="muted">{group.note}</p>
            {group.models.map((ref) => {
              const checked = chosen.some((item) => same(item, ref));
              const blocked = !checked && (chosen.length >= 6 || (chosen.length > 0 && usesReplay !== (ref.connection === "replay")));
              return (
                <label className="check" key={ref.model}>
                  <input type="checkbox" checked={checked} disabled={blocked} onChange={() => setChosen(checked ? chosen.filter((item) => !same(item, ref)) : [...chosen, ref])} />
                  <span className="mono">{ref.model}</span>
                </label>
              );
            })}
          </fieldset>
        ))}
        {usesCloud && (
          <label>
            Spending limit in US dollars
            <input type="number" required min="0.01" max="100" step="0.01" value={budget} onChange={(event) => setBudget(event.target.value)} />
            <small>The run stops before a request that could pass this limit.</small>
          </label>
        )}
        <label>
          Attempts per task
          <select value={repeats} onChange={(event) => setRepeats(Number(event.target.value))}>
            {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
          <small>More attempts show whether a model answers the same way each time.</small>
        </label>
        <label>
          Name (optional)
          <input maxLength={80} value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        {hint && <p className="field-error" role="alert">{hint}</p>}
        {start.error && <Problem error={start.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={start.isPending}>Start run</button>
          <span className="muted">{chosen.length * repeats * current.case_count} answers to collect</span>
        </div>
      </form>
    </Page>
  );
}
