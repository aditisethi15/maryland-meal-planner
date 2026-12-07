import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import type { GroupMeal } from "../types";
import { describeRestrictions, GroupView } from "./GroupView";

const days = { dates: ["2026-10-27"], meals: { "2026-10-27": ["Lunch", "Dinner"] } };
const profile = {
  user_id: 1,
  name: "Demo Terp",
  email: "demo@terpmail.umd.edu",
  calorie_target: 2400,
  protein_target: 150,
  carb_target: null,
  fat_target: null,
  restrictions: ["dairy"],
};
const restrictions = [
  { code: "dairy", name: "Dairy", type: "allergen" as const },
  { code: "tree_nuts", name: "Tree nuts", type: "allergen" as const },
  { code: "vegan", name: "Vegan", type: "diet" as const },
  { code: "vegetarian", name: "Vegetarian", type: "diet" as const },
];

const done: GroupMeal = {
  group_id: 5,
  meal_date: "2026-10-27",
  meal: "Lunch",
  request_text: "",
  status: "verified",
  hall_id: 19,
  hall_name: "Yahentamitsi Dining Hall",
  summary: "Yahentamitsi has something for both of you.",
  plates: [
    { member_id: 1, items: [{ rec_num: "A", name: "Grilled Chicken", servings: 1, calories: 300, protein_g: 45 }], totals: { calories: 300, protein_g: 45 } },
    { member_id: 2, items: [{ rec_num: "B", name: "Tofu Stir Fry", servings: 1, calories: 250, protein_g: 20 }], totals: { calories: 250, protein_g: 20 } },
  ],
  violations: [],
  attempts: [{ attempt_no: 1, passed: true, violations: [] }],
  trace: [],
  progress: null,
  created_at: new Date().toISOString(),
  members: [
    { member_id: 1, name: "Demo Terp", restrictions: ["dairy"], preferences: "" },
    { member_id: 2, name: "Ben", restrictions: ["vegan"], preferences: "spicy" },
  ],
  photos: [],
  ratings: [{ member_id: 1, stars: 4, comment: "" }],
  average_rating: 4,
};

function mockApi() {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const body =
      url === "/api/restrictions" ? restrictions : url === "/api/groups" && init?.method === "POST" ? done : [];
    return { ok: true, status: url === "/api/groups" && init?.method === "POST" ? 202 : 200, json: async () => body };
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

test("starts with the user plus one friend, and adds more people", async () => {
  mockApi();
  render(<GroupView days={days} profile={profile} />);

  expect(screen.getByLabelText("Person 1 name")).toHaveValue("Demo Terp");
  expect(screen.getByLabelText("Person 2 name")).toHaveValue("");
  fireEvent.click(screen.getByRole("button", { name: "+ Add person" }));
  expect(screen.getByLabelText("Person 3 name")).toBeInTheDocument();
  // The profile's allergens carry over to the first person.
  const allergens = await screen.findByLabelText("Person 1 allergens");
  expect(within(allergens).getByLabelText("Dairy")).toBeChecked();
});

test("sends each person's restrictions and shows a plate per person", async () => {
  const fetchMock = mockApi();
  render(<GroupView days={days} profile={profile} />);

  fireEvent.change(screen.getByLabelText("Person 2 name"), { target: { value: "Ben" } });
  const diet = await screen.findByLabelText("Person 2 diet");
  fireEvent.click(within(diet).getByLabelText("Vegan"));
  fireEvent.change(screen.getByLabelText("Person 2 preferences"), { target: { value: "spicy" } });
  fireEvent.click(screen.getByRole("button", { name: "Find a hall for everyone" }));

  expect(await screen.findByText("Yahentamitsi Dining Hall")).toBeInTheDocument();
  expect(screen.getByText("Tofu Stir Fry")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "How was it?" })).toBeInTheDocument();

  const post = fetchMock.mock.calls.find(([u, i]) => u === "/api/groups" && i?.method === "POST")!;
  const sent = JSON.parse(post[1]!.body as string);
  expect(sent).toMatchObject({ date: "2026-10-27", meal: "Lunch" });
  expect(sent.members).toEqual([
    { name: "Demo Terp", restrictions: ["dairy"], preferences: "" },
    { name: "Ben", restrictions: ["vegan"], preferences: "spicy" },
  ]);
  await waitFor(() => expect(screen.getByLabelText("Average rating 4 out of 5")).toBeInTheDocument());
});

test("diets are described as diets, not as things to avoid", () => {
  expect(describeRestrictions(["vegetarian"], restrictions)).toBe("Vegetarian");
  expect(describeRestrictions(["dairy", "vegetarian", "tree_nuts"], restrictions)).toBe(
    "Vegetarian · avoids dairy, tree nuts",
  );
});

test("the checkboxes are grouped under Allergies and Diet headings", async () => {
  mockApi();
  render(<GroupView days={days} profile={profile} />);
  await screen.findByLabelText("Person 1 allergens");
  expect(screen.getAllByText("Allergies (avoid)")).toHaveLength(2);
  expect(screen.getAllByText("Diet")).toHaveLength(2);
});
