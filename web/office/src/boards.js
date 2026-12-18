// Canvas drawings for the whiteboard (current task) and the quality wall (gates and verdicts)

const FONT = "Inter, Segoe UI, sans-serif";
const OUTCOME_COLOR = { DONE: "#16a34a", STUCK: "#d97706", BLOCKED: "#dc2626" };

function wrap(ctx, text, maxWidth, maxLines) {
  const words = String(text || "").split(/\s+/);
  const lines = [];
  let line = "";
  for (const word of words) {
    const test = line ? `${line} ${word}` : word;
    if (ctx.measureText(test).width > maxWidth && line) {
      lines.push(line);
      line = word;
      if (lines.length === maxLines) break;
    } else {
      line = test;
    }
  }
  if (lines.length < maxLines && line) lines.push(line);
  if (lines.length === maxLines && words.join(" ").length > lines.join(" ").length) {
    lines[maxLines - 1] = lines[maxLines - 1].replace(/\s*\S*$/, " …");
  }
  return lines;
}

function chip(ctx, x, y, text, bg, fg) {
  ctx.font = `600 34px ${FONT}`;
  const w = ctx.measureText(text).width + 40;
  ctx.fillStyle = bg;
  ctx.beginPath();
  ctx.roundRect(x, y, w, 56, 28);
  ctx.fill();
  ctx.fillStyle = fg;
  ctx.fillText(text, x + 20, y + 40);
  return x + w + 12;
}

export function drawWhiteboard(board, state) {
  const { canvas, texture } = board;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.fillStyle = "#fbfcfd";
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = "#cbd5e1";
  ctx.lineWidth = 10;
  ctx.strokeRect(5, 5, w - 10, h - 10);

  ctx.fillStyle = "#64748b";
  ctx.font = `700 32px ${FONT}`;
  ctx.fillText(state.heading || "CURRENT WORK", 48, 66);
  ctx.fillStyle = "#0f172a";
  ctx.font = `700 66px ${FONT}`;
  const lines = wrap(ctx, state.title || "Waiting for a task…", w - 96, 3);
  lines.forEach((line, i) => ctx.fillText(line, 48, 150 + i * 78));

  let x = 48;
  const y = h - 104;
  if (state.stage) x = chip(ctx, x, y, state.stage, "#dbeafe", "#1e40af");
  if (state.complexity) x = chip(ctx, x, y, `Complexity: ${state.complexity}`, "#ede9fe", "#5b21b6");
  if (state.attempt > 1) x = chip(ctx, x, y, `Attempt ${state.attempt}`, "#fef3c7", "#92400e");
  if (state.outcome) chip(ctx, x, y, state.outcome, OUTCOME_COLOR[state.outcome] || "#334155", "#ffffff");

  // Marker doodles: a few strokes so it reads as a whiteboard
  ctx.strokeStyle = "rgba(37,99,235,0.35)";
  ctx.lineWidth = 5;
  ctx.beginPath();
  ctx.moveTo(w - 260, 90);
  ctx.bezierCurveTo(w - 200, 40, w - 120, 140, w - 60, 80);
  ctx.stroke();
  texture.needsUpdate = true;
}

const GATES = [
  ["guards", "Guards"],
  ["checks", "Your checks"],
  ["docs", "Docs gate"],
  ["test-first", "Test-first"],
];

export function drawQualityWall(board, state) {
  const { canvas, texture } = board;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, "#0b1324");
  grad.addColorStop(1, "#111c33");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, w, h);

  ctx.fillStyle = "#93c5fd";
  ctx.font = `600 30px ${FONT}`;
  ctx.fillText("QUALITY GATES", 48, 68);
  ctx.fillStyle = "#64748b";
  ctx.font = `500 26px ${FONT}`;
  ctx.fillText(state.attempt ? `attempt ${state.attempt}` : "", w - 200, 68);

  GATES.forEach(([key, label], i) => {
    const y = 120 + i * 78;
    const value = state.gates[key];
    ctx.fillStyle = "rgba(255,255,255,0.05)";
    ctx.beginPath();
    ctx.roundRect(40, y, w - 80, 62, 14);
    ctx.fill();
    ctx.fillStyle = "#e2e8f0";
    ctx.font = `600 30px ${FONT}`;
    ctx.fillText(label, 70, y + 41);
    const color = value === true ? "#22c55e" : value === false ? "#ef4444" : "#334155";
    const text = value === true ? "PASS" : value === false ? "FAIL" : "—";
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(w - 170, y + 31, 13, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = value === undefined ? "#64748b" : "#e2e8f0";
    ctx.font = `700 26px ${FONT}`;
    ctx.fillText(text, w - 140, y + 41);
  });

  const reviews = Object.entries(state.verdicts);
  ctx.fillStyle = "#93c5fd";
  ctx.font = `600 26px ${FONT}`;
  ctx.fillText("REVIEWS", 48, 470);
  let x = 48;
  if (!reviews.length) {
    ctx.fillStyle = "#64748b";
    ctx.font = `500 26px ${FONT}`;
    ctx.fillText("None yet", x, 520);
  }
  for (const [name, approved] of reviews) {
    ctx.font = `600 24px ${FONT}`;
    const label = `${name} ${approved ? "✓" : "✗"}`;
    const bw = ctx.measureText(label).width + 30;
    if (x + bw > w - 40) break;
    ctx.fillStyle = approved ? "rgba(34,197,94,0.18)" : "rgba(239,68,68,0.2)";
    ctx.beginPath();
    ctx.roundRect(x, 494, bw, 46, 23);
    ctx.fill();
    ctx.fillStyle = approved ? "#86efac" : "#fca5a5";
    ctx.fillText(label, x + 15, 526);
    x += bw + 12;
  }
  texture.needsUpdate = true;
}
