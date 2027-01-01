"use client";
import { useState } from "react";
import {
  ArrowUpRight,
  Database,
  Search,
  FileSpreadsheet,
  Layers,
  Check,
  Table2,
  ArrowRight,
  CircleHelp,
  BookOpen,
  Building2,
  ShieldCheck,
  CheckCircle2,
  Clock3,
} from "lucide-react";
import { api, Catalog, User, Job } from "../lib/api";
import { mutate } from "swr";
import Link from "next/link";

const pages: Record<string, [string, string]> = {
  Ask: [
    "Ask IntentSQL",
    "Start with a question. Review how it was interpreted before relying on the result.",
  ],
  Journey: [
    "Getting started",
    "Follow the steps from selecting a source to sharing your first report.",
  ],
  Organization: ["Organization", "Your team and its data access boundary."],
  Connections: [
    "Data connections",
    "Bring in company records or choose a sample database.",
  ],
  Overview: [
    "Workspace overview",
    "Your activity across sources and the catalog currently in use.",
  ],
  Schema: [
    "Schema explorer",
    "Find a table and inspect its fields, keys and relationships.",
  ],
  Measures: [
    "Business metrics",
    "Define a reusable calculation for this source.",
  ],
  Glossary: ["Business glossary", "Find out how each measure is calculated."],
  Quality: [
    "Data quality",
    "Inspect record counts, missing values and broken references.",
  ],
  Clarifications: [
    "Clarification inbox",
    "Open an unfinished question to choose a measure or review a proposed calculation.",
  ],
  History: [
    "Query history",
    "Revisit your questions, results and interpretations.",
  ],
  Saved: ["Saved queries", "Return to a bookmarked result or ask a follow-up."],
  SQL: [
    "SQL workbench",
    "Inspect the read-only SQL compiled for a completed analysis.",
  ],
  Visualizations: [
    "Visualizations",
    "Explore charts and results from your recent questions.",
  ],
  Dashboards: [
    "Dashboards",
    "Review saved results and dashboards shared with your team.",
  ],
  Reports: ["Reports", "Inspect and print completed analyses."],
  Schedules: [
    "Schedules",
    "Check daily and weekly runs. Results appear in your query history.",
  ],
  Notifications: [
    "Notifications",
    "Track results and questions that need your attention.",
  ],
  Team: [
    "Team access",
    "Invite teammates and manage their access to this workspace.",
  ],
  Audit: [
    "Audit trail",
    "Review changes to the workspace in chronological order.",
  ],
  Settings: [
    "Account settings",
    "Manage sign-in, authentication and active sessions.",
  ],
  Guide: ["Workspace guide", "Learn the steps for a verified analysis."],
};

