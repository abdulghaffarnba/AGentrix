// Office floor plan: where rooms, desks and walking routes are (metres, y up, +z toward the viewer)

export const FLOOR = { w: 28, d: 19 };

export const MANAGER = {
  seat: { x: -9, z: -7.7, face: 0 },
  desk: { x: -9, z: -6.5 },
  visitors: [
    { x: -9, z: -4.5 },
    { x: -10.5, z: -4.6 },
    { x: -7.5, z: -4.6 },
    { x: -10.5, z: -3.6 },
    { x: -7.5, z: -3.6 },
  ],
};

export const WHITEBOARD = { x: -1.5, z: -8.9, spots: [{ x: -2.3, z: -7.5 }, { x: -0.4, z: -7.5 }] };

export const MEETING = {
  table: { x: 9, z: -5.6 },
  spots: [
    { x: 7.6, z: -4.2 },
    { x: 10.4, z: -4.2 },
    { x: 9, z: -4.0 },
    { x: 7.6, z: -7.0 },
    { x: 10.4, z: -7.0 },
    { x: 9, z: -7.2 },
  ],
};

// Desks face the back wall; the person sits on the +z side
const DESK_X = [-3.5, -0.5, 2.5, 5.5];
export const DESKS = [
  ...DESK_X.map((x) => ({ x, z: 1.6, seat: { x, z: 2.4 } })),
  ...DESK_X.map((x) => ({ x, z: 4.6, seat: { x, z: 5.4 } })),
];

export const QUALITY_WALL = { x: 13.85, z: 3, spot: { x: 11.4, z: 3 } };

// Lounge: sofa seats first (sit), then standing spots around the coffee table
export const LOUNGE = {
  table: { x: -9.6, z: 6.4 },
  spots: [
    { x: -10.1, z: 8.1, face: Math.PI, sit: 0.46 },
    { x: -9.1, z: 8.1, face: Math.PI, sit: 0.46 },
    { x: -11.9, z: 6.1, face: Math.PI / 2, sit: 0.46 },
    { x: -11.9, z: 7.1, face: Math.PI / 2, sit: 0.46 },
    { x: -9.6, z: 4.8 },
    { x: -7.9, z: 5.4 },
    { x: -12.2, z: 3.6, face: Math.PI },
    { x: -10.4, z: 3.4 },
    { x: -8.6, z: 3.5 },
    { x: -6.7, z: 4.5 },
    { x: -6.8, z: 6.6 },
    { x: -7.6, z: 7.6 },
  ],
};

export const ENTRANCE = { x: 0, z: 9.2 };

// Walking graph: corridor, lanes between desks, aisles, and room doors
const N = {
  c1: [-11, -1], c2: [-7, -1], c3: [-4, -1], c4: [-1.5, -1], c5: [1, -1], c6: [4, -1], c7: [7.5, -1], c8: [11.4, -1],
  md_out: [-4, -3.3], md_in: [-6, -3.3], m_side: [-7, -7.7],
  wb: [-1.5, -6.6],
  mt_out: [4, -3.1], mt_in: [6.2, -3.1], mt_back: [6.2, -8.1], mt_backr: [11.8, -8.1],
  l1: [-5.2, 3.3], l2: [-2, 3.3], l3: [1, 3.3], l4: [4, 3.3], l5: [7.2, 3.3],
  a2_1: [-5.2, 6.6], a2_2: [-2, 6.6], a2_3: [1, 6.6], a2_4: [4, 6.6], a2_5: [7.2, 6.6],
  lounge: [-8, 3.6], lw: [-10.9, 4.3], lw2: [-11.0, 6.6], le: [-7.4, 6.6], lf: [-9.6, 7.35],
  entrance: [0, 8.6], qw: [11.4, 3],
};
const E = [
  ["c1", "c2"], ["c2", "c3"], ["c3", "c4"], ["c4", "c5"], ["c5", "c6"], ["c6", "c7"], ["c7", "c8"],
  ["c3", "md_out"], ["md_out", "md_in"], ["md_in", "m_side"],
  ["c4", "wb"], ["c5", "wb"],
  ["c6", "mt_out"], ["mt_out", "mt_in"], ["mt_in", "mt_back"], ["mt_back", "mt_backr"],
  ["c3", "l1"], ["c4", "l2"], ["c5", "l3"], ["c6", "l4"], ["c7", "l5"],
  ["l1", "l2"], ["l2", "l3"], ["l3", "l4"], ["l4", "l5"],
  ["l1", "a2_1"], ["l2", "a2_2"], ["l3", "a2_3"], ["l4", "a2_4"], ["l5", "a2_5"],
  ["a2_1", "a2_2"], ["a2_2", "a2_3"], ["a2_3", "a2_4"], ["a2_4", "a2_5"],
  ["c2", "lounge"], ["l1", "lounge"], ["a2_1", "le"],
  ["lounge", "lw"], ["lounge", "le"], ["le", "lf"], ["lw", "lw2"],
  ["a2_2", "entrance"], ["a2_3", "entrance"], ["c8", "qw"], ["l5", "qw"],
];

export const NODES = Object.fromEntries(Object.entries(N).map(([k, [x, z]]) => [k, { x, z }]));
export const EDGES = E;

// Spots are reached from one node (the last step is a straight walk)
export function nodeFor(spot) {
  const pick = (names) => {
    let best = names[0];
    let bestD = Infinity;
    for (const n of names) {
      const d = Math.hypot(NODES[n].x - spot.x, NODES[n].z - spot.z);
      if (d < bestD) { bestD = d; best = n; }
    }
    return best;
  };
  if (spot.x < -5 && spot.z < -2) return spot.z < -6.5 ? "m_side" : "md_in";
  if (spot.x > 5 && spot.z < -2) return spot.z < -5.6 ? (spot.x > 9 ? "mt_backr" : "mt_back") : "mt_in";
  if (spot.z < -2) return "wb";
  if (spot.x < -6 && spot.z > 2.5) {
    if (spot.sit && spot.z > 7.8) return "lf";
    if (spot.sit) return "lw2";
    return pick(["lounge", "lw", "le"]);
  }
  if (spot.z > 2 && spot.z < 3) return pick(["l1", "l2", "l3", "l4", "l5"]);
  if (spot.z > 5 && spot.z < 6) return pick(["a2_1", "a2_2", "a2_3", "a2_4", "a2_5"]);
  return pick(Object.keys(NODES));
}

// Dijkstra over the small graph
export function route(fromSpot, toSpot) {
  const start = nodeFor(fromSpot);
  const goal = nodeFor(toSpot);
  const adj = {};
  for (const [a, b] of EDGES) {
    const d = Math.hypot(NODES[a].x - NODES[b].x, NODES[a].z - NODES[b].z);
    (adj[a] ||= []).push([b, d]);
    (adj[b] ||= []).push([a, d]);
  }
  const dist = { [start]: 0 };
  const prev = {};
  const open = new Set([start]);
  while (open.size) {
    let cur = null;
    for (const n of open) if (cur === null || dist[n] < dist[cur]) cur = n;
    open.delete(cur);
    if (cur === goal) break;
    for (const [nb, d] of adj[cur] || []) {
      const nd = dist[cur] + d;
      if (nd < (dist[nb] ?? Infinity)) { dist[nb] = nd; prev[nb] = cur; open.add(nb); }
    }
  }
  const path = [];
  for (let n = goal; n; n = prev[n]) { path.unshift(NODES[n]); if (n === start) break; }
  return [...path, toSpot];
}
