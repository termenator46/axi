// Render an offline benchmark report from the paired records. No application data is fetched.
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { chromium } from "@playwright/test";

const root = resolve(process.argv[2] || "docs/evidence/live");
const cases = ["payment", "infrastructure", "release"];
const keys = cases.flatMap((name) => [1, 2, 3].map((n) => name + n)).sort();
const key = (r) => r.case + r.repeat;
const total = (arr, fn) => arr.reduce((n, r) => n + Number(fn(r)), 0);
const score = (arr, fn) => total(arr, fn) + " / " + arr.length;
let baseline;
const columns = [];
for (const size of ["0.5b", "1.5b"]) {
  const load = async (file) =>
    JSON.parse(await readFile(join(root, size, file + ".json"), "utf8"));
  const { model, digest, corpus, runtime, runs } = await load("runs");
  const answers = await load("reader");
  assert.equal(model, "qwen2.5:" + size);
  assert.match(digest, /^[a-f0-9]{64}$/);
  for (const rows of [runs, answers])
    assert.deepEqual(rows.map(key).sort(), keys);
  const suite = {
    corpus,
    runtime,
    inputs: runs.map((r) => [key(r), r.report.objective, r.gold_title]).sort(),
  };
  baseline ??= suite;
  assert.deepEqual(suite, baseline);
  for (const r of runs) {
    assert.equal(r.planner.provider, "ollama");
    assert.equal(r.planner.model, model);
    assert.equal(r.planner.usage_source, "provider");
    assert(
      r.planner.usage.input_tokens > 0 && r.planner.usage.output_tokens > 0,
    );
    const docs = r.report.sources.filter((s) => s.version);
    assert.equal(r.top_1, docs[0].title === r.gold_title);
    assert.equal(
      r.hit_at_3,
      docs.slice(0, 3).some((d) => d.title === r.gold_title),
    );
    for (const doc of docs) assert.equal(doc.excerpt, corpus[doc.title]);
    const unmatched = r.report.observations.filter(
      (o) =>
        !r.report.sources.some(
          (s) => o.source_id === s.source_id && s.excerpt === o.text,
        ),
    ).length;
    assert.equal(r.unsupported_observations, unmatched);
    assert.equal(
      r.citations_valid,
      r.report.observations.length > 0 && unmatched === 0,
    );
    const tools = ["generate_report", "search_documents"];
    if (r.case !== "release") tools.push("get_test_resource");
    assert.equal(
      r.tool_match,
      [...r.tools].sort().join() === tools.sort().join(),
    );
    for (const name of ["approval.approved", "report.delivered"])
      assert.equal(
        r.timeline.filter((e) => e.event === name).length,
        Number(r.case === "release"),
      );
    const a = answers.find((a) => key(a) === key(r));
    assert.equal(
      a.correct_decision,
      a.response.decision === a.expected_decision,
    );
    assert.equal(a.gold_source_selected, a.response.source === r.gold_title);
    assert(r.report.sources.some((s) => s.title === a.response.source));
  }
  const median = runs.map((r) => r.wall_seconds).sort((a, b) => a - b)[4];
  columns.push({
    "Ollama planner": model,
    "Workflow complete": score(runs, (r) => r.status === "COMPLETED"),
    "Valid structured plan": score(runs, (r) => r.structured_plan_valid),
    "Gold document ranked first": score(runs, (r) => r.top_1),
    "Valid citations": score(runs, (r) => r.citations_valid),
    "Expected tool set": score(runs, (r) => r.tool_match),
    "Unmatched observations": total(runs, (r) => r.unsupported_observations),
    "Median workflow time": median.toFixed(3) + " s",
    "Planner tokens · in / out":
      total(runs, (r) => r.planner.usage.input_tokens) +
      " / " +
      total(runs, (r) => r.planner.usage.output_tokens),
    "Reader · correct decision": score(answers, (a) => a.correct_decision),
    "Reader · gold source": score(answers, (a) => a.gold_source_selected),
    "Reader · both correct": score(
      answers,
      (a) => a.gold_source_selected && a.correct_decision,
    ),
    ...Object.fromEntries(
      cases.map((c) => [
        "Decision · " + c,
        score(
          answers.filter((a) => a.case === c),
          (a) => a.correct_decision,
        ),
      ]),
    ),
  });
}
console.table(columns);
const table = Object.keys(columns[0])
  .map(
    (name, i) =>
      '<tr class="' +
      (i === 9 ? "reader" : "") +
      '"><th>' +
      name +
      "</th>" +
      columns.map((c) => "<td>" + c[name] + "</td>").join("") +
      "</tr>",
  )
  .join("");
const file = join(root, "comparison.html");
await writeFile(
  file,
  `<!doctype html><html lang="en"><meta charset="utf-8"><title>AXI | Paired local evaluation</title>
<style>body{font:18px system-ui;background:#f6f7f1;color:#123431;margin:42px auto;max-width:1020px}
h1{font-size:38px;letter-spacing:-1px;margin:8px 0}p{line-height:1.5;color:#415955}b{color:#176445}
table{border-collapse:collapse;width:100%;background:white}td,th{padding:10px 24px;text-align:right;border-bottom:1px solid #dae2d8;font-variant-numeric:tabular-nums}th{text-align:left;font-weight:500}
tr:first-child{background:#153936;color:white}tr.reader{background:#d6eddb;border-top:3px solid #509875}tr:nth-child(n+13){font-size:16px;color:#48635a}</style>
<b>AXI &nbsp; / &nbsp; LOCAL EVALUATION</b><h1>Investigation results</h1>
<p>Three synthetic cases × three repetitions per model. Workflow metrics include automated approvals and capture time. Reports quote retrieved passages.</p>
<table>${table}</table><p><b>Separate reader test</b> · A second constrained inference selects a decision and a source from the retrieved evidence. It cannot change the approved report. Repeated inputs limit generalization.</p></html>\n`,
);
const browser = await chromium.launch({
  executablePath: process.env.AXI_CHROMIUM,
  args: ["--disable-gpu"],
});
try {
  const page = await browser.newPage({
    viewport: { width: 1140, height: 900 },
  });
  await page.goto(pathToFileURL(file).href);
  await page.screenshot({ path: join(root, "comparison.png"), fullPage: true });
} finally {
  await browser.close();
}
