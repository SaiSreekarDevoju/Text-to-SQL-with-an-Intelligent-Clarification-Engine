"use client";
import { useState, useEffect } from "react";
import { usePathname } from "next/navigation";
import Link from "next/link";
import useSWR from "swr";
import { api, get, session } from "../lib/api";
import { Theme, Logo } from "./UI";
import { Cable, Activity, Blocks, KeyRound } from "lucide-react";
export default function McpCenter() {
  const path = usePathname(),
    operator = path.startsWith("/operator"),
    base = operator ? "/operator/mcp" : "/app/mcp",
    page = path.slice(base.length + 1) || "overview";
  const pages = operator
    ? "overview clients tools activity security monitoring settings"
    : "overview connect clients tools permissions activity playground documentation";
  const { data: user } = useSWR("v1/auth/me", get);
  const { data: w } = useSWR(user ? "workspace" : null, get);
  const {
    data: d,
    error,
    mutate,
  } = useSWR(user ? "mcp/overview?operator=" + operator : null, get, {
    refreshInterval: 15000,
    shouldRetryOnError: false,
  });
  const [source, S] = useState("retail"),
    [name, N] = useState("Analytics assistant"),
    [scopes, F] = useState([
      "databases:read",
      "schema:read",
      "analysis:create",
      "analysis:read",
      "clarification:write",
    ]),
    [secret, K] = useState(""),
    [search, Q] = useState(""),
    [busy, B] = useState(false),
    [message, M] = useState(""),
    [client, C] = useState(""),
    [tool, T] = useState("ask_data"),
    [args, A] = useState(
      JSON.stringify(
        { question: "Show me last month's best customers" },
        null,
        2,
      ),
    ),
    [result, R] = useState<any>(null);
  useEffect(() => {
    if (user === null) location.replace("/login");
    if (user) session(user.csrf);
  }, [user]);
  if (!d)
    return (
      <main className="internal">
        <h2>
          {error
            ? "Access unavailable. Check your account and operator MFA."
            : "Opening integrations…"}
        </h2>
        <a href="/app/ask">Workspace</a>
      </main>
    );
  const active = d.clients.filter(
      (x: any) => !x.revoked && x.expires * 1000 > Date.now(),
    ),
    local = active.filter((x: any) => x.mode !== "OAuth"),
    selected = local.find((x: any) => x.id === client) || local[0];
  const link = (p: string) => base + (p === "overview" ? "" : "/" + p);
  async function act(fn: () => Promise<void>) {
    B(true);
    M("");
    try {
      session(user.csrf);
      await fn();
      await mutate();
    } catch (e: any) {
      M(e.message);
    } finally {
      B(false);
    }
  }
  function play(n: string, a: any) {
    return act(async () => {
      R(
        await api("mcp/play", {
          name: n,
          arguments: a,
          client_id: selected.id,
        }),
      );
    });
  }
  const guide = (
    <article>
      <h3>Connect an assistant</h3>
      {d.machine ? <>
        <p>Use a confidential service client. Save the ID and secret in your server’s secret manager. Send them with HTTP Basic authentication to the token endpoint.</p>
        <pre>{new URL(d.endpoint).origin}/api/mcp/token</pre>
        <p>POST a URL-encoded form with grant_type=client_credentials and resource set to the MCP URL below. Optional scope values are space-separated. Send the access token as a Bearer header. Renew after five minutes or when it expires.</p>
        <button type="button" disabled={busy} onClick={()=>act(async()=>{
          const x=await api("mcp/clients",{name:"OAuth connection check",source:"retail",hours:1,consent:true,scopes:["databases:read"]});
          let count=0;
          try {
            const r=await fetch("/api/mcp/token",{method:"POST",credentials:"omit",redirect:"error",headers:{Authorization:"Basic "+btoa(x.id+":"+x.token)},body:new URLSearchParams({grant_type:"client_credentials",resource:d.endpoint})});
            if(!r.ok) throw new Error("Token exchange failed "+r.status);
            const t=await r.json();
            async function rpc(method:string,params:object){
              const res=await fetch("/mcp",{method:"POST",credentials:"omit",redirect:"error",headers:{"Content-Type":"application/json",Accept:"application/json, text/event-stream",Authorization:"Bearer "+t.access_token},body:JSON.stringify({jsonrpc:"2.0",id:1,method,params})});
              if(!res.ok)throw new Error("MCP request failed "+res.status);
              const data=await res.json();
              if(!data.result || data.result.isError)throw new Error("MCP failed "+method);
              return data.result;
            }
            await rpc("initialize",{protocolVersion:"2025-06-18",capabilities:{},clientInfo:{name:"IntentSQL verification",version:"1.0"}});
            count=(await rpc("tools/list",{})).tools.length;
            await rpc("tools/call",{name:"list_databases",arguments:{}});
          } finally {
            await api("mcp/clients/"+x.id,undefined,"DELETE");
          }
          M("OAuth verified. "+count+" tools visible. Database listing succeeded. Test grant revoked.");
        })}>Test OAuth with temporary retail read access</button>
      </> : <>      <p>
        Start the local application. Create a grant for one source. Store its
        token in your client’s secret manager and pass it as
        INTENTSQL_MCP_TOKEN.
      </p>
      <pre>cd backend{"\n"}python -m intentsql_mcp --transport stdio</pre>
      <p>
        For Streamable HTTP use the endpoint below and supply the token in the
        Bearer authorization header.
      </p>
</>}
      <pre>{d.endpoint}</pre>
      <p>
        Call analyze_question first. If clarification is required, show the
        choices and wait for the user. Submit clarify_intent with both IDs and
        the choice. Call execute_query with the returned plan ID, poll
        get_query_status and fetch get_query_result.
      </p>
      <p>
        Analysis references expire after 30 minutes or when access ends. Revoke
        a client in Clients. Remote deployments require an HTTPS issuer and
        registered OAuth client.
      </p>
    </article>
  );
  return (
    <main className="mc">
      <header>
        <Logo />
        <Link href={operator ? "/operator/dashboard" : "/app/ask"}>
          ← Workspace
        </Link>
        <select
          aria-label="Integration section"
          value={page}
          onChange={(e) => location.assign(link(e.target.value))}
        >
          {pages.split(" ").map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
        <Theme />
      </header>
      <small>
        <Cable size={17} />{" "}
        {operator ? "PLATFORM OPERATIONS" : "INTEGRATION CENTER"} / MCP
      </small>
      <h2>
        {page === "overview"
          ? "Assistant connections"
          : page.replace(/^./, (x) => x.toUpperCase())}
      </h2>
      <nav>
        {pages.split(" ").map((p) => (
          <Link
            key={p}
            href={link(p)}
            aria-current={page === p ? "page" : undefined}
          >
            {p}
          </Link>
        ))}
      </nav>
      {message && <p role="alert">{message}</p>}
      {["overview", "monitoring"].includes(page) && (
        <>
          <div className="mcgrid">
            {[
              [KeyRound, active.length, "Active grants"],
              [Blocks, d.tools.length, "Available tools"],
              [Activity, d.activity.length, "Recent requests"],
            ].map(([Icon, v, label]: any) => (
              <article key={label}>
                <Icon size={21} />
                <h2>{v}</h2>
                {label}
              </article>
            ))}
          </div>
          <article>
            <small>
              {d.enabled ? "ENABLED" : "DISABLED"} · SDK {d.sdk}
            </small>
            <h3>Streamable HTTP</h3>
            <pre>{d.endpoint}</pre>
            <p>Supported revisions · {d.protocols.join(" / ")}</p>
            <Link href={link(operator ? "security" : "connect")}>
              {operator ? "Review access" : "Connect a client"} →
            </Link>
          </article>
        </>
      )}
      {page === "connect" && (
        <>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const values = Object.fromEntries(new FormData(e.currentTarget));
              K("");
              act(async () => {
                const x = await api("mcp/clients", {
                  ...values,
                  name,
                  source,
                  scopes,
                  consent: true,
                });
                K(d.machine ? "Client ID: "+x.id+"\nClient secret: "+x.token : x.token || "OAuth identity linked");
              });
            }}
          >
            <h3>Authorize one data source</h3>
            <label>
              Client name
              <input
                required
                minLength={2}
                value={name}
                onChange={(e) => N(e.target.value)}
              />
            </label>
            <label>
              Source
              <select value={source} onChange={(e) => S(e.target.value)}>
                {w?.sources
                  .filter(
                    (s: string) =>
                      d.company || (!s.startsWith("csv_") && !["organization","configured"].includes(s)),
                  )
                  .map((s: string) => (
                    <option key={s}>{s}</option>
                  ))}
              </select>
            </label>
            <label>
              Access duration
              <select name="hours">
                {[1, 4, 8, 24].map((h) => (
                  <option value={h} key={h}>
                    {h} hours
                  </option>
                ))}
              </select>
            </label>
            {(d.oauth || (d.production && !d.machine)) && (
              <>
                <label>
                  OAuth subject
                  <input name="subject" required={d.production} />
                </label>
                <label>
                  Client ID
                  <input name="oauth_id" required={d.production} />
                </label>
              </>
            )}
            <h3>Permissions</h3>
            <p>
              Include query:execute and results:read to run queries and retrieve
              rows.
            </p>
            <div className="mcgrid">
              {d.scopes.map((s: string) => (
                <label key={s}>
                  <input
                    type="checkbox"
                    checked={scopes.includes(s)}
                    onChange={(e) =>
                      F(
                        e.target.checked
                          ? [...scopes, s]
                          : scopes.filter((x) => x !== s),
                      )
                    }
                  />
                  {s}
                </label>
              ))}
            </div>
            <label>
              <input type="checkbox" required />I authorize this client to
              access the selected data under these permissions.
            </label>
            <button className="primary" disabled={busy || !scopes.length}>
              Create grant
            </button>
            {secret && (
              <article role="status">
                Save this value now. It appears once.<pre>{secret}</pre>
                <button type="button" onClick={() => K("")}>
                  Dismiss
                </button>
              </article>
            )}
          </form>
          {guide}
        </>
      )}
      {page === "documentation" && guide}
      {["clients", "permissions", "security", "settings"].includes(page) && (
        <>
          <article>
            <h3>Access policy</h3>Company sources{" "}
            {d.company ? "enabled" : "disabled"} · OAuth issuer{" "}
            {d.machine ? "service clients" : d.oauth ? "configured" : "unconfigured"} · Maximum grant 24 hours
            <p>Deployment settings are managed by the server administrator.</p>
          </article>
          {!d.clients.length && <p>No grants yet.</p>}
          {d.clients.map((x: any) => (
            <article key={x.id}>
              <small>
                {x.mode} / {x.source}
              </small>
              <h3>{x.name}</h3>
              <p>{x.scopes.join(" · ")}</p>
              {x.revoked ? (
                "Revoked"
              ) : x.expires * 1000 < Date.now() ? (
                "Expired"
              ) : (
                <>
                  <p>Expires {new Date(x.expires * 1000).toLocaleString()}</p>
                  <button
                    disabled={busy}
                    onClick={() =>
                      confirm("Revoke this grant and cancel pending work?") &&
                      act(async () => {
                        await api("mcp/clients/" + x.id, undefined, "DELETE");
                      })
                    }
                  >
                    Revoke access
                  </button>
                </>
              )}
            </article>
          ))}
        </>
      )}
      {["tools", "activity"].includes(page) && (
        <input
          aria-label="Search"
          placeholder="Filter by name or scope"
          value={search}
          onChange={(e) => Q(e.target.value)}
        />
      )}
      {page === "tools" &&
        d.tools
          .filter(
            (x: any) =>
              x.description.toLowerCase().includes(search.toLowerCase()) ||
              x.name.includes(search),
          )
          .map((x: any) => (
            <article key={x.name}>
              <details>
                <summary>{x.name}</summary>
                <p>{x.description}</p>
                <pre>{JSON.stringify(x.schema, null, 2)}</pre>
              </details>
            </article>
          ))}
      {["activity", "monitoring"].includes(page) && (
        <article>
          <h3>Latest 100 calls</h3>
          {!d.activity.length && "No requests recorded."}
          {d.activity
            .filter((x: any) => JSON.stringify(x).includes(search))
            .map((x: any) => (
              <p key={x.id}>
                {new Date(x.created * 1000).toLocaleString()} · {x.transport} ·{" "}
                <b>{x.tool}</b> · {x.outcome} · {x.duration} ms
              </p>
            ))}
        </article>
      )}
      {page === "playground" &&
        (selected ? (
          <article>
            <h3>Test a workspace grant</h3>
            <label>
              Client
              <select
                value={selected.id}
                onChange={(e) => {
                  C(e.target.value);
                  R(null);
                }}
              >
                {local.map((x: any) => (
                  <option value={x.id} key={x.id}>
                    {x.name} / {x.source}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Tool
              <select
                value={tool}
                onChange={(e) => {
                  T(e.target.value);
                  A(
                    JSON.stringify(
                      Object.fromEntries(
                        d.tools
                          .find((x: any) => x.name === e.target.value)
                          .schema.required.map((k: string) => [k, ""]),
                      ),
                      null,
                      2,
                    ),
                  );
                  R(null);
                }}
              >
                {d.tools.map((x: any) => (
                  <option key={x.name}>{x.name}</option>
                ))}
              </select>
            </label>
            <label>
              Arguments
              <textarea
                rows={5}
                value={args}
                onChange={(e) => A(e.target.value)}
              />
            </label>
            <button
              className="primary"
              disabled={busy}
              onClick={() => {
                try {
                  play(tool, JSON.parse(args));
                } catch {
                  M("Enter valid JSON.");
                }
              }}
            >
              Run tool
            </button>
            {result && (
              <>
                <pre>{JSON.stringify(result, null, 2)}</pre>
                {result.options?.map((x: any) => (
                  <button
                    disabled={busy}
                    key={x.id}
                    onClick={() =>
                      play("clarify_intent", {
                        analysis_id: result.analysis_id,
                        clarification_id: result.clarification_id,
                        answer: x.id,
                      })
                    }
                  >
                    {x.label}
                  </button>
                ))}
                {result.plan_id && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      play("execute_query", { plan_id: result.plan_id })
                    }
                  >
                    Execute plan
                  </button>
                )}
                {result.analysis_id &&
                  !result.result &&
                  ["queued", "running", "completed"].includes(
                    result.status,
                  ) && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        play("get_query_result", {
                          analysis_id: result.analysis_id,
                        })
                      }
                    >
                      Refresh result
                    </button>
                  )}
              </>
            )}
          </article>
        ) : (
          <Link href={link("connect")}>Create a workspace grant to begin →</Link>
        ))}
    </main>
  );
}
