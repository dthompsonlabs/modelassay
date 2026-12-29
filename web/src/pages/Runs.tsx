import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../api";
import { day, ranked, shortModel } from "../format";
import { active, Empty, FileButton, Loading, ORIGIN, Page, Problem, Status } from "../ui";

export function Runs() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [fileError, setFileError] = useState<Error | null>(null);
  const runs = useQuery({
    queryKey: ["runs"],
    queryFn: api.runs,
    refetchInterval: (state) => (state.state.data?.some((run) => active(run.status)) ? 1500 : false),
  });
  const add = useMutation({
    mutationFn: api.importRecording,
    onSuccess: async ({ id }) => {
      await client.invalidateQueries({ queryKey: ["runs"] });
      await navigate(`/runs/${id}`);
    },
  });
  const problem = fileError ?? add.error;

  return (
    <Page
      title="Runs"
      lead="Each run asks the same tasks of every model you choose."
      actions={
        <>
          <FileButton label="Open a recording" onError={setFileError} onData={(data) => { setFileError(null); add.mutate(data); }} />
          <Link className="button primary" to="/runs/new">New run</Link>
        </>
      }
    >
      {problem && <Problem error={problem} />}
      {runs.error && <Problem error={runs.error} retry={() => void runs.refetch()} />}
      {runs.isPending && <Loading what="runs" />}
      {runs.data?.length === 0 && (
        <Empty title="Nothing has been run yet"><p>Start with the built-in test set. It has 40 short office tasks.</p></Empty>
      )}
      {!!runs.data?.length && (
        <div className="scroll" role="region" aria-label="All runs" tabIndex={0}>
          <table>
            <thead><tr><th>Run</th><th>Best score</th><th>Status</th><th>Source</th><th className="num">Date</th></tr></thead>
            <tbody>
              {runs.data.map((run) => {
                const best = run.status === "done" ? ranked(run.results)[0] : undefined;
                return (
                  <tr key={run.id}>
                    <th scope="row"><Link to={`/runs/${run.id}`}>{run.name}</Link><small>{run.dataset_name}, version {run.dataset_version}</small></th>
                    <td>{best?.total ? `${shortModel(best.model)}, ${best.passed} of ${best.total}` : "None yet"}</td>
                    <td><Status value={run.status} />{active(run.status) && <small>{run.completed} of {run.planned} answers</small>}</td>
                    <td>{ORIGIN[run.origin]}</td>
                    <td className="num">{day(run.created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Page>
  );
}
