"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
type Tenant = { id: string; name: string; role: string };
type Run = {
  id: string;
  objective: string;
  status: string;
  provider: string;
  created_at: string;
};
type Source = {
  source_id: string;
  title: string;
  excerpt: string;
  score?: number;
};
type Report = {
  objective: string;
  observations: { text: string; source_id: string }[];
  open_question: string;
  sources: Source[];
};
type EventRow = {
  seq: number;
  kind: string;
  created_at: string;
  details: {
    agent?: string;
    tool?: string;
    code?: string;
    milliseconds?: number;
    result?: { checks?: string[]; provider?: string; model?: string; usage?: { input_tokens: number; output_tokens: number } };
  };
};
type Audit = EventRow & {
  run_id: string;
  agent: string;
  tool: string;
  code: string;
};
type Approval = {
  run_id: string;
  objective: string;
  payload_hash: string;
  report: Report;
};
type Doc = {
  title: string;
  collection: string;
  version: string;
  chunks: number;
};
type Score = {
  elapsed_ms: number;
  top_1: boolean;
  grounded: boolean;
  tool_calls: number;
};
type Eval = {
  dataset: string;
  scenario: string;
  run_id: string;
  single: Score;
  graph: Score;
};
type Options = {
  role: string;
  providers: { name: string; model: string }[];
  agents: Record<string, string>;
  defaults: Record<string, number>;
  servers: { name: string; transport: string; tools: string[] }[];
};
type Stats = {
  states: Record<string, number>;
  agents: Record<string, number>;
  tokens: number;
  estimated_usd: number;
  unpriced_calls: number;
};
const tabs = [
  "Overview",
  "Workflow builder",
  "Execution",
  "Agents",
  "Knowledge",
  "Evaluations",
  "Audit",
  "Settings",
] as const;
type Tab = (typeof tabs)[number];
const tasks = {
  integration:
    "Compare the pending callback and settled API snapshot for synthetic payment DEMO-42.",
  research: "How many callback retries follow the initial delivery attempt?",
  incident:
    "Compare the upstream timeout change with the observed rise in p95 latency.",
};
const labels = {
  integration: "API integration",
  research: "Document research",
  incident: "Incident investigation",
};
const glyphs = ["▦", "＋", "▤", "◇", "▥", "≋", "☷", "⚙"];
function status(s: string) {
  return (
    <span className={"status " + s.toLowerCase()}>
      {s.replaceAll("_", " ").toLowerCase()}
    </span>
  );
}
function stamp(v: string) {
  return new Date(v).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}
