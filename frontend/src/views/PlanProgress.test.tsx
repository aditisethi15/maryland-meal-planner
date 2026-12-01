import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import type { Plan } from "../types";
import { POLL_MS } from "../usePolledPlan";
import { PlannerView } from "./PlannerView";
import { PlanProgress, progressPercent } from "./PlanProgress";

function runningPlan(overrides: Partial<Plan> = {}): Plan {
  return {
    plan_id: 7,
    plan_date: "2026-12-01",
    scope: "Lunch",
    request_text: "",
    status: "running",
    summary: null,
    totals: null,
    violations: null,
    trace: null,
    created_at: new Date().toISOString(),
    items: [],
    attempts: [],
    progress: { stage: "checking", message: "Checked a draft: 2 problems to fix", turn: 2, submissions: 0 },
    ...overrides,
  };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("shows what the agent is doing and which step it is on", () => {
  render(<PlanProgress plan={runningPlan()} />);

  expect(screen.getByRole("status")).toHaveTextContent("Checked a draft: 2 problems to fix");
  const steps = screen.getAllByRole("listitem");
  expect(steps.map((li) => li.className)).toEqual(["done", "done", "current", "todo"]);
  const bar = screen.getByRole("progressbar");
  expect(Number(bar.getAttribute("aria-valuenow"))).toBeGreaterThanOrEqual(45);
});

test("the estimate never reaches 100% while running and never goes past the current step", () => {
  expect(progressPercent({ stage: "searching", message: "", turn: 9 }, 10_000)).toBeLessThan(45);
  expect(progressPercent({ stage: "fixing", message: "", turn: 10 }, 10_000)).toBe(95);
  expect(progressPercent(null, 0)).toBe(4);
});

test("the plan page polls until the plan is finished, then shows the result", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const finished = runningPlan({
    status: "verified",
    summary: "Chicken and rice.",
    progress: null,
    totals: {
      calories: 740,
      protein_g: 55,
      carbs_g: 90,
      fat_g: 12,
      targets: { calories: 700, protein_g: 35, carbs_g: null, fat_g: null },
    },
  });
  const responses = [runningPlan(), runningPlan(), finished]; // POST, then two polls
  const fetchMock = vi.fn().mockImplementation(async () => ({
    ok: true,
    status: 200,
    json: async () => responses.shift(),
  }));
  vi.stubGlobal("fetch", fetchMock);
  const onPlanCreated = vi.fn();

  render(
    <PlannerView
      days={{ dates: ["2026-12-01"], meals: { "2026-12-01": ["Lunch"] } }}
      halls={[{ hall_id: 19, name: "Yahentamitsi" }]}
      profile={null}
      onPlanCreated={onPlanCreated}
      goToProfile={() => {}}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Build my plan" }));

  expect(await screen.findByLabelText("Building your plan")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Planning…" })).toBeDisabled();

  await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
  expect(screen.getByLabelText("Building your plan")).toBeInTheDocument();

  await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
  expect(await screen.findByText("Chicken and rice.")).toBeInTheDocument();
  expect(screen.queryByLabelText("Building your plan")).toBeNull();
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/api/plans", "/api/plans/7", "/api/plans/7"]);
  // Once when the plan started (History shows "Generating…") and once when it finished.
  expect(onPlanCreated).toHaveBeenCalledTimes(2);
});