export function Heading({
  page,
  icon: Icon,
}: {
  page: string;
  icon: typeof Database;
}) {
  const [title, lead] = pages[page] || [page, ""];
  return (
    <div className="pageHeading">
      <div className="pageIcon">
        <Icon size={23} />
      </div>
      <div>
        <h2>{title}</h2>
        <p>{lead}</p>
      </div>
      {[
        "Overview",
        "Saved",
        "Clarifications",
        "Reports",
        "History",
        "Visualizations",
        "SQL",
        "Dashboards",
        "Schedules",
      ].includes(page) && (
        <Link className="primary shortcut" href="/app/ask">
          New question <ArrowUpRight size={15} />
        </Link>
      )}
    </div>
  );
}
export function sourceName(w: any, key: string) {
  return (
    w?.private?.find((s: any) => s.id === key)?.name?.replaceAll("_", " ") ||
    (key.startsWith("csv_") ? "Previous import" : key.replaceAll("_", " "))
  );
}
export function Connections({
  w,
  u,
  source,
  select,
}: {
  w: any;
  u: User;
  source: string;
  select: (s: string) => void;
}) {
  const [busy, setBusy] = useState(false),
    [msg, set] = useState(""),
    [remove, confirm] = useState("");
  async function action(run: () => Promise<void>) {
    setBusy(true);
    set("");
    try {
      await run();
    } catch (e) {
      set(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="split">
        <article>
          <small>Organization sources</small>
          <h3>{w.name}</h3>
          {!w.private.length && (
            <p>
              No private sources connected. A workspace administrator can import
              a CSV or configure a live database.
            </p>
          )}
          {w.private.map((d: any) => (
            <div className="sourceEntry" key={d.id}>
              <button
                aria-pressed={source === d.id}
                onClick={() => select(d.id)}
              >
                <Database size={17} />
                <span>
                  {sourceName(w, d.id)}
                  <small>
                    {d.created
                      ? d.records.toLocaleString() +
                        " rows · " +
                        new Date(d.created * 1000).toLocaleString()
                      : "Read-only · live"}
                  </small>
                </span>
                {source === d.id && <Check size={16} />}
              </button>
              {u.role === "admin" && d.created && (
                <button disabled={busy} onClick={() => confirm(d.id)}>
                  Remove
                </button>
              )}
              {remove === d.id && (
                <div className="row">
                  <p>
                    Remove this import for everyone? Previous query results will
                    remain.
                  </p>
                  <button onClick={() => confirm("")}>Keep</button>
                  <button
                    className="critical"
                    disabled={busy}
                    onClick={() =>
                      action(async () => {
                        await api("sources/" + d.id, null, "DELETE");
                        const next = await mutate("workspace");
                        if (source === d.id) select(next.sources[0]);
                        confirm("");
                        set("Import removed.");
                      })
                    }
                  >
                    Confirm removal
                  </button>
                </div>
              )}
            </div>
          ))}
          <details>
            <summary>Connect a live database</summary>
            <p>
              Give your server operator this workspace ID. They can map a
              read-only PostgreSQL or SQLite connection to it using
              ORGANIZATION_SOURCES and approve individual columns. Credentials
              stay on the server.
            </p>
            <code>{u.workspace}</code>
            <p>
              After configuration, refresh this page and choose Organization
              database. Queries run against the live source.
            </p>
          </details>
        </article>
        {u.role === "admin" && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget;
              const data = new FormData(form);
              action(async () => {
                const file = data.get("file") as File;
                if (file.size > 1500000)
                  throw Error("Choose a CSV of 1.5 MB or less.");
                const r = await api("sources", {
                  table: data.get("table"),
                  csv_text: await file.text(),
                });
                await mutate("workspace");
                select(r.id);
                form.reset();
                set(
                  "Imported " +
                    r.records +
                    " records. Review the schema before asking questions.",
                );
              });
            }}
          >
            <h3>
              <FileSpreadsheet size={20} /> Import a CSV
            </h3>
            <label>
              Table name
              <input
                name="table"
                placeholder="invoices"
                required
                minLength={2}
                maxLength={48}
              />
            </label>
            <label>
              CSV file
              <input name="file" type="file" required accept=".csv,text/csv" />
            </label>
            <p>
              UTF-8 with a header row. Up to 20,000 rows and 1.5 MB. Remove
              sensitive fields. Every import creates a new encrypted snapshot
              for your workspace.
            </p>
            <button className="primary" disabled={busy}>
              {busy ? "Working…" : "Import and select"}
            </button>
          </form>
        )}
      </div>
      {msg && (
        <div role="status" className="receipt">
          {msg} <Link href="/app/schema">View schema →</Link>
        </div>
      )}
      <h3>Available databases</h3>
      <div className="sourceGrid">
        {w.sources
          .filter((key: string) => !w.private.some((d: any) => key === d.id))
          .map((key: string) => (
            <button
              key={key}
              onClick={() => select(key)}
              aria-pressed={key === source}
            >
              <Database size={17} />
              <span>
                {sourceName(w, key)}
                <small>{key === "configured" ? "Live" : "Sample"}</small>
              </span>
              {key === source && <Check size={16} />}
            </button>
          ))}
      </div>
    </>
  );
}

