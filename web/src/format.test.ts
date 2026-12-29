import { describe, expect, it } from "vitest";
import type { Outcome, Result, Sample } from "./api";
import { cellState, dollars, headline, ranked, seconds } from "./format";

const result = (model: string, passed: number, low: number, high: number, p50 = 1000) =>
  ({ connection: "lmstudio", model, passed, total: 40, pass_rate: passed / 40, low, high, p50_ms: p50 }) as Result;
const samples = (...outcomes: Outcome[]) => outcomes.map((outcome) => ({ outcome }) as Sample);

describe("headline", () => {
  it("only names a clear leader when the ranges do not overlap", () => {
    expect(headline([result("a", 39, 0.9, 1), result("b", 20, 0.35, 0.65)])).toBe("a is the clear leader with 39 of 40 right");
    expect(headline([result("a", 39, 0.87, 1), result("b", 37, 0.8, 0.97)])).toContain("but it is close");
  });
  it("handles ties, one model and no answers", () => {
    expect(headline([result("x/a", 30, 0, 1, 900), result("b", 30, 0, 1)])).toBe("a and b tie at 30 of 40");
    expect(headline([result("a", 30, 0, 1)])).toBe("a got 30 of 40 right");
    expect(headline([])).toBe("No answers yet");
  });
});

it("ranks by accuracy and then speed", () => {
  const order = ranked([result("slow", 30, 0, 1, 5000), result("quick", 30, 0, 1, 100), result("best", 31, 0, 1, 9000)]);
  expect(order.map((row) => row.model)).toEqual(["best", "quick", "slow"]);
});

it("sums up repeats without hiding failures", () => {
  expect(cellState([])).toBe("waiting");
  expect(cellState(samples("passed", "passed"))).toBe("pass");
  expect(cellState(samples("passed", "error"))).toBe("mixed");
  expect(cellState(samples("wrong", "error"))).toBe("fail");
  expect(cellState(samples("timeout", "error"))).toBe("none");
});

it("shows unknown values as unknown, never as zero", () => {
  expect(dollars(null)).toBe("Unknown");
  expect(dollars(0)).toBe("$0");
  expect(dollars(0.00042)).toBe("$0.00042");
  expect(seconds(null)).toBe("Unknown");
  expect(seconds(420)).toBe("420 ms");
  expect(seconds(1840)).toBe("1.8 s");
});
