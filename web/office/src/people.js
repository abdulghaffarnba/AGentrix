// Faceless low-poly people: build, walk, sit, type, write, talk, cheer
import * as THREE from "three";
import { route } from "./layout.js";

const SKIN = [0xf1c7a5, 0xd9a27c, 0xb57a55, 0x8d5a3b, 0xe8b894, 0x6e4630];
const HAIR = [0x2b2118, 0x3b2a20, 0x111111, 0x6b4a2f, 0x8a8f99, 0x1d1a17];
const WALK_SPEED = 2.6;
const STATUS_COLOR = {
  idle: "#94a3b8", walking: "#94a3b8", working: "#2563eb", paused: "#d97706",
  stopped: "#dc2626", failed: "#dc2626", done: "#16a34a", reporting: "#7c3aed",
};

const shared = {
  geo: {
    thigh: new THREE.CapsuleGeometry(0.095, 0.26, 4, 10),
    shin: new THREE.CapsuleGeometry(0.085, 0.28, 4, 10),
    shoe: new THREE.BoxGeometry(0.15, 0.09, 0.27),
    torso: new THREE.CapsuleGeometry(0.22, 0.42, 6, 14),
    upper: new THREE.CapsuleGeometry(0.068, 0.2, 4, 10),
    fore: new THREE.CapsuleGeometry(0.06, 0.2, 4, 10),
    hand: new THREE.SphereGeometry(0.065, 10, 8),
    neck: new THREE.CylinderGeometry(0.07, 0.08, 0.12, 12),
    head: new THREE.SphereGeometry(0.19, 28, 20),
    hair: new THREE.SphereGeometry(0.2, 28, 16, 0, Math.PI * 2, 0, 1.35),
    badge: new THREE.BoxGeometry(0.09, 0.12, 0.02),
    collar: new THREE.BoxGeometry(0.2, 0.26, 0.02),
    ring: new THREE.RingGeometry(0.42, 0.52, 40),
  },
  trousers: new THREE.MeshStandardMaterial({ color: 0x2a3140, roughness: 0.85 }),
  shoe: new THREE.MeshStandardMaterial({ color: 0x15181d, roughness: 0.6 }),
  white: new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.7 }),
};

function mesh(geo, material, parent, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(geo, material);
  m.position.set(x, y, z);
  m.castShadow = true;
  parent.add(m);
  return m;
}

function pivot(parent, x, y, z) {
  const g = new THREE.Group();
  g.position.set(x, y, z);
  parent.add(g);
  return g;
}

function hashCode(text) {
  let h = 0;
  for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) | 0;
  return Math.abs(h);
}

const damp = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));

function angleDelta(a, b) {
  let d = b - a;
  while (d > Math.PI) d -= Math.PI * 2;
  while (d < -Math.PI) d += Math.PI * 2;
  return d;
}

function drawTag(ctx, name, status, accent) {
  const w = ctx.canvas.width;
  const h = ctx.canvas.height;
  ctx.clearRect(0, 0, w, h);
  ctx.font = "600 40px Inter, Segoe UI, sans-serif";
  const textW = Math.min(ctx.measureText(name).width, w - 120);
  const pillW = textW + 96;
  const x = (w - pillW) / 2;
  ctx.fillStyle = "rgba(255,255,255,0.94)";
  ctx.strokeStyle = "rgba(15,23,42,0.12)";
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.roundRect(x, 18, pillW, 74, 37);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = accent;
  ctx.beginPath();
  ctx.roundRect(x + 14, 37, 8, 36, 4);
  ctx.fill();
  ctx.fillStyle = "#0f172a";
  ctx.fillText(name, x + 38, 69, w - 120);
  ctx.fillStyle = STATUS_COLOR[status] || STATUS_COLOR.idle;
  ctx.beginPath();
  ctx.arc(x + pillW - 26, 55, 9, 0, Math.PI * 2);
  ctx.fill();
}

