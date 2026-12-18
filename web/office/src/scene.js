// Builds the office: floor, walls, glass rooms, furniture, boards and lighting
import * as THREE from "three";
import { DESKS, FLOOR, LOUNGE, MANAGER, MEETING, QUALITY_WALL, WHITEBOARD } from "./layout.js";

const mat = (color, opts = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.8, metalness: 0, ...opts });
const M = {
  floor: mat(0xe4d9c8, { roughness: 0.9 }),
  carpet: mat(0xbfc8d6, { roughness: 1 }),
  wall: mat(0xf3f1ec),
  accent: mat(0x1f2a44, { roughness: 0.7 }),
  wood: mat(0xb98a5e, { roughness: 0.6 }),
  woodDark: mat(0x6f4e37, { roughness: 0.6 }),
  white: mat(0xf8fafc, { roughness: 0.5 }),
  metal: mat(0x9aa3ae, { roughness: 0.35, metalness: 0.6 }),
  black: mat(0x1e232b, { roughness: 0.5 }),
  chair: mat(0x2b3240, { roughness: 0.7 }),
  sofa: mat(0x47607d, { roughness: 0.95 }),
  cushion: mat(0x5b7698, { roughness: 1 }),
  pot: mat(0xe7e1d7, { roughness: 0.8 }),
  leaf: mat(0x3f7d4e, { roughness: 0.9 }),
  leaf2: mat(0x5c9a5f, { roughness: 0.9 }),
  glass: new THREE.MeshStandardMaterial({ color: 0xcfe6ff, transparent: true, opacity: 0.16, roughness: 0.05, metalness: 0.1, depthWrite: false }),
  frame: mat(0x8d96a3, { roughness: 0.4, metalness: 0.5 }),
  windowGlow: new THREE.MeshStandardMaterial({ color: 0xdbeafe, emissive: 0xbfdbfe, emissiveIntensity: 0.55, roughness: 0.2 }),
};

function box(w, h, d, material, x, y, z, parent) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material);
  m.position.set(x, y, z);
  m.castShadow = true;
  m.receiveShadow = true;
  parent.add(m);
  return m;
}

function cyl(rt, rb, h, material, x, y, z, parent, seg = 16) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, seg), material);
  m.position.set(x, y, z);
  m.castShadow = true;
  m.receiveShadow = true;
  parent.add(m);
  return m;
}

function plant(x, z, parent, scale = 1) {
  const g = new THREE.Group();
  cyl(0.22, 0.17, 0.42, M.pot, 0, 0.21, 0, g);
  const leafGeo = new THREE.IcosahedronGeometry(0.28, 0);
  [[0, 0.68, 0, M.leaf], [0.16, 0.86, 0.06, M.leaf2], [-0.14, 0.92, -0.05, M.leaf], [0.02, 1.1, 0.02, M.leaf2]].forEach(([lx, ly, lz, lm]) => {
    const l = new THREE.Mesh(leafGeo, lm);
    l.position.set(lx, ly, lz);
    l.rotation.set(lx * 3, ly * 2, lz);
    l.castShadow = true;
    g.add(l);
  });
  g.position.set(x, 0, z);
  g.scale.setScalar(scale);
  parent.add(g);
}

function officeChair(x, z, rotY, parent) {
  const g = new THREE.Group();
  cyl(0.03, 0.03, 0.38, M.metal, 0, 0.22, 0, g, 8);
  cyl(0.28, 0.28, 0.04, M.black, 0, 0.04, 0, g, 5);
  box(0.5, 0.08, 0.48, M.chair, 0, 0.46, 0, g);
  box(0.48, 0.55, 0.07, M.chair, 0, 0.78, 0.24, g);
  g.position.set(x, 0, z);
  g.rotation.y = rotY;
  parent.add(g);
  return g;
}

function screenMaterial() {
  return new THREE.MeshStandardMaterial({ color: 0x0b1220, emissive: 0x1e3a8a, emissiveIntensity: 0.15, roughness: 0.3 });
}

