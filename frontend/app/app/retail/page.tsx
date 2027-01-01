"use client";
import { useState, FormEvent } from "react";
import useSWR, { mutate } from "swr";
import { get, api, session, Result, User } from "../../lib/api";
import { Logo, Output, Theme } from "../../components/UI";
type Turn = {
  id: string;
  question: string;
  state: string;
  version: number;
  response: Result & {
    clarification?: {
      question: string;
      custom: boolean;
      choices: { id: string; label: string; description: string }[];
    };
  };
};
export default function Retail() {
  const { data: user } = useSWR<User>("v1/auth/me", get);
  const [id, open] = useState(""),
    [busy, set] = useState(false),
    [message, notice] = useState(""),
    [q, write] = useState("");
  const { data: history, error } = useSWR<any[]>(
    user ? "v1/conversations" : null,
    get,
  );
  const { data: thread } = useSWR<{ turns: Turn[] }>(
    id ? "v1/conversations/" + id : null,
    get,
  );
  const { data: saved } = useSWR<any[]>(user ? "v1/saved-queries" : null, get);
  const { data: metrics } = useSWR<any[]>(user ? "v1/metrics" : null, get);
  const { data: catalog } = useSWR(
    user ? "v1/data-sources/configured/schema" : null,
    get,
  );
  const { data: glossary } = useSWR(user ? "v1/glossary" : null, get);
  if (!user || error)
    return (
      <main className="internal">
        <a href="/app/ask">Return to Ask</a>
        <p>{String(error || "Checking access…")}</p>
      </main>
    );
  session(user.csrf);
  async function act(fn: () => Promise<unknown>) {
    set(true);
    notice("");
    try {
      await fn();
      await mutate((k) => typeof k === "string" && k.startsWith("v1/"));
      notice("Saved changes");
    } catch (e) {
      notice(String(e));
    } finally {
      set(false);
    }
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    act(async () => {
      const turn = await api("v1/chat", {
        question: q,
        conversation_id: id || null,
        request_id: crypto.randomUUID(),
      });
      open(turn.conversation_id);
      write("");
    });
  }
  return (
    <main className="internal">
      <header>
        <Logo />
        <a href="/app/ask">Workspace</a>
        <Theme />
      </header>
      <section>
        <small>Retail analytics</small>
        <h2>Conversations</h2>
        <div className="row">
          <button onClick={() => open("")}>New conversation</button>
          <select
            aria-label="Recent conversations"
            value={id}
            onChange={(e) => open(e.target.value)}
          >
            <option value="">History</option>
            {history?.map((x) => (
              <option key={x.id} value={x.id}>
                {x.title}
              </option>
            ))}
          </select>
        </div>
        {id && (
          <details>
            <summary>Manage conversation</summary>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const title = new FormData(e.currentTarget).get("title");
                act(() => api("v1/conversations/" + id, { title }, "PATCH"));
              }}
            >
              <input name="title" required placeholder="New title" />
              <button>Rename</button>
            </form>
            <button
              onClick={() =>
                act(async () => {
                  await api("v1/conversations/" + id, null, "DELETE");
                  open("");
                })
              }
            >
              Delete conversation and saved references
            </button>
          </details>
        )}
        <p role="status">{busy ? "Processing…" : message}</p>
        {thread?.turns.map((t) => {
          const r = t.response;
          const c = r?.clarification;
          function resolve(value: string) {
            act(() =>
              api("v1/clarifications/" + t.id + "/respond", {
                value,
                version: t.version,
              }),
            );
          }
          return (
            <article key={t.id}>
              <small>{t.state}</small>
              <h3>{t.question}</h3>
              {r && <Output r={r} />}
              {c && t.state === "AWAITING_CLARIFICATION" && (
                <>
                  <p className="warn">{c.question}</p>
                  <div className="row">
                    {c.choices.map((choice) => (
                      <button
                        disabled={busy}
                        key={choice.id}
                        title={choice.description}
                        onClick={() => resolve(choice.id)}
                      >
                        {choice.label}
                      </button>
                    ))}
                    <button
                      onClick={() =>
                        act(() =>
                          api("v1/clarifications/" + t.id + "/cancel", {}),
                        )
                      }
                    >
                      Cancel
                    </button>
                  </div>
                  {c.custom && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        resolve(
                          String(new FormData(e.currentTarget).get("value")),
                        );
                      }}
                    >
                      <input
                        required
                        name="value"
                        placeholder="Value or YYYY-MM-DD/YYYY-MM-DD"
                      />
                      <button>Confirm</button>
                    </form>
                  )}
                </>
              )}
              {t.state === "COMPLETED" && (
                <div className="row">
                  <a href={"/api/v1/queries/" + t.id + "/export"}>Export CSV</a>
                  <button
                    onClick={() =>
                      act(() =>
                        api("v1/saved-queries", {
                          turn_id: t.id,
                          title: t.question.slice(0, 120),
                        }),
                      )
                    }
                  >
                    Save result
                  </button>
                  {[1, 5].map((rating) => (
                    <button
                      key={rating}
                      onClick={() =>
                        act(() => api("v1/feedback", { turn_id: t.id, rating }))
                      }
                    >
                      {rating === 5 ? "Helpful" : "Needs review"}
                    </button>
                  ))}
                </div>
              )}
            </article>
          );
        })}
        <form onSubmit={submit}>
          <textarea
            aria-label="Retail question"
            value={q}
            onChange={(e) => write(e.target.value)}
            required
            placeholder="Show last month’s best customers"
          />
          <button className="primary" disabled={busy}>
            Ask retail
          </button>
        </form>
        <details>
          <summary>Saved queries</summary>
          {saved?.map((item) => (
            <div className="row" key={item.id}>
              <button
                onClick={() =>
                  act(async () =>
                    open(
                      (await get("v1/queries/" + item.turn_id)).conversation_id,
                    ),
                  )
                }
              >
                {item.title}
              </button>
              <button
                onClick={() =>
                  act(() => api("v1/saved-queries/" + item.id, null, "DELETE"))
                }
              >
                Remove
              </button>
            </div>
          ))}
        </details>
        <details>
          <summary>Business metrics and glossary</summary>
          {metrics?.map((x) => (
            <article key={x.id}>
              <b>{x.label}</b>
              <p>{x.description}</p>
            </article>
          ))}
          <pre>{JSON.stringify(glossary, null, 2)}</pre>
        </details>
        <details>
          <summary>Schema</summary>
          {user.role === "admin" && (
            <button
              onClick={() =>
                act(() => api("v1/data-sources/configured/refresh", {}))
              }
            >
              Refresh
            </button>
          )}
          <pre>{JSON.stringify(catalog, null, 2)}</pre>
        </details>
      </section>
    </main>
  );
}
