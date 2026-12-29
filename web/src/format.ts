import type { Result, Sample } from "./api";

export const shortModel = (id: string) => id.split("/").at(-1) ?? id;

export const seconds = (ms: number | null) =>
  ms === null ? "Unknown" : ms < 995 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;

export const percent = (rate: number | null) => (rate === null ? "None yet" : `${Math.round(rate * 100)}%`);

export function dollars(value: number | null) {
  if (value === null) return "Unknown";
  if (value === 0) return "$0";
  return value < 0.01 ? `$${value.toPrecision(2)}` : `$${value.toFixed(2)}`;
}

export const day = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });

/** Best first: accuracy, then typical speed. */
export const ranked = (results: Result[]) =>
  [...results].sort(
    (a, b) => (b.pass_rate ?? -1) - (a.pass_rate ?? -1) || (a.p50_ms ?? Infinity) - (b.p50_ms ?? Infinity),
  );

export type CellState = "pass" | "mixed" | "fail" | "none" | "waiting";

/** One square in the results grid: every repeat of one task by one model. */
export function cellState(samples: Sample[]): CellState {
  if (samples.length === 0) return "waiting";
  const passed = samples.filter((sample) => sample.outcome === "passed").length;
  if (passed === samples.length) return "pass";
  if (passed > 0) return "mixed";
  return samples.every((sample) => sample.outcome === "error" || sample.outcome === "timeout") ? "none" : "fail";
}

/** The sentence at the top of a report. It never claims a winner the ranges do not support. */
export function headline(results: Result[]): string {
  const [first, second] = ranked(results);
  if (!first || first.pass_rate === null) return "No answers yet";
  const score = `${first.passed} of ${first.total}`;
  if (!second || second.pass_rate === null) return `${shortModel(first.model)} got ${score} right`;
  if (first.passed === second.passed && first.total === second.total)
    return `${shortModel(first.model)} and ${shortModel(second.model)} tie at ${score}`;
  if (first.low > second.high) return `${shortModel(first.model)} is the clear leader with ${score} right`;
  return `${shortModel(first.model)} leads with ${score} right, but it is close`;
}
