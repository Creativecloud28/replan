/** The home page model: a whole exam week in 3D. Flood any hall on any day, and its exams float up and
 *  move to the places the solver found for them. Every position is worked out from the clock alone. */
import { calm, h, plural } from "../lib/dom.js";
import { madeRoomFor, ordered } from "../lib/moves.js";

const COL = 1.07, GAP = .46, ROW = 1.36, WALL = .4, FULL = .34; // one slot, the space between days, one hall, a basin's wall and its water
const TALL = .34; // an exam
const TONE = { exam: 0xffffff, ink: 0x10181c, yellow: 0xffb800, green: 0x00784a, board: 0xf3f6f7, wall: 0xffffff, line: "#b9c6cc", soft: "#4b5a62", water: 0x1b9fe0 };
const FULL_DAY = { Mon: "Monday", Tue: "Tuesday", Wed: "Wednesday", Thu: "Thursday", Fri: "Friday", Sat: "Saturday" };
const T = { rise: 1.5, first: 2.1, gap: .95, fly: 1.35, back: .8 }; // seconds

const clamp = (x) => Math.min(1, Math.max(0, x));
const part = (t, from, to) => clamp((t - from) / (to - from));
const ease = (x) => x * x * (3 - 2 * x);
const out = (x) => 1 - (1 - x) ** 3;
const mix = (a, b, x) => a + (b - a) * x;
/** Falls, then settles with two small bounces. */
const bounce = (x) => { const n = 7.5625, d = 2.75; return x < 1 / d ? n * x * x : x < 2 / d ? n * (x -= 1.5 / d) * x + .75 : x < 2.5 / d ? n * (x -= 2.25 / d) * x + .9375 : n * (x -= 2.625 / d) * x + .984375; };
const random = (seed) => { const v = Math.sin(seed * 91.7) * 43758.5; return v - Math.floor(v); };

/** Null where the browser has no WebGL. `onPick(hall, day)` runs when someone clicks a hall on the model. */
export function model({ world, original, onPick, onReady }) {
  if (!document.createElement("canvas").getContext("webgl2")) return null;
  const canvas = h("canvas", { ariaHidden: "true" });
  const hint = h("span", { className: "md-hint", ariaHidden: "true" });
  const names = h("div", { className: "md-names", ariaHidden: "true" }, world.halls.map((x) => h("span", {}, x.name)));
  const root = h("div", { className: "model" }, canvas, names, hint);
  let engine = null, waiting = null;
  // The 3D engine is large, so the words and buttons show first.
  import("../vendor/three.min.js").then(async (THREE) => {
    await document.fonts.load("800 80px Archivo").catch(() => {});
    engine = build(THREE, { world, original, canvas, root, hint, names, onPick });
    if (waiting) engine.flood(waiting);
    root.classList.add("ready");
    onReady?.();
  }).catch((error) => { console.warn("The 3D model could not start", error); root.classList.add("off"); });
  return { view: root, flood: (f) => { if (engine) engine.flood(f); else waiting = f; } };
}

