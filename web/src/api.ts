export type Connection = "lmstudio" | "ollama" | "cloud" | "replay";
export type Outcome = "passed" | "wrong" | "cut_off" | "timeout" | "error";
export type RunStatus = "queued" | "running" | "done" | "cancelled" | "interrupted" | "budget_reached" | "failed";

export interface ModelRef { connection: Connection; model: string }
export interface Suite { id: string; name: string; description: string }
export type Check = { type: "exact"; accepted: string[] } | { type: "json_equals"; expected: Record<string, unknown> };
export interface Case { id: string; suite: string; title: string; system: string; prompt: string; check: Check }
export interface Dataset {
  id: string; name: string; version: number; description: string; suites: Suite[]; cases: Case[];
}
export interface DatasetInfo {
  id: string; name: string; version: number; description: string; suites: Suite[];
  case_count: number; sha256: string; builtin: boolean;
}
export interface Summary {
  total: number; passed: number; pass_rate: number | null; low: number; high: number; no_answer: number;
  p50_ms: number | null; p95_ms: number | null; tokens_per_second: number | null;
  cost_usd: number | null; cost_per_pass_usd: number | null;
}
export type Result = ModelRef & Summary & { suites: Record<string, Summary> };
export interface Sample extends ModelRef {
  case_id: string; repeat: number; reply: string; outcome: Outcome; reason: string; total_ms: number;
  first_token_ms: number | null; input_tokens: number | null; output_tokens: number | null; cost_usd: number | null;
}
export interface Run {
  id: string; name: string; dataset_id: string; dataset_name: string; dataset_version: number; repeats: number;
  models: ModelRef[]; budget_usd: number; status: RunStatus; origin: "measured" | "recorded" | "replay";
  hardware: string; note: string; created_at: string; planned: number; completed: number; results: Result[];
}
export interface Report extends Run { dataset: Dataset; samples: Sample[]; settings: Record<string, unknown> }
export interface ConnectionInfo {
  id: "lmstudio" | "ollama" | "cloud"; name: string; local: boolean; state: "ready" | "offline" | "off";
  detail: string; models: { id: string; input_usd?: number; output_usd?: number; checked_on?: string }[];
}
export interface Policy { version: number; experiment_id: string; min_pass_rate: number; max_p95_ms: number | null; local_only: boolean }
export interface Decision { suite: string; order: ModelRef[]; why: string; candidates: (ModelRef & Summary & { reasons: string[] })[] }
export interface RouteResult {
  suite: string; title: string; live: boolean; steps: (ModelRef & { result: "answered" | "failed" | "unavailable"; detail: string })[];
  answered_by: string | null; reply: string | null; outcome: Outcome | "refused"; total_ms: number | null;
}
export type Routing =
  | { policy: null; decisions: []; tests: [] }
  | {
      policy: Policy; experiment: Run; suites: Suite[]; cases: { id: string; suite: string; title: string }[];
      decisions: Decision[]; tests: { id: number; created_at: string; result: RouteResult }[];
    };

export class ApiError extends Error {}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError("ModelAssay is not answering. Check that it is still running in your terminal.");
  }
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const message = (body as { error?: { message?: string } } | null)?.error?.message;
    throw new ApiError(message ?? `The request failed with status ${response.status}`);
  }
  return body as T;
}

const send = <T,>(path: string, body?: unknown, method = "POST") =>
  call<T>(path, {
    method,
    ...(body === undefined ? {} : { headers: { "content-type": "application/json" }, body: JSON.stringify(body) }),
  });

export const api = {
  runs: () => call<Run[]>("/runs"),
  run: (id: string) => call<Report>(`/runs/${encodeURIComponent(id)}`),
  startRun: (body: unknown) => send<{ id: string }>("/runs", body),
  cancel: (id: string) => send(`/runs/${id}/cancel`),
  resume: (id: string) => send(`/runs/${id}/resume`),
  remove: (id: string) => send(`/runs/${id}`, undefined, "DELETE"),
  importRecording: (body: unknown) => send<{ id: string }>("/recordings", body),
  datasets: () => call<DatasetInfo[]>("/datasets"),
  dataset: (id: string, version: number) =>
    call<Dataset & { recorded_models: string[] }>(`/datasets/${encodeURIComponent(id)}/${version}`),
  importDataset: (body: unknown) => send<{ id: string; version: number; added: boolean }>("/datasets", body),
  connections: () => call<ConnectionInfo[]>("/connections"),
  routing: () => call<Routing>("/routing"),
  savePolicy: (body: unknown) => send<Routing>("/routing/policy", body),
  testRoute: (body: unknown) => send<RouteResult>("/routing/test", body),
};
