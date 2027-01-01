type User = {
  operator: boolean;
  mfa: boolean;
  id: string;
  username: string;
  role: string;
  workspace: string;
  csrf: string;
};
type Result = {
  intent?: { op?: string };
  trace?: { provider: string };
  partial?: Record<string, unknown>;
  proposal?: unknown;
  replace?: boolean;
  append_table?: boolean;
  status: string;
  answer: string;
  question: string;
  choices: string[];
  columns: string[];
  rows: Record<string, string | number | null>[];
  sql: string;
  truncated: boolean;
  previous?: Result;
  duration_ms: number;
};
type Job = {
  mcp_client?: string;
  stage?: string;
  id: string;
  source: string;
  state: string;
  question: string;
  result?: Result;
  saved: string;
};
type Catalog = {
  builtins: Record<string, any>;
  tables: Record<
    string,
    { columns: Record<string, string>; links: string[]; keys: string[] }
  >;
  metrics: Record<string, unknown>;
};
let csrf = "";
async function api(
  url: string,
  data?: unknown,
  method = data ? "POST" : "GET",
) {
  const r = await fetch("/api/" + url, {
    method,
    headers: { "Content-Type": "application/json", "x-csrf-token": csrf },
    body: data ? JSON.stringify(data) : undefined,
  });
  if (r.status === 401 && url !== "v1/auth/login") {
    if (url === "v1/auth/me") return null;
    location.reload();
  }
  if (!r.ok) {
    const x = await r.json().catch(() => ({}));
    throw Error(
      typeof x.detail === "string"
        ? x.detail
        : x.detail?.[0]?.msg || "Request failed (" + r.status + ")",
    );
  }
  return r.json();
}
const get = (k: string) => api(k);

export { api, get };
export type { Job, User, Result, Catalog };
export function session(value: string) {
  csrf = value;
}