function build(THREE, { world, original, canvas, root, hint, names, onPick }) {
  const still = calm();
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.NeutralToneMapping;
  const view = new THREE.Scene(), camera = new THREE.PerspectiveCamera(22, 1, 1, 200);

  // --- light: one low window for long soft shadows, and a bright room with a yellow floor to reflect ---
  const room = new THREE.Scene();
  room.background = new THREE.Color(0xc9d3d8);
  const panel = (colour, power, x, y, z, w, d) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshBasicMaterial({ color: new THREE.Color(colour).multiplyScalar(power), side: THREE.DoubleSide }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); room.add(m);
  };
  panel(0xffffff, 4.5, -5, 7, -4, 7, 5); panel(0xffffff, 1.6, 6, 6, 3, 5, 5); panel(0xffc20e, 1.1, 0, -6, 0, 14, 14);
  view.environment = new THREE.PMREMGenerator(renderer).fromScene(room, .03).texture;
  view.environmentIntensity = .62;
  const sun = new THREE.DirectionalLight(0xfff6e6, 2.5);
  sun.position.set(-9, 13, 3.5); sun.castShadow = true;
  sun.shadow.mapSize.set(4096, 2048); sun.shadow.radius = 4; sun.shadow.bias = -.0004; sun.shadow.normalBias = .02;
  Object.assign(sun.shadow.camera, { left: -15, right: 15, top: 9, bottom: -9, near: 1, far: 40 });
  view.add(sun);

  // --- where things are ---
  const days = [...new Set(world.slots.map((s) => s.day))];
  const dayOf = new Map(world.slots.map((s) => [s.id, days.indexOf(s.day)]));
  const X = new Map(world.slots.map((s, n) => [s.id, (n - (world.slots.length - 1) / 2) * COL + (dayOf.get(s.id) - (days.length - 1) / 2) * GAP]));
  const Z = new Map(world.halls.map((hall, n) => [hall.id, (n - (world.halls.length - 1) / 2) * ROW]));
  const spot = (at) => new THREE.Vector3(X.get(at.slot), 0, Z.get(at.hall));
  const xs = [...X.values()], half = (COL + GAP) / 2;
  const left = xs[0] - half, right = xs.at(-1) + half, back = -ROW * world.halls.length / 2, front = -back;
  const middle = (day) => { const mine = world.slots.filter((s) => s.day === day).map((s) => X.get(s.id)); return (mine[0] + mine.at(-1)) / 2; };
  const basin = { w: COL * 3 + GAP - .1, d: ROW - .1 };

  const block = (w, d, r, tall, bevel) => {
    const s = new THREE.Shape(), a = w / 2 - bevel, b = d / 2 - bevel;
    s.moveTo(-a + r, -b); s.lineTo(a - r, -b); s.quadraticCurveTo(a, -b, a, -b + r); s.lineTo(a, b - r); s.quadraticCurveTo(a, b, a - r, b);
    s.lineTo(-a + r, b); s.quadraticCurveTo(-a, b, -a, b - r); s.lineTo(-a, -b + r); s.quadraticCurveTo(-a, -b, -a + r, -b);
    return new THREE.ExtrudeGeometry(s, { depth: tall - bevel * 2, bevelEnabled: true, bevelThickness: bevel, bevelSize: bevel, bevelSegments: 3, curveSegments: 5 }).rotateX(-Math.PI / 2).translate(0, bevel, 0);
  };
  /** A picture painted on a flat plane. */
  const painted = (w, d, scale, paint, extra = {}) => {
    const c = document.createElement("canvas");
    c.width = Math.round(w * scale); c.height = Math.round(d * scale);
    const g = c.getContext("2d");
    g.scale(scale, scale); paint(g);
    const map = new THREE.CanvasTexture(c);
    map.anisotropy = renderer.capabilities.getMaxAnisotropy(); map.colorSpace = THREE.SRGBColorSpace;
    return new THREE.MeshBasicMaterial({ map, transparent: true, depthWrite: false, toneMapped: false, ...extra });
  };
  const write = (g, text, x, y, size, { weight = 700, colour = "#10181c", align = "left", fit = Infinity } = {}) => {
    g.font = `${weight} ${size}px Archivo, Arial, sans-serif`; g.fillStyle = colour; g.textAlign = align; g.textBaseline = "middle";
    const wide = g.measureText(text).width;
    g.save(); g.translate(x, y); if (wide > fit) g.scale(fit / wide, 1); g.fillText(text, 0, 0); g.restore();
  };

  // --- the board: a card model with one basin for each hall and day ---
  const APRON = 3.5, SILL = .92, board = new THREE.Group();
  view.add(board);
  const slab = { x0: left - APRON, x1: right + .28, z0: back - .28, z1: front + SILL };
  const matte = (color, more = {}) => new THREE.MeshStandardMaterial({ color, roughness: .82, metalness: 0, ...more });
  const base = new THREE.Mesh(block(slab.x1 - slab.x0, slab.z1 - slab.z0, .16, .5, .04), matte(TONE.board));
  base.position.set((slab.x0 + slab.x1) / 2, -.5, (slab.z0 + slab.z1) / 2); base.castShadow = base.receiveShadow = true;
  board.add(base);
  const wallSkin = matte(TONE.wall);
  const wall = (x, z, w, d) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, WALL, d).translate(0, WALL / 2, 0), wallSkin); m.position.set(x, 0, z); m.castShadow = m.receiveShadow = true; board.add(m); };
  for (let n = 0; n <= world.halls.length; n++) wall((left + right) / 2, back + n * ROW, right - left + .1, .1);
  for (let n = 0; n <= days.length; n++) wall(left + n * (COL * 3 + GAP), 0, .1, front - back + .1);

  const size = { w: slab.x1 - slab.x0, d: slab.z1 - slab.z0 };
  const print = new THREE.Mesh(new THREE.PlaneGeometry(size.w, size.d).rotateX(-Math.PI / 2), painted(size.w, size.d, 150, (g) => {
    g.translate(-slab.x0, -slab.z0);
    for (const hall of world.halls) {
      write(g, hall.name, slab.x0 + .34, Z.get(hall.id) - .16, .4, { weight: 740, fit: APRON - .6 });
      write(g, `${hall.capacity} seats`, slab.x0 + .34, Z.get(hall.id) + .27, .27, { weight: 500, colour: TONE.soft });
    }
    for (const day of days) write(g, FULL_DAY[day] || day, middle(day), front + .5, .44, { weight: 740, align: "center" });
    g.strokeStyle = TONE.line; g.lineWidth = .022;
    for (const s of world.slots) for (const hall of world.halls) {
      const x = X.get(s.id), z = Z.get(hall.id);
      g.beginPath(); g.roundRect(x - .46, z - .52, .92, 1.04, .1); g.stroke();
      write(g, s.start, x, z, .25, { weight: 520, colour: "#8b9aa2", align: "center" });
    }
  }));
  print.position.set((slab.x0 + slab.x1) / 2, .006, (slab.z0 + slab.z1) / 2); print.renderOrder = 1;
  board.add(print);
  const table = new THREE.Mesh(new THREE.PlaneGeometry(80, 50).rotateX(-Math.PI / 2), new THREE.ShadowMaterial({ color: 0x5a3a00, opacity: .3 }));
  table.position.y = -.5; table.receiveShadow = true; view.add(table);

  // --- the exams ---
  const shape = block(.9, 1.02, .09, TALL, .03);
  const tone = Object.fromEntries(["exam", "yellow", "green", "ink"].map((k) => [k, new THREE.Color(TONE[k])]));
  const white = new THREE.Color(0xffffff);
  const exams = new Map(Object.entries(original).map(([exam, place]) => {
    const skin = matte(TONE.exam, { roughness: .5 });
    const body = new THREE.Mesh(shape, skin); body.castShadow = body.receiveShadow = true;
    const [, letters, number] = exam.match(/^(\D+)(\d+)$/) || [, exam, ""];
    const ink = painted(.9, 1.02, 230, (g) => { write(g, letters, .45, .33, .38, { weight: 800, colour: "#fff", align: "center", fit: .78 }); write(g, number, .45, .7, .34, { weight: 560, colour: "#fff", align: "center", fit: .78 }); }, { color: TONE.ink });
    const label = new THREE.Mesh(new THREE.PlaneGeometry(.9, 1.02).rotateX(-Math.PI / 2), ink); label.position.y = TALL + .004; label.renderOrder = 2;
    const card = new THREE.Group(); card.add(body, label); board.add(card);
    const home = spot(place);
    return [exam, { card, skin, ink, home, seed: home.x * 1.7 + home.z * 2.3, late: (home.x - left) * .035 + (home.z - back) * .03, green: 0, yellow: 0 }];
  }));

  // --- water ---
  const makeWater = () => {
    const shape = new THREE.BoxGeometry(basin.w, 1, basin.d, 54, 1, 18).translate(0, .5, 0);
    const mesh = new THREE.Mesh(shape, new THREE.MeshPhysicalMaterial({ color: TONE.water, transparent: true, opacity: .86, roughness: .07, clearcoat: 1, clearcoatRoughness: .04, emissive: 0x04659c, emissiveIntensity: .28, envMapIntensity: 1.5, depthWrite: false }));
    mesh.renderOrder = 3; mesh.visible = false; mesh.receiveShadow = true; board.add(mesh);
    return { mesh, shape, rest: shape.attributes.position.array.slice() };
  };
  const pools = [makeWater(), makeWater()]; // one filling while the last one drains
  function wave({ mesh, shape, rest }, level, clock) {
    mesh.visible = level > .01;
    if (!mesh.visible) return;
    mesh.scale.y = Math.max(.01, level * FULL);
    const p = shape.attributes.position;
    for (let n = 0; n < p.count; n++) if (rest[n * 3 + 1] > .5) {
      const x = rest[n * 3], z = rest[n * 3 + 2];
      p.array[n * 3 + 1] = 1 + Math.sin(x * 2.7 + clock * 2.2) * .075 + Math.sin(z * 5.4 - clock * 1.9 + x) * .06 + Math.sin((x - z) * 6.7 + clock * 3.1) * .03;
    }
    p.needsUpdate = true; shape.computeVertexNormals();
  }

  // --- the wet floor sign ---
  const sign = new THREE.Group();
  {
    const s = new THREE.Shape(); s.moveTo(-.5, 0); s.lineTo(-.3, 1.32); s.quadraticCurveTo(-.28, 1.42, -.18, 1.42); s.lineTo(.18, 1.42); s.quadraticCurveTo(.28, 1.42, .3, 1.32); s.lineTo(.5, 0); s.lineTo(.36, 0); s.lineTo(.32, .16); s.lineTo(-.32, .16); s.lineTo(-.36, 0);
    const leaf = new THREE.ExtrudeGeometry(s, { depth: .05, bevelEnabled: true, bevelThickness: .015, bevelSize: .015, bevelSegments: 2 });
    const face = painted(.8, 1.1, 300, (g) => {
      g.fillStyle = "#10181c"; g.lineJoin = "round"; g.strokeStyle = "#10181c"; g.lineWidth = .07;
      g.beginPath(); g.moveTo(.4, .06); g.lineTo(.64, .5); g.lineTo(.16, .5); g.closePath(); g.stroke();
      g.lineWidth = .05; g.lineCap = "round";
      for (const y of [.33, .43]) { g.beginPath(); for (let x = -.09; x <= .091; x += .01) g.lineTo(.4 + x * (y > .4 ? 1.35 : .8), y + Math.sin(x * 48) * .018); g.stroke(); }
      write(g, "HALL", .4, .68, .2, { weight: 850, align: "center" }); write(g, "CLOSED", .4, .87, .2, { weight: 850, align: "center", fit: .66 });
    });
    for (const side of [1, -1]) {
      const m = new THREE.Mesh(leaf, matte(TONE.yellow, { roughness: .45 })); m.castShadow = true;
      const words = new THREE.Mesh(new THREE.PlaneGeometry(.8, 1.1), face); words.position.set(0, .76, .068); words.renderOrder = 4;
      const g = new THREE.Group(); g.add(m, words); g.position.y = -1.42; // hinged at the top
      const hinge = new THREE.Group(); hinge.add(g); hinge.position.y = 1.42 * Math.cos(.24); hinge.rotation.set(-.24, side > 0 ? 0 : Math.PI, 0, "YXZ"); sign.add(hinge);
    }
    sign.scale.setScalar(.92); sign.visible = false; board.add(sign);
  }

  // --- drips from an exam as it leaves the water ---
  const drops = new THREE.InstancedMesh(new THREE.SphereGeometry(.055, 8, 6), new THREE.MeshPhysicalMaterial({ color: 0x39b2ea, roughness: .1, clearcoat: 1 }), 72);
  drops.frustumCulled = false; board.add(drops);

  // --- the basin under the pointer ---
  const lit = new THREE.Mesh(new THREE.PlaneGeometry(basin.w, basin.d).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: TONE.water, transparent: true, opacity: 0, depthWrite: false, toneMapped: false }));
  lit.position.y = .02; board.add(lit);

  // --- playing a flood ---
  let clock = 0, began = still ? -10 : 0, show = null, before = null, pool = 0;
  const arcSkin = () => new THREE.MeshBasicMaterial({ color: TONE.ink, transparent: true, opacity: 0, depthWrite: false, toneMapped: false });
  function flood(f) {
    if (before) before.arcs.forEach(({ mesh }) => { board.remove(mesh); mesh.geometry.dispose(); });
    before = show && { ...show, left: clock };
    pool = 1 - pool;
    const moves = ordered(f.moves).map((m, n) => ({ ...m, n }));
    for (const e of exams.values()) { e.back = e.card.position.distanceTo(e.home) > .4 ? { from: e.card.position.clone(), at: clock, green: e.green } : null; e.move = null; e.wet = false; }
    const start = still ? clock - 100 : Math.max(clock, began + 1.5) + (before ? T.back : 0);
    const arcs = moves.map((m) => {
      const e = exams.get(m.exam); e.move = m;
      const a = spot(m.from).setY(f.hit.includes(m.exam) ? FULL : 0), b = spot(m.to), high = 1.7 + a.distanceTo(b) * .17;
      m.path = new THREE.CubicBezierCurve3(a, a.clone().lerp(b, .12).setY(high), a.clone().lerp(b, .88).setY(high), b);
      const line = new THREE.CubicBezierCurve3(a.clone().setY(FULL + .05), m.path.v1, m.path.v2, b.clone().setY(TALL + .04));
      const mesh = new THREE.Mesh(new THREE.TubeGeometry(line, 70, .02, 6), arcSkin()); mesh.renderOrder = 5; board.add(mesh);
      return { mesh, m };
    });
    for (const exam of f.hit) exams.get(exam).wet = true;
    const gone = Math.max(0, ...moves.filter((m) => f.hit.includes(m.exam)).map((m) => T.first + m.n * T.gap + T.fly * .6));
    show = { f, start, moves, arcs, pool, sign: gone || T.rise, at: new THREE.Vector3(middle(f.day), 0, Z.get(f.hall)) };
    pools[pool].mesh.position.set(show.at.x, .012, show.at.z);
    if (still) paint();
  }

  const m4 = new THREE.Matrix4(), v3 = new THREE.Vector3(), one = new THREE.Vector3(), turn = new THREE.Quaternion();
  function pose() {
    const t = show ? clock - show.start : -1;
    const level = show ? out(part(t, 0, T.rise)) : 0;
    if (show) wave(pools[show.pool], level, clock);
    if (before) wave(pools[before.pool], still ? 0 : 1 - ease(part(clock, before.left, before.left + .7)), clock);

    for (const e of exams.values()) {
      const { card, skin, ink, home, move } = e;
      const drop = out(part(clock, began + e.late, began + .8 + e.late));
      let tiltX = 0, tiltZ = 0; e.yellow = e.green = 0;
      card.position.copy(home).setY((1 - drop) * 5); card.visible = drop > .001;
      if (e.back) {
        const k = still ? 1 : ease(part(clock, e.back.at, e.back.at + T.back));
        card.position.lerpVectors(e.back.from, home, k); card.position.y += Math.sin(k * Math.PI) * .9; e.green = (1 - k) * e.back.green;
        if (k === 1) e.back = null;
      }
      if (move && t > 0) {
        const go = T.first + move.n * T.gap, fly = part(t, go, go + T.fly), f = ease(fly);
        const afloat = e.wet ? level * (1 - part(t, go, go + .3)) : 0;
        e.yellow = e.wet ? ease(part(t, .2, .9)) : ease(part(t, go - .6, go - .15));
        card.position.y = e.wet ? Math.max(0, level * FULL - .12) + Math.sin(clock * 1.9 + e.seed) * .03 * level : 0;
        tiltX = Math.sin(clock * 1.7 + e.seed) * .09 * afloat; tiltZ = Math.cos(clock * 1.4 + e.seed) * .08 * afloat;
        if (fly > 0) {
          move.path.getPoint(f, card.position);
          if (fly === 1) card.position.y = still ? 0 : Math.sin(part(t, go + T.fly, go + T.fly + .28) * Math.PI) * .09;
          const swing = Math.sin(f * Math.PI); tiltX -= swing * .3; tiltZ -= swing * .22 * Math.sign(move.path.v3.x - move.path.v0.x);
          e.green = ease(part(fly, .6, .74)); e.yellow *= 1 - e.green;
        }
      }
      card.rotation.set(tiltX, 0, tiltZ);
      skin.color.copy(tone.exam).lerp(tone.yellow, e.yellow).lerp(tone.green, e.green);
      ink.color.copy(tone.ink).lerp(white, e.green);
    }

    if (show) for (const { mesh, m } of show.arcs) {
      const go = T.first + m.n * T.gap, f = ease(part(t, go, go + T.fly));
      mesh.geometry.setDrawRange(0, Math.floor(70 * f) * 36); mesh.material.opacity = f > 0 ? mix(.6, .26, part(t, go + T.fly, go + T.fly + .8)) : 0;
    }
    if (before) before.arcs.forEach(({ mesh }) => { mesh.material.opacity = 0; });

    const down = show ? part(t, show.sign, show.sign + .75) : 0;
    sign.visible = down > 0;
    if (down) { sign.position.set(show.at.x, mix(4.5, .02, still ? 1 : bounce(down)), show.at.z + .05); sign.rotation.y = -.12 + (1 - down) * .5; }

    let n = 0;
    if (show && !still) for (const m of show.moves) {
      if (!show.f.hit.includes(m.exam)) continue;
      const go = T.first + m.n * T.gap;
      for (let k = 0; k < 14 && n < drops.count; k++, n++) {
        const age = t - go - .12 - k * .045, from = ease(part(.12 + k * .045, 0, T.fly));
        m.path.getPoint(from, v3);
        const y = v3.y - 4.6 * age * age, on = age > 0 && y > .05;
        drops.setMatrixAt(n, m4.compose(v3.set(v3.x + (random(k + 3) - .5) * .7, y, v3.z + (random(k + 9) - .5) * .7), turn, one.setScalar(on ? .5 + random(k) * .8 : 0)));
      }
    }
    for (; n < drops.count; n++) drops.setMatrixAt(n, m4.makeScale(0, 0, 0));
    drops.instanceMatrix.needsUpdate = true;
  }

  // --- camera: the whole week on a wide screen. A narrow one shows a day and follows the exams. ---
  const lean = { x: 0, y: 0, tx: 0, ty: 0 }, aim = { x: 0, far: 40, shift: 0, narrow: false, high: 1.0 };
  const place = (x, far, dx = 0, dy = 0) => {
    const yaw = (aim.narrow ? -.05 : -.055) + dx, pitch = aim.high + dy;
    camera.position.set(x + Math.sin(yaw) * Math.cos(pitch) * far, Math.sin(pitch) * far, Math.cos(yaw) * Math.cos(pitch) * far);
    camera.lookAt(x, 0, 0); camera.updateMatrixWorld();
  };
  const wanted = () => {
    if (!aim.narrow) return (slab.x0 + slab.x1) / 2;
    if (!show) return middle(days[2]);
    const t = clock - show.start, now = show.moves.findLast((m) => t >= T.first + m.n * T.gap - .1);
    const x = still || !now ? show.at.x : exams.get(now.exam).card.position.x;
    return Math.min(slab.x1 - aim.half, Math.max(left + aim.half - .3, x));
  };
  function fit() {
    const w = canvas.clientWidth, tall = canvas.clientHeight;
    if (!w || !tall) return;
    renderer.setPixelRatio(light ? 1 : Math.min(devicePixelRatio, 2)); renderer.setSize(w, tall, false);
    camera.aspect = w / tall; camera.clearViewOffset(); camera.updateProjectionMatrix();
    aim.narrow = w < 700; aim.high = aim.narrow ? .98 : .92; aim.half = 2.45;
    const [x0, x1] = aim.narrow ? [-aim.half, aim.half] : [slab.x0 - .1, slab.x1 + .1], mid = (x0 + x1) / 2;
    const corners = [x0, x1].flatMap((x) => [slab.z0, slab.z1].flatMap((z) => [-.5, .5].map((y) => [x, y, z])));
    const span = (far) => { place(mid, far); const p = corners.map((c) => v3.set(...c).project(camera).clone()); return { x: Math.max(...p.map((q) => Math.abs(q.x))), top: Math.max(...p.map((q) => q.y)), bottom: Math.min(...p.map((q) => q.y)) }; };
    let near = 8, far = 150;
    for (let n = 0; n < 24; n++) { const at = (near + far) / 2, s = span(at); if (s.x < 1 && (s.top - s.bottom) / 2 < .97) far = at; else near = at; }
    aim.far = far;
    const s = span(far);
    camera.setViewOffset(w, tall, 0, -(s.top + s.bottom) / 4 * tall, w, tall);
    names.hidden = !aim.narrow;
    if (aim.narrow) [...names.children].forEach((el, n) => { el.style.top = `${(1 - v3.set(mid, WALL, back + (n + .02) * ROW).project(camera).y) / 2 * tall}px`; });
    aim.x = wanted();
    if (!running) paint();
  }

  let last = 0, running = false, seen = false, frame = 0, slow = 0, light = false;
  function paint() {
    pose();
    lean.x += (lean.tx - lean.x) * .06; lean.y += (lean.ty - lean.y) * .06;
    aim.x = still ? wanted() : mix(aim.x, wanted(), .07);
    place(aim.x, aim.far, lean.x * .05, lean.y * -.03);
    renderer.render(view, camera);
  }
  const tick = (now) => {
    if (!root.isConnected) return end();
    const wait = Math.max(0, now - last);
    clock += Math.min(.1, wait / 1000); last = now;
    // A slow graphics card gets fewer pixels. Longer waits are only a tab in the background.
    if (!light && wait < 200 && (slow = Math.max(0, slow + (wait > 28 ? 1 : -1))) > 40) { light = true; fit(); }
    paint();
    frame = requestAnimationFrame(tick);
  };
  /** Runs only while someone can see it. */
  function run() {
    const should = !still && seen && !document.hidden;
    if (should === running) return;
    running = should;
    if (running) { last = performance.now(); frame = requestAnimationFrame(tick); } else cancelAnimationFrame(frame);
  }

  // --- pointing at a hall ---
  const ray = new THREE.Raycaster(), pointer = new THREE.Vector2(), ground = new THREE.Mesh(new THREE.PlaneGeometry(right - left, front - back).rotateX(-Math.PI / 2));
  ground.updateMatrixWorld();
  function under(e) {
    const b = canvas.getBoundingClientRect();
    pointer.set((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2);
    ray.setFromCamera(pointer, camera);
    const [hit] = ray.intersectObject(ground);
    if (!hit) return null;
    const row = Math.floor((hit.point.z - back) / ROW), day = Math.floor((hit.point.x - left) / (COL * 3 + GAP));
    return world.halls[row] && days[day] ? { hall: world.halls[row], day: days[day] } : null;
  }
  function hover(e) {
    const b = canvas.getBoundingClientRect();
    lean.tx = (e.clientX - b.left) / b.width * 2 - 1; lean.ty = (e.clientY - b.top) / b.height * 2 - 1;
    const on = e.pointerType === "mouse" ? under(e) : null;
    canvas.style.cursor = on ? "pointer" : "";
    lit.material.opacity = on ? .3 : 0; hint.classList.toggle("on", Boolean(on));
    if (on) {
      lit.position.x = middle(on.day); lit.position.z = Z.get(on.hall.id);
      hint.textContent = `Flood the ${on.hall.name} on ${FULL_DAY[on.day] || on.day}`;
      hint.style.translate = `${Math.min(e.clientX - b.left + 16, b.width - 300)}px ${e.clientY - b.top - 48}px`;
    }
    if (still) paint();
  }
  const leave = () => { lit.material.opacity = 0; hint.classList.remove("on"); lean.tx = lean.ty = 0; };
  canvas.addEventListener("pointermove", hover, { passive: true });
  canvas.addEventListener("pointerleave", leave);
  canvas.addEventListener("click", (e) => { const on = under(e); if (on) onPick(on.hall.id, on.day); });

  const watch = new IntersectionObserver(([e]) => { if (!root.isConnected) return end(); seen = e.isIntersecting; run(); });
  const resize = new ResizeObserver(fit);
  function end() {
    cancelAnimationFrame(frame); watch.disconnect(); resize.disconnect(); document.removeEventListener("visibilitychange", run);
    renderer.dispose(); renderer.forceContextLoss();
  }
  document.addEventListener("visibilitychange", run);
  fit(); paint(); resize.observe(canvas); watch.observe(root);
  return { flood };
}

/** What a flood did, in words: a title, and one line for each exam that moves. */
export function outcome(world, f) {
  const hall = (id) => world.halls.find((x) => x.id === id).name, slot = (id) => world.slots.find((x) => x.id === id), when = (id) => `${slot(id).day} ${slot(id).start}`;
  return {
    title: f.moves.length ? `${plural(f.moves.length, "exam")} ${f.moves.length === 1 ? "moves" : "move"}. No clashes.` : "Nothing was booked there. No exam has to move.",
    lines: ordered(f.moves).map((m) => ({
      exam: m.exam, title: world.exams[m.exam].title, students: world.exams[m.exam].students, room: madeRoomFor(f.moves, m)?.exam,
      from: m.from.slot === m.to.slot ? hall(m.from.hall) : when(m.from.slot),
      to: m.from.slot === m.to.slot ? `${hall(m.to.hall)}, same time` : `${when(m.to.slot)}${m.from.hall === m.to.hall ? ", same hall" : `, ${hall(m.to.hall)}`}`,
    })),
  };
}
