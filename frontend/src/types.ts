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

/** "running" while the agent works in the background; "error" if the AI service failed. */
export type PlanStatus = "running" | "verified" | "best_effort" | "failed" | "error";

/** What the agent is doing right now, while status is "running". */
export interface PlanProgress {
  stage: "queued" | "starting" | "searching" | "checking" | "submitting" | "fixing" | "done";
  message: string;
  turn: number;
  max_turns?: number;
  tool_calls?: number;
  submissions?: number;
  max_submissions?: number;
}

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
  progress?: PlanProgress | null;
  created_at: string;
  items: PlanItem[];
  attempts: Attempt[];
  /** True once the plan has been logged as eaten. */
  logged?: boolean;
}

export interface PlanListItem {
  plan_id: number;
  plan_date: string;
  scope: string;
  status: PlanStatus;
  request_text: string;
  created_at: string;
}

export type LogMeal = "Breakfast" | "Brunch" | "Lunch" | "Dinner" | "Snack";

export interface LogItem {
  rec_num: string;
  name: string;
  servings: number;
  calories: number | null;
  protein_g: number | null;
  carbs_g: number | null;
  fat_g: number | null;
}

export interface MealLog {
  log_id: number;
  date: string;
  meal: LogMeal;
  plan_id: number | null;
  created_at: string;
  items: LogItem[];
}

export type MacroTotals = Record<Macro, number>;
export type MacroTargets = Record<Macro, number | null>;

export interface DayProgress {
  date: string;
  totals: MacroTotals;
  targets: MacroTargets;
  logged_meals: string[];
  unknown_items: string[];
}

export interface WeekProgress {
  start: string;
  end: string;
  targets: MacroTargets;
  days: DayProgress[];
  days_logged: number;
  average: MacroTotals;
}

export interface Favorite {
  rec_num: string;
  name: string;
  tags: string[];
  calories: number | null;
  protein_g: number | null;
  allergens: string[] | null;
}

// ── Group meals ────────────────────────────────────────────────────────────

export interface GroupMemberDraft {
  name: string;
  restrictions: string[];
  preferences: string;
}

export interface GroupMember extends GroupMemberDraft {
  member_id: number;
}

export interface GroupPlate {
  member_id: number;
  items: {
    rec_num: string;
    name: string;
    servings: number;
    calories: number | null;
    protein_g: number | null;
    /** Menu dietary tags (vegan, vegetarian, halal, contains_*). Missing on plans saved before tags were stored. */
    tags?: string[];
  }[];
  totals: Partial<Record<Macro, number>>;
}

export interface GroupPhoto {
  photo_id: number;
  caption: string;
  created_at: string;
  url: string;
}

export interface GroupRating {
  member_id: number;
  stars: number;
  comment: string;
}

export interface GroupViolation extends Violation {
  member_id?: number;
}

export interface GroupMeal {
  group_id: number;
  meal_date: string;
  meal: string;
  request_text: string;
  status: PlanStatus;
  hall_id: number | null;
  hall_name: string | null;
  summary: string | null;
  plates: GroupPlate[];
  violations: GroupViolation[] | null;
  attempts: { attempt_no: number; passed: boolean; violations: GroupViolation[] }[] | null;
  trace: TraceEntry[] | null;
  progress: PlanProgress | null;
  created_at: string;
  members: GroupMember[];
  photos: GroupPhoto[];
  ratings: GroupRating[];
  average_rating: number | null;
}

export interface GroupListItem {
  group_id: number;
  meal_date: string;
  meal: string;
  status: PlanStatus;
  hall_name: string | null;
  member_names: string[];
  average_rating: number | null;
  created_at: string;
}
