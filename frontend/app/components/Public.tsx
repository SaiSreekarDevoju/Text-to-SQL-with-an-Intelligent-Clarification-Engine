"use client";
import { useState, useEffect } from "react";
import {
  ArrowUpRight,
  ArrowRight,
  Menu,
  Database,
  ShieldCheck,
  GitMerge,
  ChartColumn,
  Check,
  Braces,
  ChevronRight,
} from "lucide-react";
import { Logo, Theme, Chart, Output } from "./UI";
import { api, Result } from "../lib/api";
const links = [
  ["Product", "product"],
  ["How it works", "workflow"],
  ["Clarification", "clarify"],
  ["Use cases", "industries"],
  ["Integrations", "integrations"],
  ["Security", "security"],
];
const sectors: Record<string, string> = {
  banking: "Loan default rate",
  healthcare: "Average waiting time",
  ecommerce: "Average order value",
  manufacturing: "Production yield",
  education: "Completion rate",
  human_resources: "Hiring duration",
  logistics: "On time delivery rate",
  it_services: "SLA breach rate",
  retail: "Gross profit",
  fintech: "Payment success rate",
};
function example(key: string) {
  const metric = sectors[key];
  return (
    "What is the " +
    (metric.startsWith("SLA") ? metric : metric.toLowerCase()) +
    "?"
  );
}
export function Top() {
  const [open, set] = useState(false);
  return (
    <header className="top">
      <a href="/">
        <Logo />
      </a>
      <nav className={open ? "expanded" : ""}>
        {links.map(([label, key]) => (
          <a key={key} href={"/#" + key} onClick={() => set(false)}>
            {label}
          </a>
        ))}
        <a href="/documentation">Docs</a>
      </nav>
      <Theme />
      <a href="/login">Sign in</a>
      <a className="primary" href="/signup">
        Get started <ArrowUpRight size={16} />
      </a>
      <button aria-label="Menu" className="burger" onClick={() => set(!open)}>
        <Menu size={17} />
      </button>
    </header>
  );
}
function Signal() {
  return (
    <svg
      className="signal"
      aria-hidden
      viewBox="0 0 1440 520"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id="wire">
          <stop stopColor="#E85002" stopOpacity="0" />
          <stop offset=".27" stopColor="#E85002" />
          <stop offset=".5" stopColor="#E85002" stopOpacity=".02" />
          <stop offset=".73" stopColor="#E85002" />
          <stop offset="1" stopColor="#E85002" stopOpacity="0" />
        </linearGradient>
      </defs>
      {Array.from({ length: 32 }, (_, i) => (
        <path
          key={i}
          stroke="url(#wire)"
          fill="none"
          opacity={0.23 + i * 0.008}
          d={
            "M-20 " +
            (40 + i * 12) +
            " C250 " +
            (530 - i * 6) +
            " 310 " +
            (80 + i * 11) +
            " 720 440 S1160 " +
            (60 + i * 12) +
            " 1460 " +
            (355 - i * 10)
          }
        />
      ))}
    </svg>
  );
}
export function Demo() {
  const [key, choose] = useState("healthcare"),
    [q, write] = useState("Show me the appointments."),
    [r, result] = useState<Result>(),
    [busy, wait] = useState(false),
    [err, error] = useState("");
  const [tableChoice, setTable] = useState("");
  async function run(question: string, choice?: string) {
    if (!choice) setTable("");
    wait(true);
    error("");
    write(question);
    result(undefined);
    try {
      const data = await api("demo", {
        source: key,
        question,
        choice,
        table_choice: choice && tableChoice ? tableChoice : undefined,
        request_id: crypto.randomUUID(),
      });
      if (choice && r?.append_table && data.choices) setTable(choice);
      result(data);
    } catch (e) {
      error(String(e));
    } finally {
      wait(false);
    }
  }
  return (
    <section className="studio" id="clarify">
      <div className="studioHead">
        <small>
          <Database size={15} /> LIVE DEMO · SYNTHETIC DATA
        </small>
        <select
          aria-label="Demo industry"
          disabled={busy}
          value={key}
          onChange={(e) => {
            choose(e.target.value);
            write(example(e.target.value));
            result(undefined);
            error("");
          }}
        >
          {Object.keys(sectors).map((k) => (
            <option key={k} value={k}>
              {k.replaceAll("_", " ")}
            </option>
          ))}
        </select>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          run(q);
        }}
      >
        <label>
          Ask in English.
          <input
            aria-label="Demo question"
            disabled={busy}
            required
            value={q}
            onChange={(e) => {
              write(e.target.value);
              result(undefined);
            }}
          />
        </label>
        <button className="primary" disabled={busy}>
          Run <ArrowRight size={16} />
        </button>
      </form>
      {err && <p role="alert">{err}</p>}
      {busy && <p aria-live="polite">Querying the demo database…</p>}
      {r?.choices && (
        <div>
          <p className="warn">{r.question}</p>
          <div className="row">
            {r.choices.map((x) => (
              <button key={x} onClick={() => run(q, x)}>
                {x}
              </button>
            ))}
          </div>
        </div>
      )}
      {r && !r.choices && <Output r={r} />}
      {!busy && !r && (
        <div className="row">
          <span>Try</span>
          <button onClick={() => run(example(key))}>{example(key)}</button>
          {key === "healthcare" && (
            <button
              onClick={() => run("How many appointments are there by region?")}
            >
              How many appointments are there by region?
            </button>
          )}
        </div>
      )}
    </section>
  );
}
export function Landing() {
  const [sector, pick] = useState("banking");
  return (
    <>
      <Top />
      <div className="intro" id="product">
        <Signal />
        <div className="headcopy">
          <small>
            <span className="beacon" /> INTELLIGENT DATABASE ANALYTICS
          </small>
          <h1>
            Your data. Your questions.
            <br />
            <em>Clear answers.</em>
          </h1>
          <p>
            Ask in everyday language. Resolve ambiguity before the query runs,
            then follow every number back to its SQL.
          </p>
          <div className="actions">
            <a className="primary" href="/signup">
              Create workspace <ArrowUpRight size={17} />
            </a>
            <a href="#clarify">
              Explore live demo <ArrowRight size={16} />
            </a>
          </div>
        </div>
      </div>
      <main className="marketing">
        <Demo />
        <section id="workflow">
          <small>01 / THE WORKFLOW</small>
          <h2>From a question to a result you can check.</h2>
          <div className="flow">
            {[Database, GitMerge, Braces, ChartColumn].map((Icon, i) => (
              <div key={i}>
                <Icon />
                <h3>{["Discover", "Clarify", "Compile", "Inspect"][i]}</h3>
                <p>
                  {
                    [
                      "Choose an approved source and inspect its relationships.",
                      "Ask “Show appointments” and choose what to measure.",
                      "Run a bound, read-only query against the selected schema.",
                      "Check the chart against the returned rows and review the parameters.",
                    ][i]
                  }
                </p>
              </div>
            ))}
          </div>
        </section>
        <section id="industries">
          <small>02 / INDUSTRIES</small>
          <h2>Ten different ways to explore.</h2>
          <div className="row">
            {Object.keys(sectors).map((k) => (
              <button
                key={k}
                className={k === sector ? "active" : ""}
                onClick={() => pick(k)}
              >
                {k.replaceAll("_", " ")}
              </button>
            ))}
          </div>
          <h3>{sectors[sector]}</h3>
          <a href="/signup">Start an analysis →</a>
        </section>
        <section className="grid md:grid-cols-2 gap-12">
          <div id="integrations">
            <Database />
            <h2>Bring the analysis to your data.</h2>
            <p>
              SQLite demo sources, operator-approved PostgreSQL columns and
              optional local inference through Ollama.
            </p>
          </div>
          <div id="security">
            <ShieldCheck />
            <h2>Review before execution.</h2>
            <p>
              Model proposals require confirmation. Inspect the measure, filters
              and grouping. Workspace access controls and read-only statements
              limit what can run.
            </p>
          </div>
        </section>
        <section id="integrations"><div><small>MODEL CONTEXT PROTOCOL</small><h2>Ask from your assistant</h2><p>Connect one source, choose what the assistant may do and review each request. When a question has multiple meanings, IntentSQL asks you to choose before it runs a query.</p><a href="/app/mcp">Open MCP integrations →</a></div></section><footer>
          <Logo />
          <a href="/documentation">Guide</a>
          <a href="/privacy">Privacy</a>
          <a href="/terms">Terms</a>
          <a href="/security">Security</a>
          <a href="/support">Support</a>
        </footer>
      </main>
    </>
  );
}
export function Auth({ mode }: { mode: string }) {
  const [msg, notice] = useState(""),
    [show, reveal] = useState(false),
    [busy, set] = useState(false),
    [value, update] = useState("");
  const signup = mode === "signup",
    login = mode === "login",
    invite = mode === "accept-invitation",
    recover = ["forgot-password", "account-recovery"].includes(mode);
  const [options, configure] = useState<{
    email: boolean;
    required: boolean;
    enabled: boolean;
  } | null>(null);
  useEffect(() => {
    if (signup || login || recover) {
      api("registration-options").then(configure).catch(() => {
        if (!login) notice("Could not load account settings. Refresh to retry.");
      });
    }
  }, [signup, login, recover]);
  const label = signup
    ? "Create workspace"
    : login
      ? "Sign in"
      : recover
        ? "Send recovery email"
        : mode.replaceAll("-", " ");
  async function send(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    set(true);
    notice("");
    const data = Object.fromEntries(new FormData(e.currentTarget));
    try {
      if (signup) {
        if (!data.email) delete data.email;
        const created = await api("register", data);
        if (created.verification_required) {
          notice("Check your email for a verification link.");
          return;
        }
      }
      if (login || signup) {
        await api("v1/auth/login", {
          username: data.username,
          password: data.password,
          code: data.code || "",
        });
        location.assign("/app/ask");
        return;
      }
      if (recover) {
        await api("recovery", data);
        notice("If your account is eligible, a link will arrive by email.");
        return;
      }
      await api("redeem/" + mode, {
        ...data,
        token: new URLSearchParams(location.hash.slice(1)).get("token"),
      });
      location.replace("/login");
    } catch (e) {
      notice(String(e));
    } finally {
      set(false);
    }
  }
  return (
    <>
      <Top />
      <main className="access">
        <small>INTENTSQL / ACCOUNT</small>
        <h2>{label}</h2>
        <form onSubmit={send}>
          {signup && (
            <label>
              Organization
              <input name="organization" required minLength={2} />
            </label>
          )}
          {(login || signup || invite) && (
            <label>
              Username
              <input
                name="username"
                autoComplete="username"
                required
                minLength={3}
              />
            </label>
          )}
          {signup && options && !options.email && options.enabled && (
            <p>Use your username to sign in. Save your password securely because email recovery is unavailable.</p>
          )}
          {signup && options && !options.enabled && <p>Registration is disabled on this server.</p>}
          {recover && options && !options.email && <p>Email recovery is unavailable on this server.</p>}
          {(signup || recover) && options?.email && (
            <label>
              Email {signup && !options.required && "· optional"}
              <input name="email" type="email" required={recover || options.required} />
            </label>
          )}
          {!recover && mode !== "verify-email" && (
            <>
              <label>
                Password
                <input
                  name="password"
                  value={value}
                  onChange={(e) => update(e.target.value)}
                  type={show ? "text" : "password"}
                  required
                  minLength={login ? 1 : 12}
                  autoComplete={login ? "current-password" : "new-password"}
                />
              </label>
              <label className="check">
                <input type="checkbox" onChange={() => reveal(!show)} /> Show
                password
              </label>
              {!login && <span>{value.length} characters · minimum 12</span>}
            </>
          )}
          {login && (
            <label>
              Authenticator code if enabled
              <input name="code" maxLength={6} inputMode="numeric" />
            </label>
          )}
          <button className="primary" disabled={busy || (signup && !options?.enabled) || (recover && !options?.email)}>
            {busy ? "Working…" : label}
          </button>
          <div role="status">{msg}</div>
        </form>
        {login && options?.email && <a href="/forgot-password">Forgot password?</a>}
        <p>
          <a href={login ? "/signup" : "/login"}>
            {login ? "Create an account" : "Return to sign in"} →
          </a>
        </p>
      </main>
    </>
  );
}
