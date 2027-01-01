"use client";
import Link from "next/link";
import {
  SourceLens,
  Connections,
  Heading,
  Overview,
  Profile,
  Directory,
  describe,
  suggestions,
  sourceName,
} from "./Studio";
import { Layers, Search } from "lucide-react";
import {
  Fragment,
  useLayoutEffect,
  useRef,
  useState,
  useEffect,
  FormEvent,
} from "react";
import useSWR, { mutate } from "swr";
import {
  ChartNoAxesColumn,
  SunMoon,
  ArrowUpRight,
  ArrowUp,
  Database,
  History,
  Bookmark,
  SquareTerminal,
  Users,
  Settings,
  BookOpen,
  LogOut,
  ShieldCheck,
  Activity,
  Sparkles,
  PanelsTopLeft,
} from "lucide-react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  Tooltip,
  XAxis,
  YAxis,
  CartesianGrid,
} from "recharts";
import { api, get, session, Job, Catalog, User } from "../lib/api";
import { Logo, Theme, Output } from "./UI";
import {
  DeleteAccount,
  Extra,
  SaveDocument,
  Security,
  Journey,
} from "./Modules";
import { usePathname } from "next/navigation";
import {
  Map,
  FileText,
  Calendar,
  ClipboardCheck,
  Terminal,
  Bell,
  Route,
  KeyRound,
  Library,
  HeartPulse,
  ChartPie,
} from "lucide-react";
export const paths: Record<string, string> = {
  Ask: "ask",
  Overview: "dashboard",
  Journey: "journey",
  Connections: "connections",
  Schema: "schema",
  Measures: "metrics",
  Glossary: "glossary",
  Quality: "data-quality",
  Clarifications: "clarifications",
  History: "query-history",
  Saved: "saved-queries",
  SQL: "sql-workbench",
  Reports: "reports",
  Dashboards: "dashboards",
  Schedules: "schedules",
  Notifications: "notifications",
  Team: "team",
  Audit: "audit",
  Settings: "settings",
  Guide: "guide",
  Organization: "organization",
  Visualizations: "visualizations",
};
export default function Page() {
  const { data: user, error } = useSWR<User | null>("v1/auth/me", get, {
    shouldRetryOnError: false,
  });
  if (error) return <main>Service unavailable. {String(error)}</main>;
  if (user === undefined) return <main aria-busy>Opening IntentSQL…</main>;
  if (!user)
    return (
      <main className="access">
        <h2>Session required</h2>
        <a className="primary" href="/login">
          Sign in
        </a>
      </main>
    );
  session(user.csrf);
  return <Workspace u={user} />;
}
function Workspace({ u }: { u: User }) {
  const path = usePathname();
  const page =
    Object.keys(paths).find((k) => "/app/" + paths[k] === path) || "Ask";
  const [source, choose] = useState(
      () => sessionStorage.getItem("source-" + u.id) || "",
    ),
    [id, open] = useState(
      () => new URLSearchParams(location.search).get("job") || "",
    ),
    [q, write] = useState(
      () => new URLSearchParams(location.search).get("draft") || "",
    ),
    [msg, notice] = useState(""),
    [busy, wait] = useState(false),
    [offset, skip] = useState(0);
  const sidebar = useRef<HTMLElement>(null);
  const scrollKey = "navigation-" + u.id;
  function remember() {
    const el = sidebar.current;
    if (el)
      sessionStorage.setItem(
        scrollKey,
        [el.scrollTop, el.scrollLeft].join(","),
      );
  }
  const admin = u.role === "admin";
  const groups: Record<string, string> = {
    Ask: "Analyze",
    Connections: "Data catalog",
    Dashboards: "Publish",
    Organization: "Workspace",
  };
  const nav: [string, typeof History][] = [
    ["Ask", SquareTerminal],
    ["Overview", PanelsTopLeft],
    ["Journey", Route],
    ["Clarifications", ClipboardCheck],
    ["History", History],
    ["Saved", Bookmark],
    ["SQL", Terminal],
    ["Visualizations", ChartPie],
    ["Connections", Database],
    ["Schema", Layers],
    ["Measures", BookOpen],
    ["Glossary", Library],
    ["Quality", HeartPulse],
    ["Dashboards", PanelsTopLeft],
    ["Reports", FileText],
    ["Schedules", Calendar],
    ["Organization", Users],
    ["Notifications", Bell],
  ];
  if (admin) nav.push(["Team", Users], ["Audit", Activity]);
  nav.push(["Guide", Map], ["Settings", Settings]);
  const { data: w, error: we } = useSWR("workspace", get, {
    refreshInterval: 10000,
  });
  useLayoutEffect(() => {
    const el = sidebar.current;
    const saved = sessionStorage.getItem(scrollKey);
    if (!el || !saved) return;
    const [top, left] = saved.split(",").map(Number);
    el.scrollTo({ top, left, behavior: "auto" });
  }, [scrollKey, w?.classic]);
  const { data: c, error: ce } = useSWR<Catalog>(
    source && w?.sources.includes(source) ? "catalog/" + source : null,
    get,
  );
  const [filter, setFilter] = useState("");
  function switchSource(key: string) {
    sessionStorage.setItem("source-" + u.id, key);
    choose(key);
    open("");
    write("");
    notice("");
    if (location.search) history.replaceState(history.state, "", path);
  }
  const { data: j, error: je } = useSWR<Job>(id ? "jobs/" + id : null, get, {
    refreshInterval: (d) =>
      d && ["running", "queued"].includes(d.state) ? 200 : 0,
    onSuccess: (d) => {
      if (!["running", "queued"].includes(d.state)) void mutate("workspace");
    },
  });
  const list = (
    {
      Clarifications:
        "jobs?summary=true&state=needs_clarification&offset=" + offset,
      Notifications: "inbox?offset=" + offset,
      History: "jobs?summary=true&offset=" + offset,
      Saved: "jobs?summary=true&saved=true&offset=" + offset,
      Team: "v1/admin/users",
      Audit: "v1/audit-logs",
      Settings: "sessions",
    } as Record<string, string>
  )[page];
  const { data: items, error: le } = useSWR(list || null, get);
  useEffect(() => {
    if (!w) return;
    if (!source) choose(w.sources[0]);
    else if (!w.sources.includes(source) && !id) {
      notice(
        "The previous source is unavailable. Select a database in Connections.",
      );
      choose(w.sources[0]);
    } else sessionStorage.setItem("source-" + u.id, source);
  }, [w, source, u.id, id]);
  useEffect(() => {
    if (j && j.source !== source) choose(j.source);
  }, [j]);
  const label = sourceName(w, source);
  const privateSource =
    source === "configured" ||
    source === "organization" ||
    source.startsWith("csv_");
  const first = (
    Object.values(c?.builtins || {})[0]?.table ||
    Object.keys(c?.tables || {})[0]
  )?.replaceAll("_", " ");
  const pending = j && ["running", "queued"].includes(j.state);
  async function act(fn: () => Promise<void>) {
    notice("");
    wait(true);
    try {
      await fn();
      await Promise.all([
        mutate("workspace"),
        mutate("catalog/" + source),
        list && mutate(list),
        id && mutate("jobs/" + id),
      ]);
    } catch (e) {
      notice(String(e));
    } finally {
      wait(false);
    }
  }
  function ask(text: string, choice?: string) {
    if (!choice && j?.state === "needs_clarification") {
      choice = j.result?.choices?.find(
        (x) => x.toLowerCase() === text.trim().toLowerCase(),
      );
      if (!choice) {
        notice("Choose a listed option, or select New question to start over.");
        return;
      }
      text = j.question;
    }
    act(async () => {
      const d = await api("jobs", {
        question: text,
        choice,
        source,
        prior:
          (j?.state === "completed" || !!choice) && j?.source === source
            ? id
            : null,
        request_id: crypto.randomUUID(),
      });
      open(d.id);
      void mutate(
        (key) =>
          typeof key === "string" &&
          (key.startsWith("jobs?") || key.startsWith("inbox?")),
      );
      history.replaceState(history.state, "", "/app/ask?job=" + d.id);
      write("");
    });
  }
  function form(path: string) {
    return (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      const f = e.currentTarget;
      act(async () => {
        await api(path, {
          ...Object.fromEntries(new FormData(f)),
          ...(path === "measures" ? { source } : {}),
        });
        f.reset();
        if (path === "password") location.reload();
        notice("Saved");
      });
    };
  }
  return (
    <div className="shell" data-page={page}>
      <aside
        aria-label="Workspace navigation"
        ref={sidebar}
        onScroll={() => {
          if (w) remember();
        }}
        onClickCapture={remember}
      >
        <Logo /><Link href="/app/mcp"><Terminal size={16}/> MCP integrations</Link>
        {u.operator && <a href="/operator/dashboard">Operator console</a>}
        {w?.classic && <a href="/app/retail">Retail conversations</a>}
        {nav.map(([n, I]) => (
          <Fragment key={n}>
            {groups[n] && <small className="sideLabel">{groups[n]}</small>}
            <Link
              prefetch={false}
              aria-current={page === n ? "page" : undefined}
              key={n}
              href={"/app/" + paths[n]}
              onClick={() => {
                skip(0);
                notice("");
              }}
              className={page === n ? "active" : ""}
            >
              <I size={17} />
              {n}
              {n === "Notifications" && w?.unread > 0 && (
                <span className="unread">
                  {w.unread >= 100 ? "99+" : w.unread}
                </span>
              )}
            </Link>
          </Fragment>
        ))}
        <button
          onClick={() =>
            act(async () => {
              await api("v1/auth/logout", {});
              location.href = "/";
            })
          }
        >
          <LogOut size={16} />
          Sign out
        </button>
      </aside>
      <main>
        <header>
          <b>{w?.name}</b>
          {w && (
            <span className={w.worker ? "connected" : "offline"}>
              {w.worker ? "Worker online" : "Worker offline"}
            </span>
          )}
          <span className="sourceTag">
            <Database size={15} /> Data source
          </span>
          <select
            aria-label="Data source"
            disabled={busy}
            value={source}
            onChange={(e) => {
              switchSource(e.target.value);
            }}
          >
            {w?.sources.map((s: string) => (
              <option value={s} key={s}>
                {sourceName(w, s)}
                {s.startsWith("csv_") ? " · " + s.slice(-5) : ""}
              </option>
            ))}
          </select>
          <Theme />
          <Link
            href="/app/settings"
            className="avatar"
            aria-label="Account settings"
            title={u.username + " · " + u.role}
          >
            {u.username.slice(0, 2).toUpperCase()}
          </Link>
        </header>
        <section>
          <Heading
            page={page}
            icon={nav.find(([n]) => n === page)?.[1] || Database}
          />
          {(we || ce || je || le || msg) && (
            <p role="alert">{String(we || ce || je || le || msg)}</p>
          )}
          {((!c && w?.sources.includes(source)) || !w || (list && !items)) &&
            !(we || ce || le) && <p aria-busy>Loading…</p>}
          {w && c && <Extra {...{ page, w, c, source, u }} />}
          {page === "Ask" && (
            <div className="askBoard">
              <div className="askCanvas">
                {w && !w.worker && (
                  <p className="warn">
                    Worker offline · queued requests will wait
                  </p>
                )}
                {j && (
                  <article className="analysis" data-state={j.state}>
                    <small>
                      {j.state.toUpperCase()} · {label}
                    </small>
                    <h2>{j.question}</h2>
                    {(pending || j.state === "needs_clarification") && (
                      <button
                        onClick={() =>
                          act(async () => {
                            await api("jobs/" + id, null, "DELETE");
                          })
                        }
                      >
                        Cancel
                      </button>
                    )}
                    {j.stage && pending && <p role="status">{j.stage}…</p>}
                    {j.result?.proposal ? (
                      <p className="interpretation">
                        {describe(j.result.proposal)}
                      </p>
                    ) : null}
                    {j.result?.intent && (
                      <p className="interpretation">
                        {describe(j.result.intent)}
                      </p>
                    )}
                    {j.result && j.state !== "needs_clarification" && (
                      <Output key={j.id} r={j.result} />
                    )}
                    {j.state === "needs_clarification" && j.result?.choices && (
                      <>
                        <h3 className="ideas">
                          <ClipboardCheck size={18} />
                          Clarification engine
                        </h3>
                        <p className="warn">{j.result.question}</p>
                        {j.result.partial && (
                          <p className="scopeNote">
                            Keeping{" "}
                            {describe({ ...j.result.partial, op: "records" })}
                          </p>
                        )}
                        <div className="row">
                          {j.result.choices.map((a) => (
                            <button
                              key={a}
                              disabled={busy}
                              onClick={() => ask(j.question, a)}
                            >
                              {a}
                            </button>
                          ))}
                        </div>
                      </>
                    )}
                    <div className="row">
                      {j.state === "completed" && (
                        <>
                          <a href={"/api/jobs/" + id + "/csv"}>Export CSV</a>
                          <button
                            onClick={() =>
                              act(async () => {
                                await api(
                                  "jobs/" + id,
                                  {
                                    title: j.saved
                                      ? ""
                                      : j.question.slice(0, 120),
                                  },
                                  "PATCH",
                                );
                              })
                            }
                          >
                            {j.saved ? "Unsave" : "Save"}
                          </button>
                        </>
                      )}
                      <button
                        disabled={busy}
                        onClick={() => switchSource(source)}
                      >
                        New question
                      </button>
                      <button
                        onClick={() => {
                          switchSource(source);
                          write(j.question);
                        }}
                      >
                        Edit
                      </button>
                    </div>
                    {j.state === "completed" && <SaveDocument job={j} />}
                  </article>
                )}
                {u.role === "viewer" && (
                  <article>
                    Viewer access allows shared dashboards. Ask a workspace
                    administrator for analyst access to run questions.
                  </article>
                )}
                {u.role !== "viewer" && w?.sources.includes(source) && (
                  <>
                    <form
                      className="composer"
                      onSubmit={(e) => {
                        e.preventDefault();
                        ask(q);
                      }}
                    >
                      <div className="context">
                        <Database size={16} />
                        <strong>{label}</strong>
                        {c && (
                          <span>
                            {Object.keys(c.tables).length} tables ·{" "}
                            {Object.keys(c.builtins).length +
                              Object.keys(c.metrics).length}{" "}
                            measures
                          </span>
                        )}
                      </div>
                      <textarea
                        required
                        aria-label="Question"
                        value={q}
                        onChange={(e) => write(e.target.value)}
                        onKeyDown={(event) => {
                          if (
                            (event.ctrlKey || event.metaKey) &&
                            event.key === "Enter" &&
                            !pending &&
                            !busy &&
                            q.trim()
                          ) {
                            event.preventDefault();
                            event.currentTarget.form?.requestSubmit();
                          }
                        }}
                        placeholder={
                          j?.state === "needs_clarification"
                            ? "Select an option above or type its exact label"
                            : j?.state === "completed"
                              ? "Ask a follow-up question about this result…"
                              : "Ask about " + source.replaceAll("_", " ") + "…"
                        }
                      />
                      <div className="row">
                        <button
                          className="primary"
                          disabled={busy || pending || !c || !q.trim()}
                        >
                          {j?.state === "needs_clarification"
                            ? "Apply choice"
                            : "Run query"}{" "}
                          <ArrowUp size={16} />
                        </button>
                        {w?.model &&
                          !privateSource &&
                          j?.state !== "needs_clarification" && (
                            <button
                              type="button"
                              disabled={!q || busy}
                              onClick={() =>
                                act(async () => {
                                  const x = await api("suggest", {
                                    question: q,
                                    source,
                                    request_id: crypto.randomUUID(),
                                  });
                                  write(x.question);
                                  notice(
                                    "Review suggestion before running · " + (x.provider || "AI") + " · " +
                                      Math.round(x.milliseconds) +
                                      " ms",
                                  );
                                })
                              }
                            >
                              <Sparkles size={15} />
                              Suggest with AI
                            </button>
                          )}
                      </div>
                    </form>
                    {first && j?.state !== "needs_clarification" && (
                      <>
                        <h3 className="ideas">
                          <Sparkles size={17} />
                          Suggested questions
                        </h3>
                        <div className="suggestions">
                          {c &&
                            suggestions(c, first).map((x) => (
                              <button
                                disabled={busy || pending}
                                key={x}
                                onClick={() => ask(x)}
                              >
                                {x}
                                <ArrowUpRight size={17} />
                              </button>
                            ))}
                        </div>
                        <a className="clarifyLink" href="/app/clarifications">
                          <ClipboardCheck size={17} />
                          Clarification engine{" "}
                          <span>Review open questions</span>
                          <ArrowUpRight size={15} />
                        </a>
                      </>
                    )}
                  </>
                )}
              </div>
              {c && (
                <SourceLens
                  key={source}
                  catalog={c}
                  label={label}
                  privateSource={privateSource}
                  disabled={
                    !!pending ||
                    busy ||
                    j?.state === "needs_clarification" ||
                    u.role === "viewer"
                  }
                  fill={(text) => {
                    open("");
                    history.replaceState(history.state, "", path);
                    write(text);
                    notice("");
                    requestAnimationFrame(() =>
                      document.querySelector("textarea")?.focus(),
                    );
                  }}
                />
              )}
            </div>
          )}
          {page === "Schema" && c && <Directory key={source} c={c} schema />}
          {page === "Connections" && w && (
            <Connections {...{ w, u, source }} select={switchSource} />
          )}
          {page === "Organization" && w && <Profile u={u} w={w} />}
          {page === "Overview" && w && c && <Overview {...{ w, c, source }} />}
          {page === "Measures" && (
            <>
              <p>
                Define an alias for an aggregate such as Count {first}. Use the
                alias in your question.
              </p>
              {admin && (
                <form className="metricForm" onSubmit={form("measures")}>
                  <input
                    required
                    name="label"
                    aria-label="Measure alias"
                    placeholder="Alias in lowercase"
                  />
                  <input
                    required
                    name="question"
                    placeholder={"Count " + first}
                  />
                  <button disabled={busy}>Add measure</button>
                </form>
              )}
              {c && <Directory c={c} key={source} />}
            </>
          )}
          {page === "Team" && admin && (
            <form className="memberForm" onSubmit={form("v1/admin/users")}>
              <h3>Create a member</h3>
              <input required name="username" placeholder="Username" />
              <input
                name="password"
                required
                type="password"
                minLength={12}
                placeholder="Initial password"
              />
              <select name="role">
                <option>analyst</option>
                <option>viewer</option>
                <option>admin</option>
              </select>
              <button disabled={busy}>Create user</button>
            </form>
          )}
          {page === "Settings" && (
            <>
              <div className="split">
                <form onSubmit={form("password")}>
                  <h3>Password</h3>
                  <input
                    required
                    type="password"
                    name="old"
                    placeholder="Current password"
                  />
                  <input
                    required
                    type="password"
                    minLength={12}
                    name="new"
                    placeholder="New password"
                  />
                  <button>Change password and sign out everywhere</button>
                </form>
                <article>
                  <h3>Authenticator</h3>
                  <Security u={u} />
                  <DeleteAccount />
                </article>
              </div>
              <h3>Active sessions</h3>
            </>
          )}
          {page === "Notifications" && (
            <small>{w?.unread >= 100 ? "99+" : w?.unread || 0} unread</small>
          )}
          {items && items.length > 0 && (
            <div className="directorySearch">
              <Search size={17} />
              <input
                aria-label="Filter this page"
                placeholder="Filter this page"
                type="search"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
              <small>{items.length} entries</small>
            </div>
          )}
          {items?.length === 0 && (
            <article className="empty">
              <BookOpen />
              <h3>
                {page === "Clarifications"
                  ? "No questions waiting"
                  : "No entries here yet"}
              </h3>
              <p>
                {page === "Saved"
                  ? "Select Save below a completed result to keep it here."
                  : page === "Clarifications"
                    ? "If a question needs a decision, you can resume it here."
                    : "New activity will appear here."}
              </p>
            </article>
          )}
          {items
            ?.filter((x: any) =>
              JSON.stringify(x).toLowerCase().includes(filter.toLowerCase()),
            )
            .map((x: any) => (
              <article className="entry" key={x.id || x.created}>
                {page === "Notifications" && (
                  <div className="row">
                    <small>
                      {x.read_at ? "Read" : "Unread"} ·{" "}
                      {new Date(x.updated * 1000).toLocaleString()}
                    </small>
                    {!x.read_at && (
                      <button
                        disabled={busy}
                        onClick={() =>
                          act(async () => {
                            await api("inbox/" + x.id + "/read", {});
                          })
                        }
                      >
                        Mark as read
                      </button>
                    )}
                  </div>
                )}
                {x.question ? (
                  <button
                    onClick={() => {
                      choose(x.source);
                      open(x.id);
                      sessionStorage.setItem("source-" + u.id, x.source);
                      location.assign("/app/ask?job=" + x.id);
                    }}
                  >
                    <span>
                      <small>
                        {sourceName(w, x.source)} ·{" "}
                        {new Date(
                          (x.created || x.updated) * 1000,
                        ).toLocaleString()}
                      </small>
                      <strong>{x.mcp_client && <small>MCP · </small>}{x.saved || x.question}</strong>
                    </span>
                    <span className="state">
                      {x.state.replaceAll("_", " ")}
                    </span>
                    <ArrowUpRight size={17} />
                  </button>
                ) : x.username ? (
                  <div className="row">
                    <span>{x.username + " · " + x.role}</span>
                    {x.role !== "admin" &&
                      [true, false].map((s) => (
                        <button
                          className={s ? "critical" : ""}
                          key={String(s)}
                          onClick={() =>
                            act(async () => {
                              await api(
                                "team/" + x.id,
                                { suspended: s },
                                "PATCH",
                              );
                              notice(s ? "Suspended" : "Restored");
                            })
                          }
                        >
                          {s ? "Suspend" : "Restore"}
                        </button>
                      ))}
                  </div>
                ) : x.action ? (
                  <div className="auditLine">
                    <Activity size={16} />
                    <b>{x.action.replaceAll("_", " ")}</b>
                    <span>{x.object_id}</span>
                    <time>{new Date(x.created * 1000).toLocaleString()}</time>
                  </div>
                ) : (
                  <button
                    className="critical"
                    onClick={() =>
                      act(async () => {
                        await api("sessions/" + x.id, null, "DELETE");
                        if (x.current) location.reload();
                      })
                    }
                  >
                    Revoke {x.current ? "current" : ""} session · expires{" "}
                    {new Date(x.expires * 1000).toLocaleString()}
                  </button>
                )}
              </article>
            ))}
          {(list?.startsWith("jobs") || page === "Notifications") && (
            <div className="row">
              <button disabled={!offset} onClick={() => skip(offset - 20)}>
                Previous
              </button>
              <button
                disabled={items?.length !== 20}
                onClick={() => skip(offset + 20)}
              >
                Next
              </button>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
