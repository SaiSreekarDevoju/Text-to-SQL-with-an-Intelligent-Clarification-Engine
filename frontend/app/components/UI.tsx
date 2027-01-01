"use client";
import { useState, useEffect, FormEvent } from "react";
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
  LineChart,
  Line,
  Bar,
  Tooltip,
  XAxis,
  YAxis,
  CartesianGrid,
} from "recharts";
import type { Result } from "../lib/api";
function Logo() {
  return (
    <strong className="logo">
      <ChartNoAxesColumn size={31} />
      IntentSQL
    </strong>
  );
}
function Theme() {
  return (
    <button
      aria-label="Switch theme"
      onClick={() =>
        (document.documentElement.dataset.theme = localStorage.theme =
          document.documentElement.dataset.theme === "light" ? "dark" : "light")
      }
    >
      <SunMoon size={18} />
    </button>
  );
}
function Chart({ rows, x, y }: { rows: any[]; x: string; y: string }) {
  const [line, setLine] = useState(false);
  return (
    <>
      <div className="chartTools">
        <button aria-pressed={!line} onClick={() => setLine(false)}>
          Bars
        </button>
        <button aria-pressed={line} onClick={() => setLine(true)}>
          Line
        </button>
      </div>
      <div style={{ height: 220, width: "100%" }}>
        <ResponsiveContainer>
          {line ? (
            <LineChart data={rows}>
              <CartesianGrid vertical={false} stroke="var(--line)" />
              <XAxis
                tick={{ fill: "var(--muted)", fontSize: 11 }}
                dataKey={x}
              />
              <YAxis width={52} tick={{ fill: "var(--muted)", fontSize: 11 }} />
              <Tooltip
                contentStyle={{
                  background: "var(--card)",
                  border: "1px solid var(--line)",
                }}
              />
              <Line
                stroke="var(--accent)"
                strokeWidth={2}
                dataKey={y}
                isAnimationActive={false}
              />
            </LineChart>
          ) : (
            <BarChart data={rows}>
              <CartesianGrid vertical={false} stroke="var(--line)" />
              <XAxis
                tick={{ fill: "var(--muted)", fontSize: 11 }}
                dataKey={x}
              />
              <YAxis width={48} tick={{ fill: "var(--muted)", fontSize: 11 }} />
              <Tooltip
                contentStyle={{
                  background: "var(--card)",
                  border: "1px solid var(--line)",
                }}
                cursor={{ fill: "var(--line)" }}
              />
              <Bar
                isAnimationActive={false}
                dataKey={y}
                fill="#E85002"
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
    </>
  );
}
function Output({ r }: { r: Result }) {
  const percent = ["ratio", "percent"].includes(r.intent?.op || "");
  const scalar =
    r.columns?.length === 1 &&
    r.columns[0] === "metric_value" &&
    r.rows?.length === 1;
  const fmt = (v: unknown) =>
    v == null
      ? "—"
      : typeof v === "number"
        ? v.toLocaleString("en-US", { maximumFractionDigits: 4 }) +
          (percent ? "%" : "")
        : String(v);
  const [search, filter] = useState("");
  const rows =
    r.rows?.filter((row) =>
      JSON.stringify(row).toLowerCase().includes(search.toLowerCase()),
    ) || [];
  return (
    <>
      {scalar ? (
        <div className="answerValue">
          <small>{r.answer?.split(" · ")[0] || "Result"}</small>
          <strong>{fmt(r.rows[0].metric_value)}</strong>
        </div>
      ) : (
        <h3>{r.answer}</h3>
      )}
      {r.columns && (
        <div className="evidence">
          <span>{r.rows?.length} returned</span>
          {typeof r.duration_ms === "number" && (
            <span>{r.duration_ms} ms · processing</span>
          )}
          {r.trace && <span>{r.trace.provider}</span>}
        </div>
      )}
      {r.truncated && (
        <p className="warn">
          Partial result · export includes returned rows only
        </p>
      )}
      {r.columns && (
        <>
          {r.columns.length === 2 &&
            r.columns.includes("metric_value") &&
            rows.length > 0 &&
            rows.length <= 40 && (
              <Chart rows={rows} x={r.columns[0]} y="metric_value" />
            )}
          {!scalar && (
            <input
              placeholder="Filter returned rows"
              aria-label="Filter rows"
              value={search}
              onChange={(e) => filter(e.target.value)}
            />
          )}
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {r.columns.map((c) => (
                    <th key={c}>{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row, i) => (
                  <tr key={i}>
                    {r.columns.map((c) => (
                      <td
                        key={c}
                        data-number={
                          typeof row[c] === "number" ? "yes" : undefined
                        }
                      >
                        {c === "metric_value" ? fmt(row[c]) : (row[c] ?? "—")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {r.sql && (
            <details>
              <summary>SQL and interpretation</summary>
              <pre>{r.sql}</pre>
              <pre>
                {JSON.stringify(
                  {
                    ...r,
                    rows: undefined,
                    sql: undefined,
                    previous: undefined,
                  },
                  null,
                  2,
                )}
              </pre>
            </details>
          )}
        </>
      )}
      {r.previous && (
        <>
          <h3>Previous period</h3>
          <Output r={r.previous} />
        </>
      )}
    </>
  );
}

export { Logo, Theme, Output, Chart };