function desk(x, z, parent) {
  const g = new THREE.Group();
  box(1.7, 0.05, 0.9, M.white, 0, 0.74, 0, g);
  [[-0.8, -0.4], [0.8, -0.4], [-0.8, 0.4], [0.8, 0.4]].forEach(([lx, lz]) => box(0.05, 0.72, 0.05, M.metal, lx, 0.36, lz, g));
  box(1.7, 0.45, 0.03, M.accent, 0, 0.98, -0.46, g); // privacy panel
  const screen = screenMaterial();
  box(0.06, 0.25, 0.06, M.black, 0, 0.88, -0.22, g);
  const mon = box(0.78, 0.46, 0.04, M.black, 0, 1.18, -0.24, g);
  const face = new THREE.Mesh(new THREE.PlaneGeometry(0.72, 0.4), screen);
  face.position.set(0, 1.18, -0.218);
  g.add(face);
  box(0.42, 0.02, 0.14, M.black, 0, 0.775, 0.12, g); // keyboard
  cyl(0.04, 0.035, 0.1, M.white, 0.55, 0.82, 0.1, g, 10); // mug
  g.position.set(x, 0, z);
  parent.add(g);
  officeChair(x, z + 0.8, 0, parent);
  return { group: g, screen, monitor: mon };
}

function glassWall(x1, z1, x2, z2, parent, gaps = []) {
  // A straight glass partition with aluminium frame; gaps are [from, to] along the wall in metres
  const len = Math.hypot(x2 - x1, z2 - z1);
  const ang = Math.atan2(z2 - z1, x2 - x1);
  const pieces = [];
  let cur = 0;
  for (const [a, b] of [...gaps].sort((p, q) => p[0] - q[0])) { pieces.push([cur, a]); cur = b; }
  pieces.push([cur, len]);
  for (const [a, b] of pieces) {
    if (b - a < 0.05) continue;
    const mid = (a + b) / 2;
    const cx = x1 + Math.cos(ang) * mid;
    const cz = z1 + Math.sin(ang) * mid;
    const pane = new THREE.Mesh(new THREE.BoxGeometry(b - a, 2.5, 0.03), M.glass);
    pane.position.set(cx, 1.3, cz);
    pane.rotation.y = -ang;
    pane.renderOrder = 2;
    parent.add(pane);
    const top = box(b - a, 0.05, 0.06, M.frame, cx, 2.57, cz, parent);
    top.rotation.y = -ang;
    const base = box(b - a, 0.06, 0.06, M.frame, cx, 0.03, cz, parent);
    base.rotation.y = -ang;
    for (const end of [a, b]) {
      box(0.06, 2.6, 0.06, M.frame, x1 + Math.cos(ang) * end, 1.3, z1 + Math.sin(ang) * end, parent);
    }
  }
}

function sofa(x, z, rotY, parent) {
  const g = new THREE.Group();
  box(2.4, 0.42, 0.9, M.sofa, 0, 0.21, 0, g);
  box(2.4, 0.55, 0.22, M.sofa, 0, 0.62, 0.34, g);
  box(0.22, 0.32, 0.9, M.sofa, -1.1, 0.58, 0, g);
  box(0.22, 0.32, 0.9, M.sofa, 1.1, 0.58, 0, g);
  box(0.95, 0.12, 0.6, M.cushion, -0.5, 0.48, -0.05, g);
  box(0.95, 0.12, 0.6, M.cushion, 0.5, 0.48, -0.05, g);
  g.position.set(x, 0, z);
  g.rotation.y = rotY;
  parent.add(g);
}

function windowStrip(parent) {
  // Daylight windows on the back wall
  for (const x of [-11.5, -8.5, 2.2, 5.2, 8.5, 11.5]) {
    const w = new THREE.Mesh(new THREE.PlaneGeometry(2.2, 1.5), M.windowGlow);
    w.position.set(x, 1.85, -9.38);
    parent.add(w);
    box(2.3, 0.06, 0.08, M.frame, x, 1.08, -9.36, parent);
    box(2.3, 0.06, 0.08, M.frame, x, 2.62, -9.36, parent);
    box(0.06, 1.55, 0.08, M.frame, x, 1.85, -9.36, parent);
  }
}

export function makeBoardTexture(width, height) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return { canvas, texture };
}