export function Directory({
  c,
  schema = false,
}: {
  c: Catalog;
  schema?: boolean;
}) {
  const [filter, set] = useState("");
  const entries = Object.entries(
    schema ? c.tables : { ...c.builtins, ...c.metrics },
  ).filter(([k, v]) =>
    (k + " " + JSON.stringify(v))
      .replaceAll("_", " ")
      .toLowerCase()
      .includes(filter.toLowerCase().trim()),
  );
  return (
    <>
      <div className="directorySearch">
        <Search size={17} />
        <input
          type="search"
          aria-label="Search catalog"
          placeholder={schema ? "Find a table or field" : "Find a measure"}
          value={filter}
          onChange={(e) => set(e.target.value)}
        />
        <small>{entries.length} found</small>
      </div>
      <div className="directory">
        {entries.map(([k, v]: [string, any]) =>
          schema ? (
            <details key={k}>
              <summary>
                <Table2 size={16} />
                {k.replaceAll("_", " ")}
                <small>{Object.keys(v.columns).length} fields</small>
              </summary>
              {Object.entries(v.columns).map(([n, t]) => (
                <div className="fieldLine" key={n}>
                  <span>
                    {n}
                    {v.keys.includes(n) && " · PK"}
                  </span>
                  <code>{String(t)}</code>
                </div>
              ))}
              {v.links.map((x: string) => (
                <p key={x}>References {x}</p>
              ))}
            </details>
          ) : (
            <article key={k}>
              <small>
                {v.table} · {v.op}
              </small>
              <h3>{k}</h3>
              <p>{describe(v)}</p>
              <Link
                href={
                  "/app/ask?draft=" +
                  encodeURIComponent("What is the " + k + "?")
                }
              >
                Ask about this measure ↗
              </Link>
            </article>
          ),
        )}
      </div>
      {!entries.length && (
        <p>No matching entries. Check the source or change your search.</p>
      )}
    </>
  );
}
export function describe(v: any) {
  const read = (text: string) => text?.replaceAll("_", " ");
  const ops: Record<string, string> = {
    count: "Count records",
    sum: "Sum",
    avg: "Average",
    min: "Minimum",
    max: "Maximum",
    missing: "Count missing values for",
    percent: "Percentage flagged",
    ratio: "Ratio of totals for",
  };
  return [
    ops[v.op] || v.op,
    read(v.column),
    v.denominator ? "divided by " + read(v.denominator) + " × 100" : "",
    "in",
    read(v.table),
    v.filter
      ? "where " +
        read(v.filter) +
        " " +
        (v.comparison_op || "=") +
        " " +
        v.value
      : "",
    v.group
      ? "by " + (v.parent ? read(v.parent) + " " : "") + read(v.group)
      : "",
    v.period === "custom"
      ? v.start + " to " + v.end + " (exclusive)"
      : v.period
        ? read(v.period)
        : "",
    v.limit ? v.direction + " " + v.limit : "",
  ]
    .filter(Boolean)
    .join(" ");
}
export function Profile({ u, w }: { u: User; w: any }) {
  return (
    <div className="split">
      <article>
        <Building2 />
        <h3>{w.name}</h3>
        <p>Workspace ID</p>
        <code>{u.workspace}</code>
        <div className="row">
          <Link href="/app/connections">
            {w.private.length} organization sources →
          </Link>
        </div>
      </article>
      <article>
        <ShieldCheck />
        <h3>{u.username}</h3>
        <p>
          {u.role} · {u.mfa ? "Authenticator enabled" : "Password sign-in"}
        </p>
        <div className="row">
          {u.role === "admin" && <Link href="/app/team">Manage members →</Link>}
          <Link href="/app/settings">Security settings →</Link>
        </div>
      </article>
    </div>
  );
}
export function Overview({
  w,
  c,
  source,
}: {
  w: any;
  c: Catalog;
  source: string;
}) {
  const counts = Object.entries(w.counts) as [string, number][];
  const total = counts.reduce((s, [, v]) => s + v, 0);
  return (
    <>
      <div className="stats">
        {Object.entries({
          "Total questions": total,
          Completed: w.counts.completed || 0,
          "Need clarification": w.counts.needs_clarification || 0,
          Unread: w.unread,
        }).map(([k, v]) => (
          <article key={k}>
            <small>{k}</small>
            <h2>{String(v)}</h2>
          </article>
        ))}
      </div>
      <div className="split">
        <article>
          <h3>Question outcomes</h3>
          {!total && <p>Your first analysis will appear here.</p>}
          {counts.map(([k, v]) => (
            <div key={k}>
              <div className="fieldLine">
                {k.replaceAll("_", " ")}
                <b>{v}</b>
              </div>
              <progress value={v} max={total} />
            </div>
          ))}
        </article>
        <article>
          <small>Current source</small>
          <h3>{sourceName(w, source)}</h3>
          {Object.entries({
            schema: Object.keys(c.tables).length + " tables",
            metrics:
              Object.keys({ ...c.builtins, ...c.metrics }).length + " measures",
            connections: w.sources.length + " sources",
          }).map(([path, label]) => (
            <Link className="step" key={path} href={"/app/" + path}>
              {label}
              <ArrowRight size={15} />
            </Link>
          ))}
        </article>
      </div>
    </>
  );
}
export function suggestions(c: Catalog, first: string) {
  const labels = Object.keys({ ...c.builtins, ...c.metrics });
  const fields = Object.entries(
    c.tables[first.replaceAll(" ", "_")]?.columns || {},
  );
  const number = fields.find(
    ([k, t]) =>
      !/(^|_)id$/.test(k) && /INTEGER|NUMERIC|REAL|FLOAT|DECIMAL/.test(t),
  );
  const group = fields.find(([, t]) => /TEXT|CHAR/.test(t));
  const questions = [
    "How many " + first + " are there?",
    ...labels.map((label) =>
      ["net sales", "shipment delays", "treatment costs"].includes(label)
        ? "Show me the " + label + " for all records."
        : "What is the " + label + "?",
    ),
  ];
  if (number)
    questions.push(
      "What is the total " +
        number[0].replaceAll("_", " ") +
        " for " +
        first +
        "?",
    );
  if (group)
    questions.push(
      "How many " +
        first +
        " are there by " +
        group[0].replaceAll("_", " ") +
        "?",
    );
  return questions.slice(0, 3);
}

