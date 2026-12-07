import type {
  DayProgress,
  Favorite,
  GroupListItem,
  GroupMeal,
  GroupMemberDraft,
  GroupPhoto,
  GroupRating,
  Hall,
  LogMeal,
  MealLog,
  Menu,
  MenuDays,
  Plan,
  PlanListItem,
  Profile,
  Restriction,
  WeekProgress,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Fired when the server says the session is missing or expired, so the app can show the login screen. */
export const AUTH_EXPIRED_EVENT = "auth:expired";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(path, {
      ...init,
      // The session is an httpOnly cookie on the same origin (the dev server proxies /api).
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError(0, "Could not reach the server. Is the backend running?");
  }
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const body = await resp.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      // not JSON; keep the generic message
    }
    // A failed login is also a 401, but that isn't an expired session.
    if (resp.status === 401 && !path.startsWith("/api/auth/")) {
      window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
    }
    throw new ApiError(resp.status, message);
  }
  if (resp.status === 204) return undefined as T;
  return resp.json() as Promise<T>;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const api = {
  // Auth
  login: (email: string, password: string) => request<Profile>("/api/auth/login", json("POST", { email, password })),
  register: (name: string, email: string, password: string) =>
    request<Profile>("/api/auth/register", json("POST", { name, email, password })),
  logout: () => request<void>("/api/auth/logout", json("POST")),

  // Menus
  halls: () => request<Hall[]>("/api/halls"),
  menuDays: () => request<MenuDays>("/api/menu/days"),
  menu: (date: string, hallId: number, meal: string, tags: string[]) => {
    const params = new URLSearchParams({ date, hall_id: String(hallId), meal });
    tags.forEach((t) => params.append("tag", t));
    return request<Menu>(`/api/menu?${params}`);
  },

  // Profile
  restrictions: () => request<Restriction[]>("/api/restrictions"),
  me: () => request<Profile>("/api/me"),
  updateMe: (body: Omit<Profile, "user_id" | "email">) => request<Profile>("/api/me", json("PUT", body)),

  // Plans
  createPlan: (date: string, scope: string, requestText: string) =>
    request<Plan>("/api/plans", json("POST", { date, scope, request: requestText })),
  plans: () => request<PlanListItem[]>("/api/plans"),
  plan: (id: number) => request<Plan>(`/api/plans/${id}`),
  logPlan: (id: number) => request<MealLog[]>(`/api/plans/${id}/log`, json("POST")),

  // Logs and progress
  logs: (date: string) => request<MealLog[]>(`/api/logs?${new URLSearchParams({ date })}`),
  createLog: (date: string, meal: LogMeal, items: { rec_num: string; servings: number }[]) =>
    request<MealLog>("/api/logs", json("POST", { date, meal, items })),
  deleteLog: (id: number) => request<void>(`/api/logs/${id}`, json("DELETE")),
  progress: (date: string) => request<DayProgress>(`/api/progress?${new URLSearchParams({ date })}`),
  weekProgress: (end: string) => request<WeekProgress>(`/api/progress/week?${new URLSearchParams({ end })}`),

  // Favorites
  favorites: () => request<Favorite[]>("/api/favorites"),
  addFavorite: (recNum: string) => request<Favorite>(`/api/favorites/${encodeURIComponent(recNum)}`, json("PUT")),
  removeFavorite: (recNum: string) => request<void>(`/api/favorites/${encodeURIComponent(recNum)}`, json("DELETE")),

  // Group meals
  groups: () => request<GroupListItem[]>("/api/groups"),
  group: (id: number) => request<GroupMeal>(`/api/groups/${id}`),
  createGroup: (date: string, meal: string, requestText: string, members: GroupMemberDraft[]) =>
    request<GroupMeal>("/api/groups", json("POST", { date, meal, request: requestText, members })),
  deleteGroup: (id: number) => request<void>(`/api/groups/${id}`, json("DELETE")),
  addGroupPhoto: (id: number, dataUrl: string, caption: string) =>
    request<GroupPhoto>(`/api/groups/${id}/photos`, json("POST", { data_url: dataUrl, caption })),
  deleteGroupPhoto: (photo: GroupPhoto) => request<void>(photo.url, json("DELETE")),
  rateGroup: (id: number, memberId: number, stars: number, comment: string) =>
    request<GroupRating>(`/api/groups/${id}/ratings/${memberId}`, json("PUT", { stars, comment })),
};
