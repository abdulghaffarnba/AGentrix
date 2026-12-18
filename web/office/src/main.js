// AGentrix Office: renders the office and turns AGentrix events into people at work
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { drawQualityWall, drawWhiteboard } from "./boards.js";
import { DESKS, ENTRANCE, LOUNGE, MANAGER, MEETING, QUALITY_WALL, WHITEBOARD } from "./layout.js";
import { Person } from "./people.js";
import { addLights, buildOffice } from "./scene.js";

// Roles: who they are, what they wear, and where they work
const ROLES = {
  manager: { name: "Manager", color: 0x1f2a44, accent: "#1d4ed8" },
  planner: { name: "Planner", color: 0x7c3aed, accent: "#7c3aed", work: "board" },
  implementer: { name: "Builder", color: 0x0f766e, accent: "#0d9488", work: "desk" },
  doc_writer: { name: "Writer", color: 0x2563eb, accent: "#2563eb", work: "desk" },
  reviewer_correctness: { name: "Correctness", color: 0xc2410c, accent: "#ea580c", work: "meeting" },
  reviewer_quality: { name: "Quality", color: 0x15803d, accent: "#16a34a", work: "meeting" },
  reviewer_security: { name: "Security", color: 0xb91c1c, accent: "#dc2626", work: "meeting" },
  auditor: { name: "Auditor", color: 0x475569, accent: "#64748b", work: "desk" },
  synthesizer: { name: "Lead auditor", color: 0xa16207, accent: "#ca8a04", work: "board" },
};
const DEFAULT_CREW = ["planner", "implementer", "reviewer_correctness", "reviewer_quality", "reviewer_security"];
const PHRASES = {
  planner: ["Sketching the simplest design…", "Picking the tests first…", "Sizing the task…", "What can we leave out?"],
  implementer: ["Writing the failing test first…", "Implementing the plan…", "Keeping the diff small…", "Running it locally…"],
  doc_writer: ["Writing the architecture notes…", "Updating the README…"],
  reviewer_correctness: ["Tracing the edge cases…", "What if this input is empty?", "Checking error handling…", "Following the data flow…"],
  reviewer_quality: ["Is this the simplest version?", "Names and docstrings…", "Any duplication here?", "Checking the structure…"],
  reviewer_security: ["Following the user input…", "Any secrets in here?", "Auth on the new routes?", "Checking injection paths…"],
  auditor: ["Reading the codebase…", "Noting findings…", "Checking the hot paths…"],
  synthesizer: ["Merging the findings…", "Ranking by impact…", "Writing suggested tasks…"],
};
const TITLES = {
  planner: "Plans the work and sizes it",
  implementer: "Writes the code and tests",
  doc_writer: "Writes the handoff docs",
  reviewer_correctness: "Reviews for bugs and edge cases",
  reviewer_quality: "Reviews simplicity and docs",
  reviewer_security: "Reviews for security risks",
  auditor: "Audits one area of the project",
  synthesizer: "Turns findings into the audit report",
};
const GATE_LABEL = { guards: "Guards", checks: "Checks", docs: "Docs gate", "test-first": "Test-first" };
const CATCH_UP_S = 2;

// Page setup
const token = decodeURIComponent(location.hash.slice(1));
const canvas = document.getElementById("scene");
const $ = (id) => document.getElementById(id);
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "low-power" });
} catch {
  $("nowebgl").hidden = false;
  throw new Error("WebGL unavailable");
}
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.75));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
renderer.outputColorSpace = THREE.SRGBColorSpace;

const scene = new THREE.Scene();
scene.background = new THREE.Color(0xe9edf3);
scene.fog = new THREE.Fog(0xe9edf3, 38, 70);
const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 200);
const HOME_VIEW = { pos: new THREE.Vector3(0, 21, 22.5), target: new THREE.Vector3(0, 0, -0.6) };
camera.position.copy(HOME_VIEW.pos);
const controls = new OrbitControls(camera, canvas);
controls.target.copy(HOME_VIEW.target);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.maxPolarAngle = 1.3;
controls.minDistance = 7;
controls.maxDistance = 42;
controls.screenSpacePanning = false;

addLights(scene);
const office = buildOffice(scene);

