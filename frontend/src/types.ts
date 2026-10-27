export interface Hall {
  hall_id: number;
  name: string;
}

export interface Restriction {
  code: string;
  name: string;
  type: "allergen" | "diet";
}

export interface Profile {
  user_id: number;
  name: string;
  email: string;
  calorie_target: number | null;
  protein_target: number | null;
  carb_target: number | null;
  fat_target: number | null;
  restrictions: string[];
}

export interface MenuDays {
  dates: string[];
  meals: Record<string, string[]>;
}

export interface MenuItem {
  rec_num: string;
  name: string;
  station: string;
  tags: string[];
  serving_size: string | null;
  calories: number | null;
  protein_g: number | null;
  carbs_g: number | null;
  fat_g: number | null;
  allergens: string[] | null;
}

export interface Menu {
  date: string;
  hall_id: number;
  meal: string;
  items: MenuItem[];
}

export interface Violation {
  code: string;
  message: string;
  meal?: string;
  rec_num?: string;
}

export type Macro = "calories" | "protein_g" | "carbs_g" | "fat_g";

export interface Totals extends Record<Macro, number> {
  targets: Record<Macro, number | null>;
}

export interface PlanItem {
  rec_num: string;
  name: string;
  hall_id: number;
  meal: string;
  servings: number;
  calories: number | null;
  protein_g: number | null;
}

export interface Attempt {
  attempt_no: number;
  passed: boolean;
  violations: Violation[];
  plan: unknown;
}

export interface TraceEntry {
  tool: string;
  input?: Record<string, unknown>;
  returned?: number;
  passed?: boolean;
  violations?: number;
  attempt?: number;
  error?: boolean;
}

export type PlanStatus = "verified" | "best_effort" | "failed";

export interface Plan {
  plan_id: number;
  plan_date: string;
  scope: string;
  request_text: string;
  status: PlanStatus;
  summary: string | null;
  totals: Totals | null;
  violations: Violation[] | null;
  trace: TraceEntry[] | null;
  created_at: string;
  items: PlanItem[];
  attempts: Attempt[];
}

export interface PlanListItem {
  plan_id: number;
  plan_date: string;
  scope: string;
  status: PlanStatus;
  request_text: string;
  created_at: string;
}
