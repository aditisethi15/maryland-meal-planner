import type { Hall, Menu, MenuDays, Plan, PlanListItem, Profile, Restriction } from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(path, {
      ...init,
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
    throw new ApiError(resp.status, message);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  halls: () => request<Hall[]>("/api/halls"),
  menuDays: () => request<MenuDays>("/api/menu/days"),
  menu: (date: string, hallId: number, meal: string, tags: string[]) => {
    const params = new URLSearchParams({ date, hall_id: String(hallId), meal });
    tags.forEach((t) => params.append("tag", t));
    return request<Menu>(`/api/menu?${params}`);
  },
  restrictions: () => request<Restriction[]>("/api/restrictions"),
  me: () => request<Profile>("/api/me"),
  updateMe: (body: Omit<Profile, "user_id" | "email">) =>
    request<Profile>("/api/me", { method: "PUT", body: JSON.stringify(body) }),
  createPlan: (date: string, scope: string, requestText: string) =>
    request<Plan>("/api/plans", {
      method: "POST",
      body: JSON.stringify({ date, scope, request: requestText }),
    }),
  plans: () => request<PlanListItem[]>("/api/plans"),
  plan: (id: number) => request<Plan>(`/api/plans/${id}`),
};
