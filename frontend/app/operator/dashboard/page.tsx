"use client";
import useSWR from "swr";
import { get } from "../../lib/api";
import { Top } from "../../components/Public";
export default function Operator() {
  const { data, error } = useSWR("operator", get, {
    refreshInterval: 15000,
    shouldRetryOnError: false,
  });
  return (
    <>
      <Top />
      <main className="internal">
        <h2>Platform operations</h2><a href="/operator/mcp">MCP operations →</a>
        {error ? (
          <p>{String(error)}</p>
        ) : !data ? (
          <p>Checking access…</p>
        ) : (
          <>
            <div className="stats">
              {Object.entries(data.counts).map(([k, v]) => (
                <article key={k}>
                  <small>{k}</small>
                  <h2>{String(v)}</h2>
                </article>
              ))}
            </div>
            <p>
              {data.workers.length} workers reporting · {data.model}
            </p>
            {data.states.map((s: any) => (
              <article key={s.state}>
                {s.state} · {s.count}
              </article>
            ))}
          </>
        )}
      </main>
    </>
  );
}
