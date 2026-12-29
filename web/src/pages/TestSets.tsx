import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { Empty, FileButton, Loading, Page, Problem } from "../ui";

export function TestSets() {
  const client = useQueryClient();
  const [key, setKey] = useState("");
  const [search, setSearch] = useState("");
  const [fileError, setFileError] = useState<Error | null>(null);
  const sets = useQuery({ queryKey: ["datasets"], queryFn: api.datasets });
  const current = sets.data?.find((item) => `${item.id}/${item.version}` === key) ?? sets.data?.[0];
  const detail = useQuery({
    queryKey: ["dataset", current?.id, current?.version],
    queryFn: () => api.dataset(current?.id ?? "", current?.version ?? 0),
    enabled: !!current,
  });
  const add = useMutation({
    mutationFn: api.importDataset,
    onSuccess: async (saved) => {
      await client.invalidateQueries({ queryKey: ["datasets"] });
      setKey(`${saved.id}/${saved.version}`);
    },
  });
  const failed = sets.error ?? detail.error;
  const problem = fileError ?? add.error;
  if (failed) return <Page title="Test sets"><Problem error={failed} /></Page>;
  if (!current || !detail.data) return <Loading what="test sets" />;
  const words = search.trim().toLowerCase();
  const shown = detail.data.cases.filter((item) => !words || `${item.title} ${item.prompt}`.toLowerCase().includes(words));
  const template = `data:application/json,${encodeURIComponent(JSON.stringify(
    { format: "modelassay.dataset/1", id: "my-tasks", name: "My tasks", version: 1, description: "", suites: [{ id: "sorting", name: "Sorting", description: "" }],
      cases: [{ id: "sorting-01", suite: "sorting", title: "Late delivery", system: "Reply with one label: delivery, billing, other.", prompt: "My parcel is a week late.", check: { type: "exact", accepted: ["delivery"] } }] }, null, 2))}`;

  return (
    <Page
      title="Test sets"
      lead="A saved version never changes, so old and new results stay comparable."
      actions={
        <>
          <a className="button" href={template} download="my-tasks.json">Get a template</a>
          <FileButton label="Add a test set" onError={setFileError} onData={(data) => { setFileError(null); add.mutate(data); }} />
        </>
      }
    >
      {problem && <Problem error={problem} />}
      <div className="toolbar">
        <label>
          Test set
          <select value={`${current.id}/${current.version}`} onChange={(event) => setKey(event.target.value)}>
            {sets.data?.map((item) => <option key={`${item.id}/${item.version}`} value={`${item.id}/${item.version}`}>{item.name}, version {item.version}</option>)}
          </select>
        </label>
        <label>
          Find a task
          <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
        </label>
        <p className="muted" role="status">{shown.length} of {detail.data.cases.length} tasks</p>
      </div>
      {detail.data.description && <p className="lead">{detail.data.description}</p>}
      {shown.length === 0 && <Empty title="No tasks match"><button type="button" onClick={() => setSearch("")}>Clear the search</button></Empty>}
      {detail.data.suites.map((suite) => {
        const items = shown.filter((item) => item.suite === suite.id);
        if (items.length === 0) return null;
        return (
          <section className="block" key={suite.id}>
            <h2>{suite.name}</h2>
            <p className="muted">{suite.description}</p>
            <ul className="tasks">
              {items.map((item) => (
                <li key={item.id}>
                  <details>
                    <summary>{item.title}</summary>
                    <div className="case-ask">
                      <div><h3>Message to the model</h3><pre>{item.prompt}</pre></div>
                      <div><h3>Right answer</h3><pre>{item.check.type === "exact" ? item.check.accepted.join("\nor ") : JSON.stringify(item.check.expected, null, 2)}</pre></div>
                    </div>
                  </details>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </Page>
  );
}
