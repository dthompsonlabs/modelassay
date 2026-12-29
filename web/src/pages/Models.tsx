import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Loading, Page, Problem } from "../ui";

const STATE = { ready: ["Connected", "good"], offline: ["Not running", "muted"], off: ["Not set up", "muted"] } as const;
const HELP = {
  lmstudio: "Open LM Studio, download a chat model, then start the server from its Developer page.",
  ollama: "Install Ollama, then run “ollama pull” with the name of a model you want to test.",
  cloud: "Copy .env.example to .env and fill in the address, key and prices. Keys are never entered in this window.",
};

export function Models() {
  const query = useQuery({ queryKey: ["connections"], queryFn: api.connections, staleTime: 0 });
  return (
    <Page
      title="Models"
      lead="ModelAssay uses the model servers you already run."
      actions={<button type="button" disabled={query.isFetching} onClick={() => void query.refetch()}>{query.isFetching ? "Checking" : "Check again"}</button>}
    >
      {query.error && <Problem error={query.error} />}
      {query.isPending && <Loading what="connections" />}
      <ul className="connections">
        {query.data?.map((item) => {
          const [label, tone] = STATE[item.state];
          return (
            <li key={item.id}>
              <div>
                <h2>{item.name}</h2>
                <span className={`status ${tone}`}>{label}</span>
                <p className="muted">{item.local ? "Your tasks stay on this computer." : "Your tasks are sent to the provider you choose."}</p>
              </div>
              <div>
                {item.models.length > 0 ? (
                  <ul className="mono">
                    {item.models.map((model) => (
                      <li key={model.id}>{model.id}{model.checked_on && <small>${model.input_usd} in, ${model.output_usd} out per million tokens, checked {model.checked_on}</small>}</li>
                    ))}
                  </ul>
                ) : (
                  <p>{item.state === "ready" ? "Connected, but no chat models are installed." : HELP[item.id]}</p>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </Page>
  );
}