// Shared state the boards and panel read
const work = { title: "", heading: "", stage: "", complexity: "", attempt: 0, outcome: "", gates: {}, verdicts: {}, branch: "", session: null };
const redrawBoards = () => {
  drawWhiteboard(office.board, work);
  drawQualityWall(office.quality, work);
};
redrawBoards();

// Spot booking so people do not stand on top of each other
class Spots {
  constructor(spots) {
    this.spots = spots;
    this.taken = new Map();
  }
  take(key, prefer = 0) {
    this.free(key);
    const order = [...this.spots.keys()].map((i) => (i + prefer) % this.spots.length);
    for (const i of order) {
      if (!this.taken.has(i)) {
        this.taken.set(i, key);
        return this.spots[i];
      }
    }
    return this.spots[prefer % this.spots.length];
  }
  free(key) {
    for (const [i, k] of this.taken) if (k === key) this.taken.delete(i);
  }
}
const lounge = new Spots(LOUNGE.spots.map((s) => ({ ...s, face: s.face ?? Math.atan2(LOUNGE.table.x - s.x, LOUNGE.table.z - s.z) })));
const desks = new Spots(DESKS.map((d, i) => ({ ...d.seat, face: Math.PI, sit: 0.5, desk: i })));
const meeting = new Spots(MEETING.spots.map((s) => ({ ...s, face: Math.atan2(MEETING.table.x - s.x, MEETING.table.z - s.z) })));
const boardSpots = new Spots(WHITEBOARD.spots.map((s) => ({ ...s, face: Math.PI })));
const visitors = new Spots(MANAGER.visitors.map((s) => ({ ...s, face: Math.PI })));
const areas = [lounge, desks, meeting, boardSpots, visitors];

// People
const people = new Map();
const pickables = [];
let catchingUp = true;

function roleInfo(role, label) {
  const base = ROLES[role] || { name: role, color: 0x334155, accent: "#475569", work: "desk" };
  if (role === "auditor" && label && label !== role) {
    const pretty = label.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
    return { ...base, name: `Audit · ${pretty}` };
  }
  return base;
}

function addPerson(key, role, label, enter = false) {
  const info = roleInfo(role, label);
  const person = new Person({ key, name: info.name, role, color: info.color, accent: info.accent, manager: role === "manager" });
  person.work = info.work;
  scene.add(person.root);
  person.root.traverse((o) => { if (o.isMesh) pickables.push(o); });
  people.set(key, person);
  if (role === "manager") {
    person.place({ ...MANAGER.seat, sit: 0.5 });
  } else if (enter && !catchingUp) {
    person.place({ ...ENTRANCE, face: Math.PI });
    person.walkTo(lounge.take(key));
  } else {
    person.place(lounge.take(key));
  }
  return person;
}

const manager = addPerson("manager", "manager", "manager");
DEFAULT_CREW.forEach((r) => addPerson(r, r, r));

function personFor(event) {
  const label = event.label || event.role;
  const key = event.role === "auditor" ? `auditor:${label}` : label;
  return people.get(key) || addPerson(key, event.role, label, true);
}

function goHome(person) {
  areas.forEach((a) => a.free(person.key));
  const spot = lounge.take(person.key);
  if (catchingUp) person.place(spot);
  else person.walkTo(spot);
}

function goToWork(person) {
  areas.forEach((a) => a.free(person.key));
  let spot;
  if (person.work === "board") spot = boardSpots.take(person.key);
  else if (person.work === "meeting") spot = meeting.take(person.key);
  else spot = desks.take(person.key, person.role === "implementer" ? 1 : 0);
  const pose = person.work === "board" ? "write" : person.work === "meeting" ? "talk" : "type";
  const start = () => {
    if (person.status !== "working" && person.status !== "paused") return;
    person.pose = pose;
    if (spot.desk !== undefined) setScreen(spot.desk, true);
  };
  person.deskIndex = spot.desk;
  if (catchingUp) {
    person.place(spot);
    start();
  } else {
    person.walkTo(spot, start);
  }
}

function setScreen(index, on) {
  const d = office.desks[index];
  if (!d) return;
  d.screen.emissive.setHex(on ? 0x3b82f6 : 0x1e3a8a);
  d.screen.emissiveIntensity = on ? 0.9 : 0.15;
}

