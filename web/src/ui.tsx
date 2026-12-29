import type { ReactNode } from "react";
import { useEffect } from "react";
import { Link } from "react-router";
import type { ModelRef, Run, RunStatus } from "./api";

export function Page({ title, lead, actions, children }: { title: string; lead?: ReactNode; actions?: ReactNode; children?: ReactNode }) {
  useEffect(() => {
    document.title = `${title} | ModelAssay`;
  }, [title]);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          {lead && <p className="lead">{lead}</p>}
        </div>
        {actions && <div className="actions">{actions}</div>}
      </div>
      {children}
    </>
  );
}

const STATUS: Record<RunStatus, [string, string]> = {
  queued: ["Waiting", "info"],
  running: ["Running", "info"],
  done: ["Finished", "good"],
  cancelled: ["Stopped", "muted"],
  interrupted: ["Interrupted", "warn"],
  budget_reached: ["Spending limit reached", "warn"],
  failed: ["Failed", "bad"],
};
export const active = (status: RunStatus) => status === "queued" || status === "running";

export function Status({ value }: { value: RunStatus }) {
  const [label, tone] = STATUS[value];
  return <span className={`status ${tone}`}>{label}</span>;
}

export const ORIGIN: Record<Run["origin"], string> = {
  measured: "Measured on this computer",
  recorded: "Recorded earlier on real hardware",
  replay: "Replay of recorded answers",
};
export const PLACE: Record<ModelRef["connection"], string> = {
  lmstudio: "LM Studio",
  ollama: "Ollama",
  cloud: "Cloud",
  replay: "Recorded",
};

export function Problem({ error, retry }: { error: Error; retry?: () => void }) {
  return (
    <div className="notice bad" role="alert">
      <p>{error.message}</p>
      {retry && <button type="button" onClick={retry}>Try again</button>}
    </div>
  );
}

export const Loading = ({ what }: { what: string }) => <p className="loading" role="status">Loading {what}</p>;

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return <div className="empty"><h2>{title}</h2>{children}</div>;
}

export function Missing() {
  return (
    <Page title="Page not found" lead="There is nothing at this address.">
      <Link to="/">Go to the results</Link>
    </Page>
  );
}

/** Reads a JSON file the person picked. The file goes only to the app on this computer. */
export function FileButton({ label, onData, onError }: { label: string; onData: (data: unknown) => void; onError: (error: Error) => void }) {
  return (
    <label className="button file">
      {label}
      <input
        type="file"
        accept="application/json,.json"
        onChange={async (event) => {
          const input = event.currentTarget;
          const file = input.files?.[0];
          if (!file) return;
          try {
            if (file.size > 8 * 1024 * 1024) throw new Error("That file is too large. The limit is 8 MB.");
            const text = await file.text();
            let data: unknown;
            try {
              data = JSON.parse(text);
            } catch {
              throw new Error(`${file.name} is not a valid JSON file.`);
            }
            onData(data);
          } catch (error) {
            onError(error instanceof Error ? error : new Error("That file could not be read."));
          } finally {
            input.value = "";
          }
        }}
      />
    </label>
  );
}