async function api<T>(path: string, data?: unknown, key?: string): Promise<T> {
  const hdr: Record<string, string> = { "X-AXI-Client": "1" };
  if (data !== undefined) {
    hdr["Content-Type"] = "application/json";
    hdr["X-CSRF-Token"] = sessionStorage.getItem("axi-csrf") || "";
    if (key) hdr["Idempotency-Key"] = key;
  }
  const r = await fetch("/bridge" + path, {
    method: data === undefined ? "GET" : "POST",
    headers: hdr,
    body: data === undefined ? undefined : JSON.stringify(data),
    cache: "no-store",
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({}));
    throw new Error(
      err.error?.code?.replaceAll("_", " ") ||
        "Request failed (" + r.status + ")",
    );
  }
  return r.status === 204 ? (undefined as T) : r.json();
}
function Brand() {
  return (
    <div className="brand">
      <span className="mark" aria-hidden="true">
        Λ
      </span>
      AXI<span className="brand-sub">/ lab</span>
    </div>
  );
}
function ReportView({ value }: { value: Report }) {
  return (
    <div className="report">
      <h3>Evidence report</h3>
      {value.observations.map((o, i) => (
        <div className="observation" key={o.source_id}>
          <span className="index">{i + 1}</span>
          <div>
            <p>{o.text}</p>
            <small>
              {value.sources.find((s) => s.source_id === o.source_id)?.title} ·{" "}
              <code>{o.source_id.slice(0, 18)}</code>
            </small>
          </div>
        </div>
      ))}
      <div className="question">
        <b>Open question</b>
        <p>{value.open_question}</p>
      </div>
    </div>
  );
}
export default function Home() {
  const [tenants, setTenants] = useState<Tenant[]>([]),
    [tid, setTid] = useState(""),
    [tab, setTab] = useState<Tab>("Overview");
  const [uname, setUname] = useState(""),
    [pass, setPass] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const [runs, setRuns] = useState<Run[]>([]),
    [opts, setOpts] = useState<Options>(),
    [stats, setStats] = useState<Stats>(),
    [ready, setReady] = useState(false);
  const [active, setActive] = useState(""),
    [events, setEvents] = useState<EventRow[]>([]),
    [report, setReport] = useState<Report>();
  const [scenario, setScenario] = useState<keyof typeof tasks>("integration"),
    [objective, setObjective] = useState<string>(tasks.integration);
  const [provider, setProvider] = useState("demo"),
    [collection, setCollection] = useState("handbook"),
    [deliver, setDeliver] = useState(false);
  const [toolBudget, setToolBudget] = useState(8),
    [seconds, setSeconds] = useState(240),
    [tokens, setTokens] = useState(12000);
  const [perms, setPerms] = useState([
    "search_documents",
    "get_test_resource",
    "generate_report",
  ]);
  const [docs, setDocs] = useState<Doc[]>([]),
    [q, setQ] = useState(""),
    [hits, setHits] = useState<Source[]>([]),
    [target, setTarget] = useState("handbook"),
    [uploadTo, setUploadTo] = useState("team-notes");
  const [audit, setAudit] = useState<Audit[]>([]),
    [approvals, setApprovals] = useState<Approval[]>([]),
    [evals, setEvals] = useState<Eval[]>([]);
  const [evalRun, setEvalRun] = useState(""),
    [notice, setNotice] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const root = "/v1/tenants/" + tid,
    planner = events.find((e) => e.kind === "stage.completed" && e.details.agent === "planner")?.details.result,
    current = runs.find((r) => r.id === active),
    tenant = tenants.find((t) => t.id === tid);
  async function attempt(job: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await job();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  async function identify() {
    const me = await api<{ tenants: Tenant[] }>("/v1/me");
    setTenants(me.tenants);
    setTid(me.tenants[0]?.id || "");
  }
  useEffect(() => {
    if (sessionStorage.getItem("axi-csrf")) {
      const load = window.setTimeout(
        () => identify().catch(() => sessionStorage.removeItem("axi-csrf")),
        0,
      );
      return () => clearTimeout(load);
    }
  }, []);
  const refresh = useCallback(async () => {
    if (!tid) return;
    const [rows, setup, metrics, docs, log, waiting, bench] = await Promise.all(
      [
        api<Run[]>(root + "/runs"),
        api<Options>(root + "/settings"),
        api<Stats>(root + "/stats"),
        api<Doc[]>(root + "/documents"),
        api<Audit[]>(root + "/audit"),
        api<Approval[]>(root + "/approvals"),
        api<Eval[]>(root + "/evaluations"),
      ],
    );
    setRuns(rows);
    setOpts(setup);
    setStats(metrics);
    setDocs(docs);
    setAudit(log);
    setApprovals(waiting);
    setEvals(bench);
    setReady(
      await api("/health/ready").then(
        () => true,
        () => false,
      ),
    );
  }, [root, tid]);
  useEffect(() => {
    const poll = () => refresh().catch((e) => setError(e.message));
    const initial = window.setTimeout(poll, 0);
    const interval = window.setInterval(poll, 15000);
    return () => {
      clearTimeout(initial);
      clearInterval(interval);
    };
  }, [refresh, tab]);
  useEffect(() => {
    if (!tid || !active || tab !== "Execution") return;
    let closed = false;
    const update = async () => {
      const [ev, r] = await Promise.all([
        api<EventRow[]>(root + "/runs/" + active + "/events?limit=100"),
        api<Run>(root + "/runs/" + active),
      ]);
      if (closed) return;
      setEvents(ev);
      setRuns((prev) => [r, ...prev.filter((x) => x.id !== r.id)]);
      if (["COMPLETED", "AWAITING_APPROVAL"].includes(r.status)) {
        const value = await api<Report>(root + "/runs/" + active + "/report");
        if (!closed) setReport(value);
      }
    };
    const stream = new EventSource(
      "/bridge" + root + "/runs/" + active + "/stream",
    );
    let timer: ReturnType<typeof setTimeout>;
    const sync = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (!closed) update().catch((e) => setError(e.message));
      }, 80);
    };
    stream.onmessage = sync;
    stream.addEventListener("end", () => {
      stream.close();
      sync();
    });
    sync();
    return () => {
      closed = true;
      clearTimeout(timer);
      stream.close();
    };
  }, [tid, active, tab, root]);
  function openRun(id: string) {
    setReport(undefined);
    setEvents([]);
    setActive(id);
    setTab("Execution");
  }
  const completed = runs.filter(
    (x) => x.status === "COMPLETED" && x.provider === "demo",
  );
  const login = (e: FormEvent) => {
    e.preventDefault();
    void attempt(async () => {
      const x = await api<{ csrf_token: string }>("/v1/auth/login", {
        login: uname,
        password: pass,
      });
      sessionStorage.setItem("axi-csrf", x.csrf_token);
      setPass("");
      await identify();
    });
  };
  if (!tid)
    return (
      <main className="login-shell">
        <section className="login">
          <Brand />
          <h1>
            Investigation
            <br />
            workspace
          </h1>
          <p>Sign in to run an investigation and inspect its evidence.</p>
          <form onSubmit={login}>
            <label>
              Login
              <input
                autoComplete="username"
                required
                value={uname}
                onChange={(e) => setUname(e.target.value)}
              />
            </label>
            <label>
              Password
              <input
                required
                type="password"
                autoComplete="current-password"
                value={pass}
                onChange={(e) => setPass(e.target.value)}
              />
            </label>
            {error && <p role="alert">{error}</p>}
            <button className="primary" disabled={busy}>
              Sign in <span>→</span>
            </button>
          </form>
        </section>
      </main>
    );
  const runList = (
    <div className="tablebox">
      <table>
        <thead>
          <tr>
            <th>Objective</th>
            <th>Status</th>
            <th>Provider</th>
            <th>Created</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => (
            <tr key={r.id}>
              <td>
                <button className="textbutton" onClick={() => openRun(r.id)}>
                  {r.objective}
                </button>
                <small className="mono">{r.id.slice(0, 8)}</small>
              </td>
              <td>{status(r.status)}</td>
              <td>{r.provider}</td>
              <td className="mono">{stamp(r.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!runs.length && (
        <p className="empty">Your first investigation will appear here.</p>
      )}
    </div>
  );
  return (
    <div className="frame">
      <aside>
        <Brand />
        <div className="space">
          {tenant?.name}
          <small>{tenant?.role}</small>
        </div>
        <nav aria-label="Workspace navigation">
          {tabs.map((t, i) => (
            <button
              key={t}
              aria-current={tab === t ? "page" : undefined}
              onClick={() => {
                setError("");
                setNotice("");
                setTab(t);
              }}
            >
              <span aria-hidden="true">{glyphs[i]}</span>
              {t}
            </button>
          ))}
        </nav>
        <div className="bottom">
          <span className="health">
            {ready ? "● Services ready" : "○ Checking services"}
          </span>
          <button
            onClick={() =>
              attempt(async () => {
                await api("/v1/auth/logout", {});
                sessionStorage.removeItem("axi-csrf");
                setTid("");
                setRuns([]);
                setActive("");
                setTab("Overview");
              })
            }
          >
            Sign out
          </button>
        </div>
      </aside>
      <main className="workspace">
        <header>
          <div className="crumb">
            Workspace <span>/</span> {tab}
          </div>
          {tenants.length > 1 && (
            <select
              aria-label="Workspace"
              value={tid}
              onChange={(e) => {
                setTid(e.target.value);
                setActive("");
                setReport(undefined);
                setEvents([]);
                setHits([]);
              }}
            >
              {tenants.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          )}
        </header>
        <div className="heading">
          <h1>
            {tab === "Overview"
              ? "Investigation overview"
              : tab === "Execution"
                ? "Live execution"
                : tab === "Knowledge"
                  ? "Knowledge base"
                  : tab}
          </h1>
          {tab === "Overview" && (
            <button
              className="primary"
              onClick={() => setTab("Workflow builder")}
            >
              ＋ New workflow
            </button>
          )}
        </div>
        {error && (
          <p className="alert" role="alert">
            {error}
          </p>
        )}
        {notice && (
          <p className="notice" role="status">
            {notice}
          </p>
        )}
        {tab === "Overview" && (
          <>
            <div className="cards">
              {[
                [
                  "Workflows",
                  Object.values(stats?.states || {}).reduce((a, b) => a + b, 0),
                ],
                ["Completed", stats?.states.COMPLETED || 0],
                ["Failed", stats?.states.FAILED || 0],
                ["Model tokens", stats?.tokens || 0],
              ].map(([k, v]) => (
                <div className="card" key={k}>
                  <small>{k}</small>
                  <strong>{v}</strong>
                </div>
              ))}
            </div>
            <div className="subhead">
              <h2>Recent investigations</h2>
              <button onClick={() => attempt(refresh)}>Refresh</button>
            </div>
            {runList}
            <div className="subhead">
              <h2>Agent activity</h2>
              <small>Completed stages</small>
            </div>
            <div className="statsline">
              {Object.entries(stats?.agents || {}).map(([k, n]) => (
                <div key={k}>
                  <b>{n}</b> {k}
                </div>
              ))}
              {!Object.keys(stats?.agents || {}).length && (
                <p>No completed stages yet.</p>
              )}
            </div>
            <p className="subtle">
              Estimated model cost: ${(stats?.estimated_usd || 0).toFixed(4)} ·{" "}
              {stats?.unpriced_calls || 0} calls without pricing
            </p>
          </>
        )}
        {tab === "Workflow builder" && (
          <form
            className="panel builder"
            onSubmit={(e) => {
              e.preventDefault();
              void attempt(async () => {
                const r = await api<Run>(
                  root + "/runs",
                  {
                    objective,
                    provider,
                    options: {
                      scenario,
                      collection,
                      deliver,
                      tools: perms,
                      limits: { seconds, tool_calls: toolBudget, tokens },
                    },
                  },
                  crypto.randomUUID(),
                );
                openRun(r.id);
              });
            }}
          >
            <div className="twocol">
              <label>
                Scenario
                <select
                  value={scenario}
                  onChange={(e) => {
                    const s = e.target.value as keyof typeof tasks;
                    setScenario(s);
                    setObjective(tasks[s]);
                  }}
                >
                  {Object.entries(labels).map(([k, v]) => (
                    <option value={k} key={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Planner provider
                <select
                  value={provider}
                  onChange={(e) => setProvider(e.target.value)}
                >
                  {opts?.providers.map((p) => (
                    <option key={p.name} value={p.name}>
                      {p.model}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label>
              Investigation objective
              <textarea
                rows={4}
                required
                maxLength={4000}
                value={objective}
                onChange={(e) => setObjective(e.target.value)}
              />
            </label>
            <label>
              Document collection
              <input
                value={collection}
                pattern="[a-z0-9_-]{1,48}"
                onChange={(e) => setCollection(e.target.value)}
                required
              />
            </label>
            <fieldset>
              <legend>Execution limits</legend>
              <div className="threecol">
                {[
                  ["Seconds", seconds, setSeconds, 5, 1800],
                  ["Tool calls", toolBudget, setToolBudget, 1, 16],
                  ["Tokens", tokens, setTokens, 64, 32000],
                ].map(([name, value, set, min, max]) => (
                  <label key={String(name)}>
                    {String(name)}
                    <input
                      type="number"
                      min={Number(min)}
                      max={Number(max)}
                      value={Number(value)}
                      onChange={(e) =>
                        (set as (n: number) => void)(Number(e.target.value))
                      }
                    />
                  </label>
                ))}
              </div>
            </fieldset>
            <fieldset>
              <legend>Allowed tools</legend>
              {["search_documents", "get_test_resource", "generate_report"].map(
                (t) => (
                  <label className="check" key={t}>
                    <input
                      type="checkbox"
                      checked={perms.includes(t)}
                      onChange={(e) =>
                        setPerms(
                          e.target.checked
                            ? [...perms, t]
                            : perms.filter((x) => x !== t),
                        )
                      }
                    />
                    {t}
                  </label>
                ),
              )}
            </fieldset>
            <label className="check">
              <input
                type="checkbox"
                checked={deliver}
                onChange={(e) => setDeliver(e.target.checked)}
              />
              Request independent approval to deliver the report
            </label>
            <button className="primary" disabled={busy}>
              Start workflow →
            </button>
          </form>
        )}
        {tab === "Execution" &&
          (active ? (
            <>
              <div className="panel">
                <div className="subhead">
                  <h2>{current?.objective || "Loading investigation"}</h2>
                  {current && status(current.status)}
                </div>
                {planner?.model && (
                  <p>
                    <b>Planner</b> · {planner.provider} / <code>{planner.model}</code>
                    {planner.usage && (
                      <> · {planner.usage.input_tokens} input / {planner.usage.output_tokens} output tokens</>
                    )}
                  </p>
                )}
                <small className="mono">{active}</small>
                {current &&
                  !["COMPLETED", "CANCELLED", "FAILED"].includes(
                    current.status,
                  ) && (
                    <button
                      onClick={() =>
                        attempt(async () => {
                          await api(root + "/runs/" + active + "/cancel", {});
                          await refresh();
                        })
                      }
                    >
                      Cancel run
                    </button>
                  )}
              </div>
              <div className="execution-grid">
                <section className="panel">
                  <h2>Execution timeline</h2>
                  {events.map((e) => (
                    <div className="timeline" key={e.seq}>
                      <span className="dot" />
                      <div>
                        <b>{e.details.agent || e.kind}</b>
                        <small>
                          {e.details.tool ? "MCP · " + e.details.tool + " · " + e.kind : e.details.code || e.kind} ·{" "}
                          {stamp(e.created_at)}
                        </small>
                        {e.details.agent === "planner" && e.details.result?.checks && (
                          <ul>
                            {e.details.result.checks.map((v, i) => (
                              <li key={i}>{v}</li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  ))}
                </section>
                <section className="panel">
                  {report ? (
                    <ReportView value={report} />
                  ) : (
                    <p className="empty">
                      The validated report will appear here.
                    </p>
                  )}
                </section>
              </div>
            </>
          ) : (
            runList
          ))}
        {tab === "Agents" && (
          <div className="agentgrid">
            {Object.entries(opts?.agents || {}).map(([k, v]) => (
              <div className="panel" key={k}>
                <h2>{k}</h2>
                <p>{v}</p>
                <small>{stats?.agents[k] || 0} recorded completions</small>
              </div>
            ))}
          </div>
        )}
        {tab === "Knowledge" && (
          <>
            <div className="panel">
              <h2>Index a document</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void attempt(async () => {
                    const file = fileRef.current?.files?.[0];
                    if (!file) throw Error("Select a document");
                    if (file.size > 60000)
                      throw Error("Choose a file under 60 KB");
                    const ext = file.name.split(".").pop();
                    await api(root + "/documents", {
                      collection: uploadTo,
                      title: file.name,
                      format: ext,
                      content: await file.text(),
                    });
                    setNotice("Document indexed");
                    setTarget(uploadTo);
                    await refresh();
                  });
                }}
              >
                <div className="twocol">
                  <label>
                    Collection
                    <input
                      required
                      value={uploadTo}
                      onChange={(e) => setUploadTo(e.target.value)}
                    />
                  </label>
                  <label>
                    Text, Markdown or JSONL
                    <input
                      ref={fileRef}
                      type="file"
                      accept=".txt,.md,.jsonl"
                      required
                    />
                  </label>
                </div>
                <button disabled={busy}>Upload and index</button>
              </form>
            </div>
            <div className="panel">
              <h2>Search passages</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void attempt(async () =>
                    setHits(
                      await api<Source[]>(
                        root +
                          "/search?" +
                          new URLSearchParams({ q, collection: target }),
                      ),
                    ),
                  );
                }}
              >
                <div className="twocol">
                  <label>
                    Question
                    <input
                      required
                      value={q}
                      onChange={(e) => setQ(e.target.value)}
                    />
                  </label>
                  <label>
                    Search collection
                    <input
                      value={target}
                      onChange={(e) => setTarget(e.target.value)}
                    />
                  </label>
                </div>
                <button disabled={busy}>Retrieve sources</button>
              </form>
              {hits.map((h) => (
                <p key={h.source_id}>
                  <b>{h.title}</b> · {h.score?.toFixed(3)}
                  <br />
                  {h.excerpt}
                </p>
              ))}
            </div>
            <h2>Indexed sources</h2>
            {docs.map((d) => (
              <div className="row" key={d.collection + d.version + d.title}>
                <b>{d.title}</b>
                <small>
                  {d.collection} · {d.chunks} passages · {d.version}
                </small>
              </div>
            ))}
          </>
        )}
        {tab === "Evaluations" && (
          <>
            <div className="panel">
              <h2>Paired evidence benchmark</h2>
              <p>
                Compare a completed demo workflow with a single-pass baseline on
                its evidence collection.
              </p>
              <select
                aria-label="Benchmark workflow"
                value={evalRun}
                onChange={(e) => setEvalRun(e.target.value)}
              >
                <option value="">Select a completed workflow</option>
                {completed.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.objective}
                  </option>
                ))}
              </select>
              <button
                disabled={!evalRun || busy}
                onClick={() =>
                  attempt(async () => {
                    await api(root + "/evaluations/" + evalRun, {});
                    await refresh();
                  })
                }
              >
                Run comparison
              </button>
            </div>
            {evals.map((b, i) => (
              <div className="panel" key={i}>
                <h3>
                  {b.scenario} · {b.dataset}
                </h3>
                <table>
                  <thead>
                    <tr>
                      <th>Mode</th>
                      <th>Elapsed</th>
                      <th>Grounded</th>
                      <th>Top 1</th>
                      <th>Tools</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(["single", "graph"] as const).map((k) => (
                      <tr key={k}>
                        <td>{k}</td>
                        <td>{b[k].elapsed_ms} ms</td>
                        <td>{String(b[k].grounded)}</td>
                        <td>{String(b[k].top_1)}</td>
                        <td>{b[k].tool_calls}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}
          </>
        )}
        {tab === "Audit" && (
          <>
            <h2>Approval requests</h2>
            {!approvals.length && (
              <div className="panel">No reports awaiting review.</div>
            )}
            {approvals.map((a) => (
              <div className="panel" key={a.run_id}>
                <h3>{a.objective}</h3>
                <details>
                  <summary>Inspect pending report</summary>
                  <ReportView value={a.report} />
                </details>
                <small className="mono">SHA-256 · {a.payload_hash}</small>
                {["admin", "approver"].includes(tenant?.role || "") &&
                  [true, false].map((b) => (
                    <button
                      key={String(b)}
                      onClick={() =>
                        attempt(async () => {
                          await api(root + "/approvals/" + a.run_id, {
                            approve: b,
                            payload_hash: a.payload_hash,
                          });
                          await refresh();
                        })
                      }
                    >
                      {b ? "Approve delivery" : "Deny"}
                    </button>
                  ))}
              </div>
            ))}
            <h2>Event log</h2>
            <div className="tablebox">
              <table>
                <thead>
                  <tr>
                    <th>Event</th>
                    <th>Tool or reason</th>
                    <th>Run</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.map((a) => (
                    <tr key={a.run_id + a.seq}>
                      <td>{a.kind}</td>
                      <td>{a.tool || a.code || "—"}</td>
                      <td>
                        <button
                          className="textbutton"
                          onClick={() => openRun(a.run_id)}
                        >
                          {a.run_id.slice(0, 8)}
                        </button>
                      </td>
                      <td>{stamp(a.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
        {tab === "Settings" && (
          <>
            <div className="panel">
              <h2>Workspace access</h2>
              <p>
                {tenant?.name} · {tenant?.role}
              </p>
              <code>{tid}</code>
            </div>
            <div className="panel">
              <h2>Enabled providers</h2>
              {opts?.providers.map((p) => (
                <div className="row" key={p.name}>
                  <b>{p.name}</b>
                  <code>{p.model}</code>
                </div>
              ))}
              <small>
                Model endpoints and credentials are managed by the deployment
                operator.
              </small>
            </div>
            <div className="panel">
              <h2>Execution defaults</h2>
              {Object.entries(opts?.defaults || {}).map(([k, v]) => (
                <div className="row" key={k}>
                  <span>{k}</span>
                  <b>{v}</b>
                </div>
              ))}
            </div>
            <div className="panel">
              <h2>MCP registry</h2>
              {opts?.servers.map((s) => (
                <p key={s.name}>
                  <b>{s.name}</b> · {s.transport}
                  <br />
                  {s.tools.join(" · ")}
                </p>
              ))}
            </div>
          </>
        )}
      </main>
    </div>
  );
}