// Speech bubbles (HTML, so text stays crisp)
const bubbleLayer = $("bubbles");
const bubbles = new Map();
function say(person, text, kind = "", ms = 4200) {
  if (catchingUp || !text) return;
  let el = bubbles.get(person.key);
  if (!el) {
    el = document.createElement("div");
    el.className = "bubble";
    bubbleLayer.appendChild(el);
    bubbles.set(person.key, el);
  }
  el.textContent = text;
  el.className = `bubble show ${kind} ${person.manager ? "manager" : ""}`;
  el.dataset.until = String(performance.now() + ms);
}

const projected = new THREE.Vector3();
function placeBubbles() {
  const now = performance.now();
  const w = renderer.domElement.clientWidth;
  const h = renderer.domElement.clientHeight;
  for (const [key, el] of bubbles) {
    const person = people.get(key);
    if (!person || Number(el.dataset.until) < now) {
      el.classList.remove("show");
      continue;
    }
    projected.set(person.root.position.x, person.root.position.y + person.body.position.y + 2.75, person.root.position.z).project(camera);
    if (projected.z > 1) {
      el.classList.remove("show");
      continue;
    }
    el.style.left = `${((projected.x + 1) / 2) * w}px`;
    el.style.top = `${((1 - projected.y) / 2) * h}px`;
  }
}

// Ambient chatter while people work
setInterval(() => {
  // One person speaks at a time, so bubbles do not pile up
  const busy = [...people.values()].filter((p) => p.status === "working" && !p.moving && PHRASES[p.role]);
  if (busy.length && Math.random() < 0.8) {
    const person = busy[Math.floor(Math.random() * busy.length)];
    const lines = PHRASES[person.role];
    say(person, lines[Math.floor(Math.random() * lines.length)], "", 3200);
  }
  const inMeeting = [...people.values()].filter((p) => p.status === "working" && p.work === "meeting" && !p.moving);
  if (inMeeting.length > 1) {
    // Reviewers in the meeting room turn to whoever is talking
    const speaker = inMeeting[Math.floor(Math.random() * inMeeting.length)];
    inMeeting.forEach((p) => { if (p !== speaker) p.faceTowards(speaker.root.position.x, speaker.root.position.z); });
  }
}, 2600);

// Reporting to the manager
function report(person, text, kind) {
  areas.forEach((a) => a.free(person.key));
  if (catchingUp) {
    goHome(person);
    return;
  }
  person.setStatus("reporting");
  say(person, text, kind, 3600);
  const spot = visitors.take(person.key);
  person.walkTo(spot, () => {
    person.pose = "talk";
    say(person, text, kind, 4200);
    manager.pose = "talk";
    setTimeout(() => {
      say(manager, kind === "bad" ? "Understood, let's fix it." : "Thanks, good work.", "", 2600);
      manager.pose = "sit";
    }, 1800);
    setTimeout(() => {
      if (person.status === "reporting") person.setStatus("idle");
      goHome(person);
    }, 4400);
  });
}

// The manager walks over to someone and comes back
let managerBusy = Promise.resolve();
function managerVisit(spot, text, kind = "") {
  if (catchingUp) return;
  managerBusy = managerBusy.then(
    () => new Promise((done) => {
      manager.walkTo(spot, () => {
        manager.pose = "talk";
        say(manager, text, kind, 3800);
        setTimeout(() => manager.walkTo({ ...MANAGER.seat, sit: 0.5 }, () => { manager.pose = "sit"; done(); }), 3600);
      });
    }),
  );
}

function deskVisitSpot(person) {
  const d = DESKS[person.deskIndex ?? 1];
  return { x: d.x + 0.9, z: d.seat.z + 0.5, face: -Math.PI / 2 };
}

function shortLine(text, max = 110) {
  const line = String(text || "").split("\n").map((l) => l.trim()).find((l) => l && !l.startsWith("#")) || "";
  return line.length > max ? `${line.slice(0, max - 1)}…` : line;
}