export function buildOffice(scene) {
  const root = new THREE.Group();
  scene.add(root);
  const { w, d } = FLOOR;

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, d), M.floor);
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  root.add(floor);
  // Carpet zones: work area and lounge
  const carpet = new THREE.Mesh(new THREE.PlaneGeometry(12.5, 6.6), M.carpet);
  carpet.rotation.x = -Math.PI / 2;
  carpet.position.set(1, 0.005, 3.6);
  carpet.receiveShadow = true;
  root.add(carpet);
  const rug = new THREE.Mesh(new THREE.CircleGeometry(2.3, 40), mat(0xd6c7b2, { roughness: 1 }));
  rug.rotation.x = -Math.PI / 2;
  rug.position.set(LOUNGE.table.x, 0.006, LOUNGE.table.z);
  rug.receiveShadow = true;
  root.add(rug);

  // Back and side walls (the front is open so the camera can look in)
  box(w, 3, 0.25, M.wall, 0, 1.5, -d / 2 - 0.12, root);
  box(0.25, 3, d, M.wall, -w / 2 - 0.12, 1.5, 0, root);
  box(0.25, 3, d, M.wall, w / 2 + 0.12, 1.5, 0, root);
  box(4.4, 2.2, 0.05, M.accent, WHITEBOARD.x, 1.5, -d / 2 + 0.02, root); // accent panel behind board
  windowStrip(root);

  // Manager's glass office
  glassWall(-5, -9.4, -5, -2, root, [[4.9, 6.6]]);
  glassWall(-14, -2, -5, -2, root, []);
  const mDesk = new THREE.Group();
  box(2.4, 0.06, 1.1, M.wood, 0, 0.75, 0, mDesk);
  box(2.3, 0.72, 0.06, M.woodDark, 0, 0.36, -0.5, mDesk);
  box(0.06, 0.72, 1.0, M.woodDark, -1.15, 0.36, 0, mDesk);
  box(0.06, 0.72, 1.0, M.woodDark, 1.15, 0.36, 0, mDesk);
  mDesk.position.set(MANAGER.desk.x, 0, MANAGER.desk.z);
  root.add(mDesk);
  const managerScreen = screenMaterial();
  box(0.9, 0.5, 0.04, M.black, MANAGER.desk.x, 1.2, MANAGER.desk.z - 0.25, root);
  const mFace = new THREE.Mesh(new THREE.PlaneGeometry(0.84, 0.44), managerScreen);
  mFace.position.set(MANAGER.desk.x, 1.2, MANAGER.desk.z - 0.272);
  mFace.rotation.y = Math.PI;
  root.add(mFace);
  officeChair(MANAGER.seat.x, MANAGER.seat.z, Math.PI, root);
  box(1.8, 2.0, 0.4, M.woodDark, -12.4, 1.0, -8.9, root); // bookshelf
  for (let i = 0; i < 9; i++) box(0.12, 0.34, 0.26, [M.accent, M.sofa, M.white][i % 3], -13.1 + i * 0.17, 1.38, -8.85, root);
  plant(-6, -8.6, root, 1.2);
  box(0.12, 0.6, 0.9, M.accent, -13.9, 1.6, -5.4, root); // framed art
  // Name plate on the glass
  const plate = makeBoardTexture(512, 96);
  const pctx = plate.canvas.getContext("2d");
  pctx.fillStyle = "#0f172a";
  pctx.font = "600 44px Inter, Segoe UI, sans-serif";
  pctx.fillText("Manager", 24, 64);
  plate.texture.needsUpdate = true;
  const plateMesh = new THREE.Mesh(new THREE.PlaneGeometry(1.6, 0.3), new THREE.MeshBasicMaterial({ map: plate.texture, transparent: true }));
  plateMesh.position.set(-9.5, 2.2, -1.98);
  root.add(plateMesh);

  // Planning wall: whiteboard
  const board = makeBoardTexture(1024, 512);
  const boardMesh = new THREE.Mesh(new THREE.PlaneGeometry(4, 2), new THREE.MeshStandardMaterial({ map: board.texture, roughness: 0.4 }));
  boardMesh.position.set(WHITEBOARD.x, 1.55, WHITEBOARD.z + 0.08);
  root.add(boardMesh);
  box(4.1, 0.06, 0.12, M.frame, WHITEBOARD.x, 0.52, WHITEBOARD.z + 0.1, root);

  // Meeting room
  glassWall(5, -2, 5, -9.4, root, [[0.4, 1.9]]);
  glassWall(5, -2, 14, -2, root, []);
  const table = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, 0.07, 40), M.wood);
  table.scale.set(1.7, 1, 0.95);
  table.position.set(MEETING.table.x, 0.74, MEETING.table.z);
  table.castShadow = true;
  table.receiveShadow = true;
  root.add(table);
  cyl(0.18, 0.3, 0.72, M.metal, MEETING.table.x, 0.36, MEETING.table.z, root);
  [[-2.3, 0, Math.PI / 2], [2.3, 0, -Math.PI / 2]].forEach(([dx, dz, r]) => officeChair(MEETING.table.x + dx, MEETING.table.z + dz, r, root));
  const meetScreen = screenMaterial();
  box(2.6, 1.5, 0.08, M.black, MEETING.table.x, 1.7, -9.25, root);
  const ms = new THREE.Mesh(new THREE.PlaneGeometry(2.5, 1.4), meetScreen);
  ms.position.set(MEETING.table.x, 1.7, -9.2);
  root.add(ms);
  plant(13.2, -8.6, root, 1.1);

  // Desks
  const desks = DESKS.map((dsk) => desk(dsk.x, dsk.z, root));

  // Quality wall: big screen on the right wall
  const quality = makeBoardTexture(1024, 640);
  box(0.1, 2.1, 3.5, M.black, QUALITY_WALL.x + 0.05, 1.6, QUALITY_WALL.z, root);
  const qMesh = new THREE.Mesh(new THREE.PlaneGeometry(3.3, 2.0), new THREE.MeshBasicMaterial({ map: quality.texture }));
  qMesh.position.set(QUALITY_WALL.x - 0.01, 1.6, QUALITY_WALL.z);
  qMesh.rotation.y = -Math.PI / 2;
  root.add(qMesh);
  plant(13.3, 0.6, root);
  plant(13.3, 5.6, root);
  box(0.9, 1.9, 0.7, M.black, 12.9, 0.95, 8.2, root); // server rack
  for (let i = 0; i < 6; i++) {
    const led = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.03, 0.02), new THREE.MeshBasicMaterial({ color: i % 2 ? 0x22c55e : 0x38bdf8 }));
    led.position.set(12.9, 0.5 + i * 0.25, 7.84);
    root.add(led);
  }

  // Lounge
  sofa(LOUNGE.table.x, LOUNGE.table.z + 1.9, 0, root);
  sofa(LOUNGE.table.x - 2.4, LOUNGE.table.z + 0.2, -Math.PI / 2, root);
  box(1.4, 0.06, 0.8, M.wood, LOUNGE.table.x, 0.42, LOUNGE.table.z, root);
  box(1.2, 0.38, 0.6, M.woodDark, LOUNGE.table.x, 0.2, LOUNGE.table.z, root);
  box(2.2, 0.95, 0.6, M.white, -12.6, 0.47, 2.6, root); // counter
  box(0.45, 0.55, 0.4, M.black, -12.9, 1.22, 2.6, root); // coffee machine
  box(0.3, 0.06, 0.25, M.metal, -12.9, 1.0, 2.3, root);
  plant(-13.2, 8.6, root, 1.3);
  plant(-6.2, 8.6, root);
  plant(-6, 1.2, root, 0.9);
  plant(8.6, 8.5, root);

  // Ceiling-light pools for warmth (cheap: emissive discs, no extra lights)
  const lamp = new THREE.MeshBasicMaterial({ color: 0xfff7e6, transparent: true, opacity: 0.08 });
  for (const [x, z] of [[1, 3], [-9.5, -5.5], [9, -5.6], [-9.6, 6.4]]) {
    const pool = new THREE.Mesh(new THREE.CircleGeometry(2.6, 32), lamp);
    pool.rotation.x = -Math.PI / 2;
    pool.position.set(x, 0.01, z);
    root.add(pool);
  }

  return {
    desks,
    managerScreen,
    meetScreen,
    board,
    quality,
  };
}

export function addLights(scene) {
  scene.add(new THREE.HemisphereLight(0xffffff, 0xcfc6ba, 1.15));
  const sun = new THREE.DirectionalLight(0xfff1dd, 2.1);
  sun.position.set(9, 18, 12);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  const c = sun.shadow.camera;
  c.left = -17; c.right = 17; c.top = 13; c.bottom = -13; c.near = 1; c.far = 50;
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.02;
  scene.add(sun);
  const fill = new THREE.DirectionalLight(0xdbe7ff, 0.45);
  fill.position.set(-12, 10, -6);
  scene.add(fill);
}
