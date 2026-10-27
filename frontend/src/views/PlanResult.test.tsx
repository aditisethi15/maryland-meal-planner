import { render, screen } from "@testing-library/react";
import type { Plan } from "../types";
import { PlanResult } from "./PlanResult";

const halls = [{ hall_id: 19, name: "Yahentamitsi Dining Hall" }];

function makePlan(overrides: Partial<Plan> = {}): Plan {
  return {
    plan_id: 1,
    plan_date: "2026-10-27",
    scope: "Lunch",
    request_text: "",
    status: "verified",
    summary: "Chicken and rice.",
    totals: {
      calories: 740,
      protein_g: 55,
      carbs_g: 90,
      fat_g: 12,
      targets: { calories: 700, protein_g: 35, carbs_g: null, fat_g: null },
    },
    violations: [],
    trace: [{ tool: "search_menu", input: { meal: "Lunch" }, returned: 12 }],
    created_at: "2026-10-27T12:00:00Z",
    items: [
      { rec_num: "a", name: "Grilled Chicken", hall_id: 19, meal: "Lunch", servings: 1, calories: 300, protein_g: 45 },
      { rec_num: "b", name: "Brown Rice", hall_id: 19, meal: "Lunch", servings: 2, calories: 220, protein_g: 5 },
    ],
    attempts: [
      { attempt_no: 1, passed: false, violations: [{ code: "ALLERGEN", message: "Mac and Cheese contains dairy." }], plan: {} },
      { attempt_no: 2, passed: true, violations: [], plan: {} },
    ],
    ...overrides,
  };
}

test("verified plan shows status, hall, items and verified totals", () => {
  render(<PlanResult plan={makePlan()} halls={halls} />);

  expect(screen.getByRole("status")).toHaveTextContent("Verified");
  expect(screen.getByText(/Yahentamitsi Dining Hall/)).toBeInTheDocument();
  expect(screen.getByText("Brown Rice")).toBeInTheDocument();
  expect(screen.getByText("740")).toBeInTheDocument();
  // Servings multiply the per-serving numbers: 2 x 220 kcal.
  expect(screen.getByText("440")).toBeInTheDocument();
  // The rejected first submission is visible in the "how it was built" section.
  expect(screen.getByText("Mac and Cheese contains dairy.")).toBeInTheDocument();
});

test("best-effort plan is labelled unverified and lists its gaps", () => {
  const plan = makePlan({
    status: "best_effort",
    violations: [{ code: "PROTEIN_TOO_LOW", message: "Protein total is 20 g; it must be at least 32 g." }],
  });
  render(<PlanResult plan={plan} halls={halls} />);

  expect(screen.getByRole("status")).toHaveTextContent("not verified");
  expect(screen.getByText("What this plan misses")).toBeInTheDocument();
  expect(screen.getByText(/Protein total is 20 g/)).toBeInTheDocument();
});