function reportText(person, event) {
  const s = event.summary || "";
  if (event.stopped) return ["I've stopped.", "bad"];
  if (!event.ok) return [event.timed_out ? "I ran out of time." : "I couldn't finish this one.", "bad"];
  const verdict = /VERDICT:\s*(APPROVE|CHANGES)/i.exec(s);
  if (verdict) return verdict[1].toUpperCase() === "APPROVE" ? ["Approved ✓", "ok"] : ["Changes needed: " + shortLine(s.replace(/VERDICT:.*$/im, "").replace(/^#+.*$/gm, "")), "bad"];
  const complexity = /COMPLEXITY:\s*(small|medium|large)/i.exec(s);
  if (complexity) return [`Plan ready. Complexity: ${complexity[1].toLowerCase()}.`, "ok"];
  if (person.role === "implementer") return ["Code is ready for the gates.", "ok"];
  if (person.role === "auditor") return ["Findings are in.", "ok"];
  if (person.role === "synthesizer") return ["The audit report is written.", "ok"];
  return ["Done.", "ok"];
}

// Activity feed
const feed = $("feed-list");
function log(text, color = "#94a3b8", t = Date.now() / 1000) {
  const li = document.createElement("li");
  const time = new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  li.innerHTML = `<span class="dot" style="background:${color}"></span><time>${time}</time><span></span>`;
  li.lastChild.textContent = text;
  feed.prepend(li);
  while (feed.children.length > 9) feed.lastChild.remove();
}

function setSession(command, detail) {
  const el = $("session");
  el.innerHTML = "";
  const b = document.createElement("b");
  b.textContent = `agentrix ${command}`;
  el.append(b, document.createTextNode(detail ? ` · ${detail}` : ""));
}

// Event handling
function handle(e) {
  const t = e.t || Date.now() / 1000;
  switch (e.type) {
    case "reset":
      for (const p of people.values()) if (p !== manager) { p.setStatus("idle"); p.agent = null; goHome(p); }
      Object.assign(work, { title: "", stage: "", complexity: "", attempt: 0, outcome: "", gates: {}, verdicts: {} });
      redrawBoards();
      return;
    case "session":
      setSession(e.command, e.detail);
      work.session = e;
      log(`agentrix ${e.command}${e.detail ? ` · ${e.detail}` : ""}`, "#1d4ed8", t);
      return;
    case "task_start":
      Object.assign(work, { heading: "CURRENT TASK", title: e.task, stage: e.quick ? "Building" : "Planning", complexity: "", attempt: 1, outcome: "", gates: {}, verdicts: {}, branch: e.branch });
      redrawBoards();
      say(manager, `New task: ${shortLine(e.task, 70)}`, "", 4000);
      log(`New task: ${e.task}`, "#1d4ed8", t);
      return;
    case "plan":
      work.complexity = e.complexity;
      work.stage = "Building";
      redrawBoards();
      log(`Plan ready (${e.complexity})`, "#7c3aed", t);
      return;
    case "audit_start":
      Object.assign(work, { heading: "PROJECT AUDIT", title: `Auditing ${e.dimensions.length} areas: ${e.dimensions.join(", ").replace(/_/g, " ")}`, stage: "Auditing", complexity: "", attempt: 0, outcome: "", gates: {}, verdicts: {} });
      redrawBoards();
      say(manager, "Audit time. Everyone take an area.", "", 3800);
      log("Project audit started", "#475569", t);
      return;
    case "audit_end":
      work.stage = "";
      work.outcome = e.ok ? "DONE" : "STUCK";
      redrawBoards();
      log(e.ok ? "Audit report written" : "Audit finished with errors", e.ok ? "#16a34a" : "#d97706", t);
      return;
    case "agent_start": {
      const p = personFor(e);
      p.agent = { id: e.agent, role: e.role, label: e.label, cli: e.cli, model: e.model, started: t, tokensIn: e.tokens_in, tokensOut: 0, summary: "", state: "working", ok: null };
      p.setStatus("working");
      if (e.role.startsWith("reviewer_")) work.stage = "Reviewing";
      redrawBoards();
      goToWork(p);
      log(`${p.name} started (${e.cli}${e.model && e.model !== e.cli ? ` · ${e.model}` : ""})`, p.accent, t);
      refreshPanel();
      return;
    }
    case "agent_status": {
      const p = personFor(e);
      if (!p.agent) return;
      const map = { paused: "paused", running: "working", restarting: "working", stopped: "stopped" };
      p.agent.state = map[e.state] || p.agent.state;
      p.setStatus(p.agent.state);
      if (e.state === "restarting") {
        say(p, e.note ? "Starting over with your note." : "Starting over.", "", 3000);
        p.agent.started = t;
      }
      if (e.state === "paused") say(p, "Paused.", "", 2400);
      if (e.state === "running") say(p, "Back to it.", "", 2000);
      log(`${p.name}: ${e.state}`, "#d97706", t);
      refreshPanel();
      return;
    }
    case "agent_end": {
      const p = personFor(e);
      if (p.deskIndex !== undefined) setScreen(p.deskIndex, false);
      p.deskIndex = undefined;
      if (p.agent) Object.assign(p.agent, { state: e.stopped ? "stopped" : e.ok ? "done" : "failed", ok: e.ok, seconds: e.seconds, tokensOut: e.tokens_out, summary: e.summary });
      p.history.unshift({ ...p.agent });
      p.history.length = Math.min(p.history.length, 5);
      p.setStatus(e.stopped ? "stopped" : e.ok ? "done" : "failed");
      const [text, kind] = reportText(p, e);
      report(p, text, kind);
      log(`${p.name}: ${text}`, kind === "bad" ? "#dc2626" : "#16a34a", t);
      setTimeout(() => { if (!p.agent || p.agent.state !== "working") p.setStatus("idle"); }, 9000);
      refreshPanel();
      return;
    }
    case "gate":
      work.gates[e.gate] = e.passed;
      work.stage = "Gates";
      redrawBoards();
      log(`${GATE_LABEL[e.gate] || e.gate}: ${e.passed ? "pass" : "fail"}`, e.passed ? "#16a34a" : "#dc2626", t);
      if (!e.passed && !catchingUp) say(manager, `${GATE_LABEL[e.gate] || e.gate} failed.`, "bad", 3000);
      refreshPanel();
      return;
    case "verdict": {
      const key = (ROLES[e.role] || { name: e.role }).name;
      work.verdicts[key] = e.approved;
      redrawBoards();
      refreshPanel();
      return;
    }
    case "feedback": {
      work.attempt = (e.attempt || 1) + 1;
      work.gates = {};
      work.verdicts = {};
      work.stage = "Fixing";
      redrawBoards();
      const builder = people.get("implementer");
      if (builder) managerVisit(deskVisitSpot(builder), `Round ${work.attempt}: ${shortLine(e.text, 90)}`, "bad");
      log(`Sent back for attempt ${work.attempt}`, "#d97706", t);
      return;
    }
    case "task_end": {
      work.outcome = e.outcome;
      work.stage = "";
      redrawBoards();
      const good = e.outcome === "DONE";
      say(manager, good ? `Done. ${shortLine(e.detail, 80)}` : `${e.outcome}: ${shortLine(e.detail, 80)}`, good ? "ok" : "bad", 5200);
      if (good && !catchingUp) {
        const until = clock.getElapsed() + 2.2;
        for (const p of people.values()) if (!p.moving && p.status !== "working") p.cheerUntil = until;
      }
      log(`Task ${e.outcome}${e.branch ? ` · ${e.branch}` : ""}`, good ? "#16a34a" : "#dc2626", t);
      refreshPanel();
      return;
    }
    case "note_queued":
    case "note_delivered": {
      const p = personFor(e);
      say(p, e.type === "note_queued" ? "Noted. I'll use it next time." : "Using your note.", "", 2800);
      log(`${p.name} ${e.type === "note_queued" ? "got a note" : "is using your note"}`, "#7c3aed", t);
      return;
    }
    case "control":
      log(`You sent ${e.action} to ${(ROLES[e.role] || { name: e.label }).name}`, "#0f172a", t);
      return;
    default:
  }
}

// Details panel
let selected = null;
const panel = $("panel");
const panelBody = $("panel-body");

function fmtSeconds(s) {
  if (!Number.isFinite(s)) return "—";
  const m = Math.floor(s / 60);
  return m ? `${m}m ${Math.round(s % 60)}s` : `${Math.round(s)}s`;
}

function el(tag, attrs = {}, text = "") {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text) node.textContent = text;
  return node;
}

function facts(rows) {
  const dl = el("dl", { class: "facts" });
  for (const [k, v] of rows) dl.append(el("dt", {}, k), el("dd", {}, v || "—"));
  return dl;
}

function renderPanel() {
  panelBody.innerHTML = "";
  const p = selected;
  if (!p) return;
  const who = el("div", { class: "who" });
  const avatar = el("div", { class: "avatar" }, p.name.slice(0, 2).toUpperCase());
  avatar.style.background = p.accent;
  const title = el("div");
  title.append(el("h3", {}, p.name), el("p", {}, p.manager ? "Runs the pipeline and decides" : TITLES[p.role] || p.role.replace(/_/g, " ")));
  who.append(avatar, title);
  panelBody.append(who);
  const status = p.agent?.state || p.status;
  panelBody.append(el("span", { class: `status ${status}` }, status));

  if (p.manager) {
    panelBody.append(facts([
      ["Command", work.session ? `agentrix ${work.session.command}` : ""],
      ["Working on", work.title],
      ["Stage", work.stage || (work.outcome ? "Finished" : "")],
      ["Attempt", work.attempt ? String(work.attempt) : ""],
      ["Branch", work.branch],
      ["Outcome", work.outcome],
    ]));
    panelBody.append(el("div", { class: "section-title" }, "Gates"));
    const gates = el("div", { class: "gates" });
    for (const [k, label] of Object.entries(GATE_LABEL)) {
      const v = work.gates[k];
      gates.append(el("span", {}, label), el("span", { class: `pill ${v === true ? "ok" : v === false ? "bad" : ""}` }, v === true ? "pass" : v === false ? "fail" : "—"));
    }
    for (const [k, v] of Object.entries(work.verdicts)) gates.append(el("span", {}, `${k} review`), el("span", { class: `pill ${v ? "ok" : "bad"}` }, v ? "approve" : "changes"));
    panelBody.append(gates);
    return;
  }

  const a = p.agent;
  const elapsed = a ? (a.state === "working" || a.state === "paused" ? Date.now() / 1000 - a.started : a.seconds) : NaN;
  panelBody.append(facts([
    ["Agent", a ? `${a.cli}${a.model && a.model !== a.cli ? ` · ${a.model}` : ""}` : ""],
    ["Working on", a ? work.title : ""],
    ["Time", a ? fmtSeconds(elapsed) : ""],
    ["Tokens (est.)", a ? `~${(a.tokensIn || 0).toLocaleString()} in · ~${(a.tokensOut || 0).toLocaleString()} out` : ""],
  ]));

  const running = a && (a.state === "working" || a.state === "paused");
  panelBody.append(el("div", { class: "section-title" }, "Control"));
  const controls = el("div", { class: "controls" });
  const pauseBtn = el("button", { class: "btn" }, a?.state === "paused" ? "Resume" : "Pause");
  pauseBtn.disabled = !running || !info.can_pause;
  pauseBtn.onclick = () => send(a?.state === "paused" ? "resume" : "pause", p);
  const stopBtn = el("button", { class: "btn danger" }, "Stop");
  stopBtn.disabled = !running;
  stopBtn.onclick = () => send("stop", p);
  controls.append(pauseBtn, stopBtn);
  panelBody.append(controls);

  panelBody.append(el("div", { class: "section-title" }, "Talk"));
  const note = el("textarea", { placeholder: running ? "e.g. Keep the public API unchanged." : "A note for its next prompt…", maxlength: "2000" });
  panelBody.append(note);
  const talk = el("div", { class: "controls" });
  const retry = el("button", { class: "btn primary" }, "Restart with note");
  retry.disabled = !running;
  retry.onclick = () => send("retry", p, note.value).then(() => { note.value = ""; });
  const later = el("button", { class: "btn" }, "Add to next prompt");
  later.onclick = () => { if (note.value.trim()) send("note", p, note.value).then(() => { note.value = ""; }); };
  talk.append(retry, later);
  panelBody.append(talk);
  panelBody.append(el("p", { class: "help" }, "Agents run headless, so they can't read messages mid-run. Restart begins this run again with your note; otherwise the note goes with its next prompt."));

  if (a?.summary) {
    panelBody.append(el("div", { class: "section-title" }, "Latest output"));
    panelBody.append(el("pre", { class: "out" }, a.summary));
  }
}

function refreshPanel() {
  if (selected && !panel.hidden && !panel.contains(document.activeElement)) renderPanel();
}
setInterval(refreshPanel, 1000);

function select(person) {
  if (selected) selected.ring.visible = false;
  selected = person;
  if (person) {
    person.ring.visible = true;
    panel.hidden = false;
    document.body.classList.add("panel-open");
    renderPanel();
  } else {
    panel.hidden = true;
    document.body.classList.remove("panel-open");
  }
}
$("panel-close").onclick = () => select(null);
$("reset-view").onclick = () => {
  camera.position.copy(HOME_VIEW.pos);
  controls.target.copy(HOME_VIEW.target);
};

// Clicking people
const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
let downAt = null;
function personAt(ev) {
  const rect = canvas.getBoundingClientRect();
  pointer.set(((ev.clientX - rect.left) / rect.width) * 2 - 1, -((ev.clientY - rect.top) / rect.height) * 2 + 1);
  raycaster.setFromCamera(pointer, camera);
  const hit = raycaster.intersectObjects(pickables, false)[0];
  return hit ? people.get(hit.object.userData.personKey) : null;
}
canvas.addEventListener("pointerdown", (ev) => { downAt = [ev.clientX, ev.clientY]; });
canvas.addEventListener("pointerup", (ev) => {
  if (downAt && Math.hypot(ev.clientX - downAt[0], ev.clientY - downAt[1]) < 6) select(personAt(ev));
  downAt = null;
});
canvas.addEventListener("pointermove", (ev) => {
  if (ev.buttons) return;
  canvas.style.cursor = personAt(ev) ? "pointer" : "grab";
});

// Server connection; the standalone demo build swaps in an in-browser transport
const transport = globalThis.__agxTransport;
let info = { can_pause: true, demo: false };
function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 2600);
}

