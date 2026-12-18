// In-browser stand-in for the office server: plays the scripted demo run and answers controls.
// Used only by the standalone demo build (npm run build:demo); the real office talks to agentrix.

const CLI = {
  planner: ["claude", "opus"],
  implementer: ["claude", "sonnet"],
  reviewer_correctness: ["codex", "codex"],
  reviewer_quality: ["gemini", "pro"],
  reviewer_security: ["codex", "codex"],
  auditor: ["gemini", "flash"],
  synthesizer: ["claude", "opus"],
};
const TICK_MS = 200;
const PACE = 2;
const SAMPLE_REVIEW =
  "## Blocking\n1. `reports/export.py:41` the CSV writer does not escape cells starting with `=`, so a crafted title runs as a formula in Excel. Prefix such cells with `'`.\n## Optional\nNone\nVERDICT: CHANGES";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let listener = () => {};
let ids = 0;
const commands = new Map();

function emit(type, fields = {}) {
  listener({ t: Date.now() / 1000, type, run: "demo", ...fields });
}

async function wait(seconds) {
  await sleep(seconds * 1000);
}

// Run demo agents in parallel while honouring pause, resume, stop and retry from the panel
async function agents(...list) {
  for (const a of list) {
    const [cli, model] = CLI[a.role];
    a.id = `demo-${++ids}-${a.label}`;
    a.left = a.seconds * PACE;
    a.paused = false;
    a.started = Date.now();
    emit("agent_start", { agent: a.id, role: a.role, label: a.label, cli, model, prompt_chars: 18000, tokens_in: 4500 });
  }
  const results = {};
  let open = list.length;
  while (open) {
    await sleep(TICK_MS);
    for (const a of list) {
      if (a.label in results) continue;
      const cmd = commands.get(a.id);
      commands.delete(a.id);
      const status = (state, note = "") => emit("agent_status", { agent: a.id, role: a.role, label: a.label, state, note });
      if (cmd?.action === "pause") { a.paused = true; status("paused"); }
      if (cmd?.action === "resume") { a.paused = false; status("running"); }
      if (cmd?.action === "retry") { a.paused = false; a.left = a.seconds * PACE; status("restarting", cmd.note); status("running"); }
      if (cmd?.action === "stop") {
        results[a.label] = false;
        open -= 1;
        end(a, false, true);
        continue;
      }
      if (a.paused) continue;
      a.left -= TICK_MS / 1000;
      if (a.left <= 0) {
        results[a.label] = true;
        open -= 1;
        end(a, true, false);
      }
    }
  }
  return results;
}

function end(a, ok, stopped) {
  emit("agent_end", {
    agent: a.id, role: a.role, label: a.label, ok, timed_out: false, stopped,
    seconds: Math.round((Date.now() - a.started) / 100) / 10,
    tokens_out: a.summary.length * 2,
    summary: a.summary + (stopped ? "\n[Stopped from the AGentrix office]" : ""),
  });
}

async function gates() {
  for (const gate of ["guards", "checks", "docs", "test-first"]) {
    await wait(1.2);
    emit("gate", { gate, passed: true, detail: "" });
  }
  await wait(1.5);
}

async function taskScene() {
  emit("session", { command: "do", detail: "Add CSV export to the reports page" });
  emit("task_start", { task: "Add CSV export to the reports page", branch: "agx/add-csv-export", quick: false, bug: false });
  await wait(2.5);
  await agents({ role: "planner", label: "planner", seconds: 14, summary: "## Plan\n1. Add `export_csv()` in reports/export.py\n2. Route GET /reports/{id}.csv\n3. Tests first: escaping, empty report, unicode\nCOMPLEXITY: medium" });
  emit("plan", { complexity: "medium" });
  await wait(3);
  await agents({ role: "implementer", label: "implementer", seconds: 18, summary: "Changed reports/export.py, api/routes.py, tests/test_export.py\n## Handoff\nCSV export with a streaming writer." });
  await gates();
  const r = await agents(
    { role: "reviewer_correctness", label: "reviewer_correctness", seconds: 16, summary: SAMPLE_REVIEW },
    { role: "reviewer_quality", label: "reviewer_quality", seconds: 13, summary: "## Blocking\nNone\n## Optional\nName the helper `write_rows`.\nVERDICT: APPROVE" },
  );
  if (r.reviewer_correctness) {
    emit("verdict", { role: "reviewer_quality", approved: true, notes: "Clean and small." });
    emit("verdict", { role: "reviewer_correctness", approved: false, notes: "Escape cells starting with = in reports/export.py:41." });
    await wait(1.5);
    emit("feedback", { attempt: 1, text: "reviewer_correctness requested changes: escape cells starting with = in reports/export.py:41" });
    await wait(4);
    await agents({ role: "implementer", label: "implementer", seconds: 14, summary: "Escaped formula cells and added a regression test." });
    await gates();
    await agents({ role: "reviewer_correctness", label: "reviewer_correctness", seconds: 12, summary: "## Blocking\nNone\nVERDICT: APPROVE" });
    emit("verdict", { role: "reviewer_correctness", approved: true, notes: "Escaping fixed and covered by a test." });
  }
  await wait(2);
  emit("task_end", { outcome: "DONE", detail: "3 files, 142 lines changed, PR opened", branch: "agx/add-csv-export", follow_up: [] });
  await wait(6);
}

async function securityScene() {
  emit("session", { command: "security", detail: "feature/upload-avatars" });
  await wait(2);
  await agents({ role: "reviewer_security", label: "reviewer_security", seconds: 14, summary: "## Blocking\nNone\n## Optional\nLimit avatar size to 2 MB.\nVERDICT: APPROVE" });
  emit("verdict", { role: "reviewer_security", approved: true, notes: "No exploitable risks." });
  await wait(6);
}

async function auditScene() {
  const dims = ["security", "reliability", "performance", "simplicity", "docs_tests", "production"];
  emit("session", { command: "audit", detail: "whole project" });
  emit("audit_start", { dimensions: dims });
  await wait(2);
  await agents(...dims.map((d, i) => ({ role: "auditor", label: d, seconds: 12 + i * 1.5, summary: `## Findings for ${d}\n- 2 issues, 1 quick win` })));
  await agents({ role: "synthesizer", label: "synthesizer", seconds: 12, summary: "# Audit\n12 findings, 3 high. Suggested tasks written." });
  emit("audit_end", { ok: true });
  await wait(8);
}

async function loop() {
  await wait(1.5);
  for (;;) {
    await taskScene();
    await securityScene();
    await auditScene();
  }
}

globalThis.__agxTransport = {
  info: { repo: "demo-project", version: "1.3.0", can_pause: true, demo: true },
  subscribe(handler) {
    listener = handler;
    loop();
  },
  async send({ action, agent, role, label, note }) {
    if (action === "note") {
      emit("note_queued", { role, label, text: note });
      return { message: "Note will be added to its next prompt" };
    }
    if (!agent) return { message: "That person is not running an agent right now" };
    commands.set(agent, { action, note });
    emit("control", { agent, role, label, action, note });
    return { message: `${action} sent` };
  },
};
