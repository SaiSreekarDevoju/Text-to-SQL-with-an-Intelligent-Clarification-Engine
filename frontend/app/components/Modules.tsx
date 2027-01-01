"use client";
import { useState } from "react";
import useSWR from "swr";
import { api, get, User, Job, Catalog } from "../lib/api";
import { Directory } from "./Studio";
import { Output } from "./UI";
export function Journey() {
  return (
    <div className="journey">
      {[
        [
          "connections",
          "Select a database",
          "Import company records or pick a sample database.",
        ],
        ["schema", "Review the schema", "Check field types and parent keys."],
        [
          "metrics",
          "Define a measure",
          "Choose a catalog definition or create a workspace alias.",
        ],
        [
          "data-quality",
          "Check coverage",
          "Look for missing fields and broken relationships.",
        ],
        [
          "ask",
          "Ask and clarify",
          "Try a measure, confirm the interpretation, then group the result.",
        ],
        [
          "sql-workbench",
          "Verify the evidence",
          "Compare rows against the compiled query.",
        ],
        ["reports", "Report", "Create a report from a completed analysis."],
      ].map(([path, title, body], i) => (
        <a className="step" href={"/app/" + path} key={path}>
          <small>0{i + 1}</small>
          <div>
            <b>{title}</b>
            <p>{body}</p>
          </div>
          →
        </a>
      ))}
    </div>
  );
}
function Form({
  path,
  children,
  label,
}: {
  path: string;
  children: React.ReactNode;
  label: string;
}) {
  const [message, set] = useState("");
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        const f = e.currentTarget;
        try {
          await api(path, Object.fromEntries(new FormData(f)));
          if (path === "account/delete") {
            location.assign("/");
            return;
          }
          f.reset();
          set("Saved");
        } catch (e) {
          set(String(e));
        }
      }}
    >
      {children}
      <button className={path === "account/delete" ? "critical" : "primary"}>
        {label}
      </button>
      <span role="status">{message}</span>
    </form>
  );
}
export function SaveDocument({ job }: { job: Job }) {
  return (
    <details>
      <summary>Reports and schedules</summary>
      <Form path="library" label="Create">
        <input type="hidden" name="job" value={job.id} />
        <label>
          Title
          <input
            name="title"
            required
            maxLength={120}
            defaultValue={job.question.slice(0, 120)}
          />
        </label>
        <select aria-label="Type" name="kind">
          <option value="report">Report</option>
          <option value="dashboard">Dashboard tile</option>
          <option value="daily">Run every 24 hours</option>
          <option value="weekly">Run every 7 days</option>
        </select>
      </Form>
    </details>
  );
}
export function Security({ u }: { u: User }) {
  const [secret, set] = useState(""),
    [message, notice] = useState("");
  if (u.mfa) return <p>Authenticator enabled</p>;
  return (
    <article>
      <h3>Two-step verification</h3>
      {!secret ? (
        <button
          onClick={async () => {
            try {
              set((await api("mfa/start", {})).secret);
            } catch (e) {
              notice(String(e));
            }
          }}
        >
          Set up authenticator
        </button>
      ) : (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api(
                "mfa/confirm",
                Object.fromEntries(new FormData(e.currentTarget)),
              );
              location.assign("/login");
            } catch (e) {
              notice(String(e));
            }
          }}
        >
          <p>
            Enter this secret manually in your authenticator. Keep it private.
          </p>
          <code>{secret}</code>
          <label>
            Six-digit code
            <input name="code" required pattern="[0-9]{6}" />
          </label>
          <button>Enable and sign out</button>
        </form>
      )}
      <div role="status">{message}</div>
    </article>
  );
}
function ResultLink({ id }: { id: string }) {
  const { data, error } = useSWR<Job>("jobs/" + id, get);
  return error ? (
    <p>{String(error)}</p>
  ) : data?.result ? (
    <Output r={data.result} />
  ) : (
    <p>Loading result…</p>
  );
}
function Library({ page }: { page: string }) {
  const { data, error, mutate } = useSWR<any[]>("library", get);
  const [msg, set] = useState("");
  const team = useSWR<any[]>(
    page === "Dashboards" ? "team-dashboards" : null,
    get,
  );
  const list = data?.filter((d) =>
    page === "Schedules"
      ? ["weekly", "daily"].includes(d.kind)
      : page.toLowerCase() === d.kind + "s",
  );
  return (
    <>
      {page === "Reports" && (
        <button onClick={() => window.print()} disabled={!list?.length}>
          Print reports
        </button>
      )}
      <p>
        {String(
          error ||
            msg ||
            (!list
              ? "Loading…"
              : !list.length
                ? "Open a completed analysis and select Reports and schedules."
                : ""),
        )}
      </p>
      <div className={"library " + page}>
        {list?.map((d) => (
          <article key={d.id}>
            <small>
              {d.kind} · {d.source}
            </small>
            <h3>{d.title}</h3>
            <p>{d.question}</p>
            {page === "Schedules" ? (
              <p>
                Next due{" "}
                {new Date(
                  (d.created + (d.kind === "daily" ? 86400 : 604800)) * 1000,
                ).toLocaleString()}
              </p>
            ) : (
              <ResultLink id={d.job} />
            )}
            {d.kind === "dashboard" &&
              !["configured", "organization"].includes(d.source) &&
              !d.source.startsWith("csv_") && (
                <>
                  <p>
                    {d.shared
                      ? "Visible to all workspace members"
                      : "Only you can see this dashboard."}
                  </p>
                  <button
                    onClick={async () => {
                      try {
                        await api(
                          "library/" + d.id,
                          { shared: !d.shared },
                          "PATCH",
                        );
                        await mutate();
                      } catch (e) {
                        set(String(e));
                      }
                    }}
                  >
                    {d.shared ? "Stop sharing" : "Share results with workspace"}
                  </button>
                </>
              )}
            <details>
              <summary>Manage</summary>
              <button
                className="critical"
                onClick={async () => {
                  try {
                    await api("library/" + d.id, null, "DELETE");
                    await mutate();
                  } catch (e) {
                    set(String(e));
                  }
                }}
              >
                Remove {d.kind}
              </button>
            </details>
          </article>
        ))}
      </div>
      {page === "Dashboards" && (
        <>
          <h3>Shared with you</h3>
          {team.error && <p role="alert">{String(team.error)}</p>}
          {team.data?.length === 0 && (
            <p>No team dashboards have been shared yet.</p>
          )}
          {team.data?.map((d) => (
            <article key={d.id}>
              <small>{d.source} · Workspace dashboard</small>
              <h3>{d.title}</h3>
              <Output r={{ ...d.result, intent: { op: d.operation } }} />
            </article>
          ))}
        </>
      )}
    </>
  );
}
function Quality({ source }: { source: string }) {
  const { data, error, mutate } = useSWR("quality/" + source, get);
  if (error) return <p role="alert">{String(error)}</p>;
  if (!data) return <p>Checking integrity…</p>;
  return (
    <>
      <p>
        Checked {new Date(data.checked * 1000).toLocaleString()} ·{" "}
        {data.broken_links} broken references
      </p>
      <button onClick={() => mutate()}>Check again</button>
      <div className="qualityGrid">
        {data.tables.map((t: any) => (
          <article key={t.table}>
            <b>
              {t.table} · {t.rows} rows
            </b>
            <p>
              {Object.entries(t.nulls)
                .map(
                  ([field, count]) => field + " missing in " + count + " rows",
                )
                .join(", ") || "No missing values"}
            </p>
          </article>
        ))}
      </div>
    </>
  );
}
function Workbench({ page }: { page: string }) {
  const [active, pick] = useState("");
  const [msg, set] = useState("");
  const recent = useSWR<Job[]>("jobs?summary=true&state=completed", get);
  const key = active || recent.data?.[0]?.id;
  const { data, error } = useSWR<Job>(key ? "jobs/" + key : null, get);
  if (error || recent.error)
    return <p role="alert">{String(error || recent.error)}</p>;
  if (!recent.data?.length)
    return (
      <article className="empty">
        <h3>{recent.data ? "No completed queries yet" : "Loading results…"}</h3>
        <a href="/app/ask">Ask a question →</a>
      </article>
    );
  return (
    <div className="bench">
      <label className="mobileResult">
        Recent results
        <select
          value={key}
          onChange={(e) => {
            pick(e.target.value);
            set("");
          }}
        >
          {recent.data.map((j) => (
            <option key={j.id} value={j.id}>
              {j.question}
            </option>
          ))}
        </select>
      </label>
      <div className="queryList">
        <small>Recent results</small>
        {recent.data.map((j) => (
          <button
            key={j.id}
            aria-pressed={j.id === key}
            onClick={() => {
              pick(j.id);
              set("");
            }}
          >
            {j.question}
          </button>
        ))}
      </div>
      <article>
        <h3>{data?.question}</h3>
        {page === "SQL" && data?.result && (
          <>
            <pre className="sqlText">{data.result.sql}</pre>
            <div className="row">
              <button
                onClick={() =>
                  navigator.clipboard
                    .writeText(data.result?.sql || "")
                    .then(() => set("Copied"))
                    .catch((e) => set(String(e)))
                }
              >
                Copy SQL
              </button>
              <span role="status">{msg}</span>
            </div>
          </>
        )}
        {data?.result && <Output key={key} r={data.result} />}
      </article>
    </div>
  );
}
export function Extra({
  page,
  w,
  c,
  source,
  u,
}: {
  page: string;
  w: any;
  c: Catalog;
  source: string;
  u: User;
}) {
  if (page === "Guide" || page === "Journey") return <Journey />;
  if (page === "Team")
    return (
      <details>
        <summary>Invite a teammate</summary>
        <Form path="invitations" label="Create invitation">
          <label>
            Email
            <input name="email" required type="email" />
          </label>
          <select name="role" aria-label="Invitation role">
            <option>analyst</option>
            <option>viewer</option>
          </select>
        </Form>
      </details>
    );
  if (page === "Quality")
    return ["configured", "organization"].includes(source) ? (
      <article>
        Full scans are disabled on live databases. Review approved fields in{" "}
        <a href="/app/schema">Schema</a>.
      </article>
    ) : (
      <Quality source={source} />
    );
  if (page === "Glossary") return <Directory c={c} />;
  if (page === "SQL" || page === "Visualizations")
    return <Workbench page={page} />;
  if (["Reports", "Dashboards", "Schedules"].includes(page))
    return <Library page={page} />;
  return null;
}

export function DeleteAccount() {
  return (
    <details>
      <summary>Delete account</summary>
      <p>
        Deletion removes your jobs, reports, sessions and conversation history.
        This cannot be undone.
      </p>
      <Form label="Permanently delete my account" path="account/delete">
        <label>
          Password
          <input name="password" type="password" required />
        </label>
        <label>
          Type DELETE to confirm
          <input name="confirm" required pattern="DELETE" />
        </label>
      </Form>
    </details>
  );
}