async function send(action, person, note = "") {
  const a = person.agent || {};
  if (transport) {
    const res = await transport.send({ action, agent: a.id || "", role: person.role, label: a.label || person.role, note });
    toast(res.message);
    return;
  }
  try {
    const res = await fetch("/control", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-AGX-Token": token },
      body: JSON.stringify({ action, agent: a.id || "", role: person.role, label: a.label || person.role, note }),
    });
    const body = await res.json().catch(() => ({}));
    toast(body.message || (res.ok ? "Sent" : "Could not send"));
  } catch {
    toast("The office server is not reachable");
  }
}

function setConn(state, text) {
  const c = $("conn");
  c.className = `conn ${state}`;
  c.lastChild.textContent = text;
}

async function connect() {
  if (transport) {
    info = transport.info;
    $("mode").textContent = "Demo";
    $("mode").classList.add("demo");
    setConn("on", "Playing");
    transport.subscribe((event) => {
      catchingUp = false;
      handle(event);
    });
    return;
  }
  try {
    const res = await fetch(`/api/info?token=${encodeURIComponent(token)}`);
    if (!res.ok) throw new Error("forbidden");
    info = await res.json();
    $("mode").textContent = info.demo ? "Demo" : "Live";
    $("mode").classList.toggle("demo", info.demo);
    document.title = `${info.repo} · AGentrix Office`;
  } catch {
    setConn("off", "Open the link from agentrix office");
    return;
  }
  const connectedAt = Date.now() / 1000;
  catchingUp = true;
  const source = new EventSource(`/events?token=${encodeURIComponent(token)}`);
  source.onopen = () => setConn("on", "Live");
  source.onerror = () => setConn("off", "Reconnecting…");
  source.onmessage = (msg) => {
    let event;
    try { event = JSON.parse(msg.data); } catch { return; }
    catchingUp = (event.t || 0) < connectedAt - CATCH_UP_S;
    handle(event);
    catchingUp = false;
  };
}
connect();

// Render loop
const clock = new THREE.Timer();
function resize() {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  if (canvas.width !== Math.floor(w * renderer.getPixelRatio()) || canvas.height !== Math.floor(h * renderer.getPixelRatio())) {
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
}
function frame() {
  clock.update();
  // Slow machines get big frame gaps; cap them so walks keep real time without teleporting
  const dt = Math.min(clock.getDelta(), 0.25);
  const t = clock.getElapsed();
  resize();
  controls.update();
  for (const p of people.values()) p.update(dt, t);
  office.meetScreen.emissiveIntensity = [...people.values()].some((p) => p.work === "meeting" && p.status === "working") ? 0.7 : 0.12;
  renderer.render(scene, camera);
  placeBubbles();
  requestAnimationFrame(frame);
}
frame();
window.__office = { people, work, handle, camera, controls };
