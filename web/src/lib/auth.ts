// Dev convenience: store the basic-auth password in localStorage and
// inject it on every fetch as the password (username is ignored by the
// server). In production browsers will prompt for credentials, so this
// is purely a dev affordance.

const KEY = "feed.password";

export function getPassword(): string {
  return localStorage.getItem(KEY) ?? "";
}

export function setPassword(p: string): void {
  localStorage.setItem(KEY, p);
}

export function authHeader(): HeadersInit {
  const p = getPassword();
  if (!p) return {};
  const token = btoa(`:${p}`);
  return { Authorization: `Basic ${token}` };
}

export async function authedFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const headers: HeadersInit = {
    ...(init.headers ?? {}),
    ...authHeader(),
  };
  return fetch(url, { ...init, headers });
}