export function SourceLens({
  catalog,
  label,
  privateSource,
  fill,
  disabled,
}: {
  catalog: Catalog;
  label: string;
  privateSource: boolean;
  fill: (s: string) => void;
  disabled: boolean;
}) {
  const [view, change] = useState("Tables");
  const [query, search] = useState("");
  const list =
    view === "Tables"
      ? catalog.tables
      : { ...catalog.builtins, ...catalog.metrics };
  const keys = Object.keys(list).filter((k) =>
    k.replaceAll("_", " ").toLowerCase().includes(query.toLowerCase().trim()),
  );
  return (
    <div className="lens">
      <small>
        {privateSource ? "Organization records" : "Sample database"}
      </small>
      <h3>
        <Database size={18} />
        {label}
      </h3>
      <div className="switcher">
        {["Tables", "Measures"].map((n) => (
          <button
            key={n}
            aria-pressed={view === n}
            onClick={() => {
              change(n);
              search("");
            }}
          >
            {n}
          </button>
        ))}
      </div>
      <div className="directorySearch">
        <Search size={14} />
        <input
          aria-label="Search source"
          value={query}
          onChange={(e) => search(e.target.value)}
          placeholder={"Find " + view.toLowerCase()}
        />
      </div>
      <div className="lensItems">
        {keys.map((k) => (
          <button
            key={k}
            disabled={disabled}
            onClick={() =>
              fill(
                view === "Tables"
                  ? "Show " + k.replaceAll("_", " ")
                  : "What is the " + k + "?",
              )
            }
          >
            {view === "Tables" ? <Table2 size={15} /> : <BookOpen size={15} />}
            <span>{k.replaceAll("_", " ")}</span>
            {view === "Tables" && (
              <small>{Object.keys(catalog.tables[k].columns).length}</small>
            )}
          </button>
        ))}
        {!keys.length && <p>No matching {view.toLowerCase()}.</p>}
      </div>
      <Link
        className="lensLink"
        href={view === "Tables" ? "/app/schema" : "/app/metrics"}
      >
        {view === "Tables" ? "Explore schema" : "Manage measures"}
        <ArrowUpRight size={14} />
      </Link>
    </div>
  );
}