export class Person {
  constructor({ key, name, role, color, accent, manager = false }) {
    this.key = key;
    this.name = name;
    this.role = role;
    this.accent = accent;
    this.manager = manager;
    this.status = "idle";
    this.pose = "stand";
    this.path = [];
    this.onArrive = null;
    this.heading = 0;
    this.targetHeading = 0;
    this.sitHeight = 0;
    this.phase = Math.random() * 10;
    this.cheerUntil = 0;
    this.agent = null; // current agent run details, shown in the panel
    this.history = [];

    const h = hashCode(key);
    const skin = new THREE.MeshStandardMaterial({ color: SKIN[h % SKIN.length], roughness: 0.75 });
    const hair = new THREE.MeshStandardMaterial({ color: HAIR[(h >> 3) % HAIR.length], roughness: 0.9 });
    this.shirt = new THREE.MeshStandardMaterial({ color, roughness: 0.8 });
    const g = shared.geo;

    this.root = new THREE.Group();
    this.body = pivot(this.root, 0, 0, 0);
    const hipY = 0.86;
    this.legs = [-0.11, 0.11].map((x) => {
      const thigh = pivot(this.body, x, hipY, 0);
      mesh(g.thigh, shared.trousers, thigh, 0, -0.2, 0);
      const knee = pivot(thigh, 0, -0.42, 0);
      mesh(g.shin, shared.trousers, knee, 0, -0.2, 0);
      mesh(g.shoe, shared.shoe, knee, 0, -0.4, 0.05);
      return { thigh, knee };
    });
    this.spine = pivot(this.body, 0, hipY, 0);
    const torso = mesh(g.torso, this.shirt, this.spine, 0, 0.34, 0);
    torso.scale.set(1, 1, 0.72);
    if (manager) {
      mesh(g.collar, shared.white, this.spine, 0, 0.5, 0.155);
    } else {
      mesh(g.badge, new THREE.MeshStandardMaterial({ color: accent, roughness: 0.5 }), this.spine, 0.1, 0.42, 0.165);
    }
    this.arms = [-1, 1].map((side) => {
      const shoulder = pivot(this.spine, side * 0.29, 0.58, 0);
      mesh(g.upper, this.shirt, shoulder, 0, -0.15, 0);
      const elbow = pivot(shoulder, 0, -0.3, 0);
      mesh(g.fore, this.shirt, elbow, 0, -0.14, 0);
      mesh(g.hand, skin, elbow, 0, -0.3, 0);
      return { shoulder, elbow, side };
    });
    mesh(g.neck, skin, this.spine, 0, 0.74, 0);
    this.head = pivot(this.spine, 0, 0.93, 0);
    // A smooth, featureless head; hair on the top and back shows which way they face
    mesh(g.head, skin, this.head);
    const hairCap = mesh(g.hair, hair, this.head, 0, 0.015, -0.015);
    hairCap.rotation.x = -0.55;
    const scale = manager ? 1.04 : 0.95 + ((h >> 5) % 10) / 100;
    this.root.scale.setScalar(scale);

    // Selection ring
    this.ring = new THREE.Mesh(g.ring, new THREE.MeshBasicMaterial({ color: 0x2563eb, transparent: true, opacity: 0.9 }));
    this.ring.rotation.x = -Math.PI / 2;
    this.ring.position.y = 0.02;
    this.ring.visible = false;
    this.root.add(this.ring);

    // Name tag
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 110;
    this.tagCtx = canvas.getContext("2d");
    this.tagTexture = new THREE.CanvasTexture(canvas);
    this.tagTexture.colorSpace = THREE.SRGBColorSpace;
    this.tag = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.tagTexture, depthTest: false, transparent: true }));
    this.tag.scale.set(2.1, 0.45, 1);
    this.tag.position.y = 2.45;
    this.tag.renderOrder = 10;
    this.root.add(this.tag);
    this.redrawTag();

    this.root.traverse((o) => { o.userData.personKey = key; });
  }

  redrawTag() {
    drawTag(this.tagCtx, this.name, this.status, this.accent);
    this.tagTexture.needsUpdate = true;
  }

  setStatus(status) {
    if (status === this.status) return;
    this.status = status;
    this.redrawTag();
  }

  place(spot) {
    this.root.position.set(spot.x, 0, spot.z);
    this.path = [];
    this.arrive(spot);
  }

  walkTo(spot, onArrive = null) {
    const here = { x: this.root.position.x, z: this.root.position.z };
    if (Math.hypot(here.x - spot.x, here.z - spot.z) < 0.05) {
      this.path = [];
      this.onArrive = onArrive;
      this.arrive(spot);
      return;
    }
    this.path = route(here, spot);
    this.finalSpot = spot;
    this.onArrive = onArrive;
    this.sitHeight = 0;
    this.pose = "walk";
  }

  arrive(spot) {
    this.pose = spot.sit ? "sit" : "stand";
    this.sitHeight = spot.sit || 0;
    if (spot.face !== undefined) this.targetHeading = spot.face;
    const cb = this.onArrive;
    this.onArrive = null;
    if (cb) cb(this);
  }

  faceTowards(x, z) {
    this.targetHeading = Math.atan2(x - this.root.position.x, z - this.root.position.z);
  }

  get moving() {
    return this.path.length > 0;
  }

  update(dt, t) {
    this.phase += dt;
    const p = this.root.position;
    let step = WALK_SPEED * dt;
    while (this.path.length && step > 0) {
      const next = this.path[0];
      const dx = next.x - p.x;
      const dz = next.z - p.z;
      const dist = Math.hypot(dx, dz);
      if (dist > 1e-4) this.targetHeading = Math.atan2(dx, dz);
      if (dist <= step) {
        p.x = next.x;
        p.z = next.z;
        step -= dist;
        this.path.shift();
        if (!this.path.length) this.arrive(this.finalSpot);
      } else {
        p.x += (dx / dist) * step;
        p.z += (dz / dist) * step;
        step = 0;
      }
    }
    this.heading += angleDelta(this.heading, this.targetHeading) * (1 - Math.exp(-10 * dt));
    this.root.rotation.y = this.heading;
    this.animate(dt, t);
  }

  animate(dt, t) {
    const s = this.phase;
    const frozen = this.status === "paused";
    const k = frozen ? 0 : 1;
    let thigh = [0, 0], knee = [0, 0], upper = [0.05, 0.05], elbow = [-0.15, -0.15], roll = [0, 0];
    let bodyY = 0, spineX = 0, headX = 0, headY = 0;
    const sitting = this.pose === "sit" || this.pose === "type";

    if (this.pose === "walk") {
      const w = Math.sin(s * 8.4);
      thigh = [w * 0.55, -w * 0.55];
      knee = [Math.max(0, -w) * 0.7, Math.max(0, w) * 0.7];
      upper = [-w * 0.45, w * 0.45];
      elbow = [-0.35, -0.35];
      bodyY = Math.abs(Math.cos(s * 8.4)) * 0.04;
    } else if (sitting) {
      thigh = [-1.5, -1.5];
      knee = [1.45, 1.45];
      bodyY = (this.sitHeight || 0.48) - 0.86;
      spineX = 0.05;
      if (this.pose === "type") {
        const a = Math.sin(s * 14) * 0.08 * k;
        upper = [-0.55 + a, -0.55 - a];
        elbow = [-1.0, -1.0];
        spineX = 0.12;
        headX = 0.12 + Math.sin(s * 0.7) * 0.03 * k;
      }
    } else if (this.pose === "write") {
      upper = [0.05, -2.1 + Math.sin(s * 3) * 0.15 * k];
      elbow = [-0.1, -0.5];
      roll = [0, Math.sin(s * 5) * 0.25 * k];
      headY = Math.sin(s * 0.8) * 0.1 * k;
    } else if (this.pose === "talk") {
      const g = Math.sin(s * 2.3) * k;
      upper = [-0.35 + g * 0.2, -0.2 - g * 0.25];
      elbow = [-1.1 + g * 0.2, -0.9];
      headX = Math.sin(s * 1.7) * 0.06 * k;
      headY = Math.sin(s * 0.9) * 0.15 * k;
    } else if (this.pose === "cheer") {
      upper = [-2.8, -2.8];
      elbow = [-0.2, -0.2];
      bodyY = Math.abs(Math.sin(s * 7)) * 0.18;
    } else {
      // Standing idle: breathing and the odd glance
      spineX = Math.sin(s * 1.6) * 0.012;
      headY = Math.sin(s * 0.35 + this.key.length) * 0.25;
    }
    if (this.cheerUntil > t && this.pose !== "walk" && !sitting) {
      upper = [-2.8, -2.8];
      elbow = [-0.2, -0.2];
      bodyY = Math.abs(Math.sin(s * 7)) * 0.18;
    }

    const r = 14;
    this.body.position.y = damp(this.body.position.y, bodyY, r, dt);
    this.spine.rotation.x = damp(this.spine.rotation.x, spineX, r, dt);
    this.head.rotation.x = damp(this.head.rotation.x, headX, r, dt);
    this.head.rotation.y = damp(this.head.rotation.y, headY, 6, dt);
    this.legs.forEach((leg, i) => {
      leg.thigh.rotation.x = damp(leg.thigh.rotation.x, -thigh[i] * (sitting ? -1 : 1), r, dt);
      leg.knee.rotation.x = damp(leg.knee.rotation.x, knee[i], r, dt);
    });
    this.arms.forEach((arm, i) => {
      arm.shoulder.rotation.x = damp(arm.shoulder.rotation.x, upper[i], r, dt);
      arm.shoulder.rotation.z = damp(arm.shoulder.rotation.z, arm.side * 0.08 + roll[i], r, dt);
      arm.elbow.rotation.x = damp(arm.elbow.rotation.x, elbow[i], r, dt);
    });
    this.ring.material.opacity = 0.6 + Math.sin(t * 4) * 0.25;
  }
}
