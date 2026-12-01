import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { LoginView } from "./LoginView";

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function fillAndSubmit(email: string, password: string) {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Log in" }));
}

afterEach(() => vi.unstubAllGlobals());

test("shows the server's error on a failed login and stays on the form", async () => {
  mockFetch(401, { detail: "Incorrect email or password." });
  const onLoggedIn = vi.fn();
  render(<LoginView onLoggedIn={onLoggedIn} />);

  fillAndSubmit("demo@terpmail.umd.edu", "wrong");

  expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
  expect(onLoggedIn).not.toHaveBeenCalled();
});

test("logs in and hands the profile to the app", async () => {
  const profile = { user_id: 1, name: "Demo Terp", email: "demo@terpmail.umd.edu", restrictions: [] };
  const fetchMock = mockFetch(200, profile);
  const onLoggedIn = vi.fn();
  render(<LoginView onLoggedIn={onLoggedIn} />);

  fillAndSubmit("demo@terpmail.umd.edu", "terrapin-demo");

  await waitFor(() => expect(onLoggedIn).toHaveBeenCalledWith(profile));
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/auth/login");
  expect(JSON.parse(init.body)).toEqual({ email: "demo@terpmail.umd.edu", password: "terrapin-demo" });
});

test("switches to registration and asks for a name", () => {
  render(<LoginView onLoggedIn={vi.fn()} />);
  expect(screen.queryByLabelText("Name")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Create an account" }));
  expect(screen.getByLabelText("Name")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Create account" })).toBeInTheDocument();
});
