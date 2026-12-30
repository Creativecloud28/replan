/** The landing page scene: the recorded repair in 3D. The Great Hall floods, and its exams lift out and land in their new places. */
import { h, plural } from "../lib/dom.js";
import { ordered } from "./replay.js";

const DAYS = ["Wed", "Thu", "Fri"]; // the days the recorded repair touches
const COLOUR = { card: 0xf3f5fb, ink: 0x1a2233, orange: 0xf5761a, blue: 0x2f6bff, pad: 0x1c2546, water: 0x19c3e6 };
// Seconds into the loop. Every position is worked out from the clock alone, so pausing and looping are exact.
const AT = { flood: 2.4, lift: 3.1, first: 5.1, gap: 1.25, fly: 1.7, drain: 8.8, sweep: 10.0, swept: 11.7, reset: 16, end: 17.8 };

const clamp = (x) => Math.min(1, Math.max(0, x));
const part = (t, from, to) => clamp((t - from) / (to - from));
const ease = (x) => x * x * (3 - 2 * x);
const out = (x) => 1 - (1 - x) ** 3;
const mix = (a, b, x) => a + (b - a) * x;

/** The scene, or null where the browser has no WebGL. */
export function scene({ world, hero }) {
  const probe = document.createElement("canvas");
  if (!probe.getContext("webgl2")) return null;

  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const canvas = h("canvas", { ariaHidden: "true" });
  const steps = [
    [0, "", "Exam week, as planned"],
    [AT.flood, "bad", "The Great Hall floods"],
    [AT.first, "bad", "Finding every exam a safe place"],
    [AT.sweep, "good", "Checking every rule again"],
    [AT.swept, "good", `${plural(hero.moves.length, "exam")} moved. No clashes.`],
    [AT.reset, "", "Exam week, as planned"],
  ];
  const caption = h("p", { className: "sc-caption" }, h("i"), h("span", {}, steps[0][2]));
  const pause = h("button", { type: "button", className: "sc-pause", hidden: still }, "Pause");
  const root = h("div", { className: "scene" }, canvas, caption, pause);
  root.setAttribute("role", "group"); // not an image: the pause button must stay reachable
  root.setAttribute("aria-label", `A 3D exam timetable. The Great Hall floods, and ${plural(hero.moves.length, "exam")} move to new places with no clashes.`);
  let said = "";
  const say = (t) => {
    const [, tone, text] = steps.findLast(([from]) => t >= from);
    if (text === said) return;
    said = text; caption.className = `sc-caption ${tone}`; caption.lastChild.textContent = text;
  };
  // The 3D engine is large, so the words and buttons show first.
  import("../vendor/three.min.js").then(async (THREE) => { await document.fonts.load("700 70px Inter").catch(() => {}); build(THREE, { world, hero, still, canvas, root, pause, say }); })
    .catch((error) => { console.warn("The 3D scene could not start", error); root.classList.add("off"); });
  return root;
}

function build(THREE, { world, hero, still, canvas, root, pause, say }) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1.05;
  const view = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1, .1, 100);

  // --- light: a soft studio to reflect, a key light with shadows, and two coloured rims ---
  const studio = new THREE.Scene();
  const panel = (colour, power, x, y, z, w, d) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshBasicMaterial({ color: new THREE.Color(colour).multiplyScalar(power), side: THREE.DoubleSide }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); studio.add(m);
  };
  studio.background = new THREE.Color(0x0c1230);
  panel(0xffffff, 5, 0, 8, 2, 8, 5); panel(0x8b8cff, 4, -8, 3, -3, 5, 6); panel(0xffb27a, 2.5, 8, 2, 4, 4, 4);
  const pmrem = new THREE.PMREMGenerator(renderer);
  view.environment = pmrem.fromScene(studio, .04).texture;
  view.environmentIntensity = .55;
  const key = new THREE.DirectionalLight(0xffffff, 2.3);
  key.position.set(-4, 11, 5); key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024); key.shadow.radius = 5; key.shadow.bias = -.0006;
  Object.assign(key.shadow.camera, { left: -8, right: 8, top: 7, bottom: -7, near: 1, far: 24 });
  const rim = new THREE.PointLight(0x7c83ff, 26, 24); rim.position.set(-6, 3.5, -5);
  const warm = new THREE.PointLight(COLOUR.orange, 0, 12); // brightens with the flood
  view.add(key, rim, warm);

  // --- the board ---
  const board = new THREE.Group();
  view.add(board);
  const slots = world.slots.filter((s) => DAYS.includes(s.day));
  const X = new Map(slots.map((s, n) => [s.id, (n - (slots.length - 1) / 2) * 1.12 + (DAYS.indexOf(s.day) - 1) * .34]));
  const Z = new Map(world.halls.map((hall, n) => [hall.id, (n - (world.halls.length - 1) / 2) * 1.22]));
  const spot = (at) => new THREE.Vector3(X.get(at.slot), 0, Z.get(at.hall));

  const block = (w, d, r, tall, bevel) => {
    const s = new THREE.Shape(), a = w / 2 - bevel, b = d / 2 - bevel;
    s.moveTo(-a + r, -b); s.lineTo(a - r, -b); s.quadraticCurveTo(a, -b, a, -b + r); s.lineTo(a, b - r); s.quadraticCurveTo(a, b, a - r, b);
    s.lineTo(-a + r, b); s.quadraticCurveTo(-a, b, -a, b - r); s.lineTo(-a, -b + r); s.quadraticCurveTo(-a, -b, -a + r, -b);
    const g = new THREE.ExtrudeGeometry(s, { depth: tall - bevel * 2, bevelEnabled: true, bevelThickness: bevel, bevelSize: bevel, bevelSegments: 3, curveSegments: 6 });
    return g.rotateX(-Math.PI / 2).translate(0, bevel, 0);
  };
  const base = new THREE.Mesh(block(11.9, 7.7, .5, .34, .07), new THREE.MeshPhysicalMaterial({ color: 0x10173a, roughness: .38, metalness: .25, clearcoat: .7, clearcoatRoughness: .3 }));
  base.position.set(0, -.46, -.12); base.receiveShadow = true;
  board.add(base);

  /** Words painted on a flat plane. White, so the material can tint them. */
  const words = (lines, w, d, { size = 88, weight = 700, align = "center", colour = 0xffffff, opacity = 1 } = {}) => {
    const c = document.createElement("canvas"), k = 210;
    c.width = Math.round(w * k); c.height = Math.round(d * k);
    const g = c.getContext("2d");
    g.fillStyle = "#fff"; g.textAlign = align; g.textBaseline = "middle"; g.font = `${weight} ${size}px Inter, "Segoe UI", sans-serif`;
    lines.forEach((line, n) => g.fillText(line, align === "center" ? c.width / 2 : c.width - 6, c.height / 2 + (n - (lines.length - 1) / 2) * size * 1.02));
    const map = new THREE.CanvasTexture(c);
    map.anisotropy = 8; map.colorSpace = THREE.SRGBColorSpace;
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map, color: colour, transparent: true, opacity, depthWrite: false, toneMapped: false }));
    m.renderOrder = 2;
    return m;
  };
  for (const day of DAYS) {
    const xs = slots.filter((s) => s.day === day).map((s) => X.get(s.id));
    const m = words([{ Wed: "Wednesday", Thu: "Thursday", Fri: "Friday" }[day]], 3, .5, { size: 74, weight: 650, colour: 0xb9c4ea });
    m.position.set((xs[0] + xs.at(-1)) / 2, -.1, 3.24); board.add(m);
  }

  const hallName = words([world.halls.find((x) => x.id === hero.closed[0][0]).name], 3, .5, { size: 74, weight: 650, colour: 0xb9c4ea });
  hallName.position.set((X.get(hero.closed[0][1]) + X.get(hero.closed.at(-1)[1])) / 2, -.1, Z.get(hero.closed[0][0]) - .87); board.add(hallName);

  const closed = new Set(hero.closed.map(([hall, slot]) => `${hall}|${slot}`));
  const padShape = block(1, 1.08, .16, .08, .02);
  const pads = [], shutPads = [];
  for (const hall of world.halls) for (const s of slots) {
    const shut = closed.has(`${hall.id}|${s.id}`);
    const pad = new THREE.Mesh(padShape, new THREE.MeshStandardMaterial({ color: COLOUR.pad, roughness: .6, metalness: .1, emissive: shut ? COLOUR.orange : COLOUR.blue, emissiveIntensity: 0 }));
    pad.position.copy(spot({ hall: hall.id, slot: s.id })).setY(-.13); pad.receiveShadow = true;
    board.add(pad); pads.push(pad); if (shut) shutPads.push(pad);
  }

  // --- the exams, where they were before the flood ---
  const at = new Map(Object.entries(world.timetable));
  for (const m of hero.moves) at.set(m.exam, m.from);
  const busy = new Set(hero.moves.flatMap((m) => [m.from, m.to]).map((p) => `${p.hall}|${p.slot}`));
  const moving = new Map(ordered(hero.moves).map((m, n) => [m.exam, { ...m, n }]));
  const cardShape = block(.94, 1.02, .14, .2, .035);
  const tone = Object.fromEntries(Object.entries(COLOUR).map(([k, v]) => [k, new THREE.Color(v)]));
  const cards = [];
  for (const [exam, place] of at) {
    const move = moving.get(exam);
    if (!X.has(place.slot) || (!move && busy.has(`${place.hall}|${place.slot}`))) continue;
    const skin = new THREE.MeshPhysicalMaterial({ color: COLOUR.card, roughness: .32, clearcoat: .6, clearcoatRoughness: .25, emissive: 0x000000 });
    const body = new THREE.Mesh(cardShape, skin); body.castShadow = body.receiveShadow = true;
    const [, letters, number] = exam.match(/^(\D+)(\d+)$/) || [, exam, ""];
    const label = words([letters, number], .9, .98, { size: 70, weight: 750, colour: COLOUR.ink }); label.position.y = .206;
    const card = new THREE.Group(); card.add(body, label); board.add(card);
    const from = spot(place);
    cards.push({ card, skin, ink: label.material, from, to: move && spot(move.to), move, hit: closed.has(`${place.hall}|${place.slot}`), seed: from.x * 1.7 + from.z * 2.3, late: (from.x + 6) * .07 + (from.z + 3) * .05 });
  }

  // --- the flood: a body of water with a moving surface, and spray ---
  const wet = [...closed].map((k) => { const [hall, slot] = k.split("|"); return spot({ hall, slot }); });
  const span = { x: (wet[0].x + wet.at(-1).x) / 2, w: wet.at(-1).x - wet[0].x + 1.2, z: wet[0].z, d: 1.24 };
  const sea = new THREE.BoxGeometry(span.w, 1, span.d, 42, 1, 16).translate(0, .5, 0);
  const rest = sea.attributes.position.array.slice();
  const water = new THREE.Mesh(sea, new THREE.MeshPhysicalMaterial({ color: COLOUR.water, transparent: true, opacity: .5, emissive: 0x0a6f9a, emissiveIntensity: .55, roughness: .08, metalness: 0, clearcoat: 1, clearcoatRoughness: .05, side: THREE.DoubleSide, depthWrite: false }));
  water.position.set(span.x, -.1, span.z); water.renderOrder = 3; board.add(water);
  warm.position.set(span.x, 2.2, span.z + .4);
  const drops = new THREE.InstancedMesh(new THREE.SphereGeometry(.05, 8, 6), new THREE.MeshStandardMaterial({ color: 0xd6f4ff, roughness: .1, transparent: true, opacity: .85 }), 46);
  drops.frustumCulled = false; board.add(drops);
  const spray = Array.from({ length: drops.count }, (_, n) => { const r = (k) => { const v = Math.sin(n * 91.7 + k * 47.3) * 43758.5; return v - Math.floor(v); }; return { x: r(1) - .5, z: r(2) - .5, up: 1.1 + r(3) * 1.5, off: r(4), s: .5 + r(5), dx: r(6) - .5, dz: r(7) - .3 }; });

  // --- a glowing path and a landing ring for each move, and the checker's sweep ---
  const glow = (colour, opacity) => new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false, side: THREE.DoubleSide });
  for (const c of cards.filter((x) => x.move)) {
    const a = c.from.clone().setY(c.hit ? .95 : .1), b = c.to.clone().setY(.1), high = 1.9 + a.distanceTo(b) * .2;
    c.path = new THREE.CubicBezierCurve3(a, a.clone().lerp(b, .15).setY(high + .5), a.clone().lerp(b, .85).setY(high + .5), b);
    c.trail = new THREE.Mesh(new THREE.TubeGeometry(c.path, 60, .022, 6), glow(0x6f9bff, 0));
    c.ring = new THREE.Mesh(new THREE.RingGeometry(.62, .7, 48).rotateX(-Math.PI / 2), glow(0x6f9bff, 0));
    c.ring.position.copy(c.to).setY(.02); board.add(c.trail, c.ring);
  }
  const sweep = new THREE.Mesh(new THREE.PlaneGeometry(.1, 6.4).rotateX(-Math.PI / 2), glow(0x9dbbff, 0));
  sweep.position.y = .3; board.add(sweep);

  // --- dust, for depth ---
  const specks = new Float32Array(150 * 3);
  for (let n = 0; n < 150; n++) { const r = (k) => { const v = Math.sin(n * 12.98 + k * 78.2) * 43758.5; return v - Math.floor(v); }; specks.set([(r(1) - .5) * 17, r(2) * 7 - 2, (r(3) - .5) * 12], n * 3); }
  const dust = new THREE.Points(new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(specks, 3)), new THREE.PointsMaterial({ color: 0xaab6ff, size: .035, transparent: true, opacity: .5, depthWrite: false }));
  view.add(dust);

  // --- one frame ---
  const m4 = new THREE.Matrix4(), v3 = new THREE.Vector3(), one = new THREE.Vector3(), turn = new THREE.Quaternion(), tint = new THREE.Color();
  let first = true; // the exams drop in once, not on every loop
  function pose(t, clock) {
    const back = ease(part(t, AT.reset, AT.end - .3));
    const level = out(part(t, AT.flood, AT.flood + 1.6)) * (1 - ease(part(t, AT.drain, AT.drain + 1.3)));
    const alarm = ease(part(t, AT.flood, AT.flood + .8)) * (1 - back);

    for (const c of cards) {
      const { card, skin, ink } = c;
      const drop = first ? out(part(t, .1 + c.late, 1.2 + c.late)) : 1;
      let bob = Math.sin(clock * 1.3 + c.seed) * .022 + .03, tiltX = 0, tiltZ = 0;
      card.position.copy(c.from).setY(bob + (1 - drop) * 4.5);
      card.scale.setScalar(Math.max(.001, .4 + .6 * drop));
      let hurt = 0, good = 0;
      if (c.move) {
        const go = AT.first + c.move.n * AT.gap, fly = part(t, go, go + AT.fly), f = ease(fly);
        if (c.hit) {
          const lift = ease(part(t, AT.lift - .5, AT.lift + 1)) * (1 - back);
          hurt = alarm; card.position.y += lift * .82 * (1 - f);
          tiltX = Math.sin(clock * 1.9 + c.seed) * .13 * lift * (1 - f); tiltZ = Math.cos(clock * 1.6 + c.seed) * .11 * lift * (1 - f);
        }
        if (fly > 0) {
          c.path.getPoint(f, card.position); card.position.y += bob;
          tiltX += Math.sin(f * Math.PI) * -.35; tiltZ += f * Math.PI * 2 * (c.to.x >= c.from.x ? -1 : 1);
          hurt *= 1 - ease(part(fly, 0, .4)); good = ease(part(fly, .4, .8)); // through white, not through a muddy mix
        }
        if (back > 0) {
          card.position.lerpVectors(c.to, c.from, back); card.position.y = bob + Math.sin(back * Math.PI) * 1.1;
          tiltX = tiltZ = 0; good = 1 - back; hurt = 0;
        }
        c.trail.geometry.setDrawRange(0, Math.floor(60 * f) * 36);
        c.trail.material.opacity = (fly > 0 ? .75 : 0) * (1 - part(t, go + AT.fly, go + AT.fly + 1.6));
        const land = part(t, go + AT.fly * .93, go + AT.fly + .9);
        c.ring.scale.setScalar(1 + land * 1.1); c.ring.material.opacity = land > 0 ? (1 - land) * .9 : 0;
      }
      card.rotation.set(tiltX, 0, tiltZ);
      skin.color.copy(tone.card).lerp(tone.orange, hurt).lerp(tone.blue, good);
      ink.color.copy(tone.ink).lerp(tint.set(0xffffff), good);
      const scan = clamp(1 - Math.abs(card.position.x - sweep.position.x) / .8) * (sweep.material.opacity > 0 ? 1 : 0);
      skin.emissive.copy(tone.blue).multiplyScalar(good * .32 + scan * .35).add(tint.copy(tone.orange).multiplyScalar(hurt * (1 - good) * (.16 + .1 * Math.sin(clock * 4))));
    }

    shutPads.forEach((p) => { p.material.color.copy(tone.pad).lerp(tone.orange, alarm * .7); p.material.emissiveIntensity = alarm * (.3 + .08 * Math.sin(clock * 3)); });
    hallName.material.color.setHex(0xb9c4ea).lerp(tint.set(0xffa35c), alarm);
    warm.intensity = alarm * 3.5;
    water.visible = level > .01;
    if (water.visible) {
      water.scale.y = Math.max(.01, level * .95);
      const p = sea.attributes.position;
      for (let n = 0; n < p.count; n++) if (rest[n * 3 + 1] > .5) {
        const x = rest[n * 3], z = rest[n * 3 + 2];
        p.array[n * 3 + 1] = 1 + Math.sin(x * 3.1 + clock * 2.6) * .055 + Math.sin(z * 5.2 - clock * 2.1 + x) * .05 + Math.sin((x + z) * 6.3 + clock * 3.4) * .02;
      }
      p.needsUpdate = true; sea.computeVertexNormals();
    }
    const burst = part(t, AT.flood, AT.flood + .5) * (1 - part(t, AT.flood + 2, AT.flood + 3.4));
    spray.forEach((d, n) => {
      const life = (clock * .75 + d.off) % 1, y = .4 + level * .7 + d.up * 4 * life * (1 - life);
      drops.setMatrixAt(n, m4.compose(v3.set(span.x + (d.x + d.dx * life * .5) * span.w, y, span.z + (d.z + d.dz * life) * span.d), turn, one.setScalar(burst * d.s * (1 - life * .5))));
    });
    drops.instanceMatrix.needsUpdate = true; drops.visible = burst > .01;

    const over = part(t, AT.sweep, AT.swept);
    sweep.position.x = mix(-5.8, 5.8, ease(over)); sweep.material.opacity = over > 0 && over < 1 ? Math.sin(over * Math.PI) * .95 : 0;
    dust.rotation.y = clock * .02;
    say(t);
  }

  // --- camera: fits any shape of box, drifts slowly, and leans towards the pointer ---
  const lean = { x: 0, y: 0, tx: 0, ty: 0 };
  function aim(clock, intro) {
    lean.x += (lean.tx - lean.x) * .06; lean.y += (lean.ty - lean.y) * .06;
    const far = 21.4 * Math.max(1, 1.16 / camera.aspect) * (1 + (1 - intro) * .35);
    const yaw = -.3 + Math.sin(clock * .22) * .09 + lean.x * .16 - (1 - intro) * .5, pitch = .78 + lean.y * .08 + Math.sin(clock * .17) * .02;
    camera.position.set(Math.sin(yaw) * Math.cos(pitch) * far, Math.sin(pitch) * far, Math.cos(yaw) * Math.cos(pitch) * far);
    camera.lookAt(.25, .25, -.1);
  }
  const fit = () => {
    const { clientWidth: w, clientHeight: hgt } = canvas;
    if (!w || !hgt) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setSize(w, hgt, false);
    camera.aspect = w / hgt; camera.updateProjectionMatrix();
    if (!running) paint();
  };

  let t = still ? 13.5 : 0, clock = 0, last = 0, running = false, wanted = !still, seen = false, frame = 0;
  if (still) first = false;
  const paint = () => { pose(t, clock); aim(clock, still ? 1 : first ? out(part(t, 0, 2.2)) : 1); renderer.render(view, camera); };
  const tick = (now) => {
    if (!root.isConnected) return end();
    const dt = Math.min(.05, Math.max(0, now - last) / 1000); last = now;
    t += dt; clock += dt;
    if (t >= AT.end) { t = .6; first = false; }
    paint();
    frame = requestAnimationFrame(tick);
  };
  /** Runs only while someone can see it. */
  function run() {
    const should = wanted && seen && !document.hidden;
    if (should === running) return;
    running = should;
    if (running) { last = performance.now(); frame = requestAnimationFrame(tick); } else cancelAnimationFrame(frame);
  }
  const watch = new IntersectionObserver(([e]) => { if (!root.isConnected) return end(); seen = e.isIntersecting; run(); });
  const size = new ResizeObserver(fit);
  const point = (e) => { const b = root.getBoundingClientRect(); lean.tx = clamp((e.clientX - b.left) / b.width) * 2 - 1; lean.ty = clamp((e.clientY - b.top) / b.height) * 2 - 1; };
  const hide = () => run();
  function end() {
    cancelAnimationFrame(frame); watch.disconnect(); size.disconnect();
    removeEventListener("pointermove", point); document.removeEventListener("visibilitychange", hide);
    renderer.dispose(); renderer.forceContextLoss();
  }
  addEventListener("pointermove", point, { passive: true });
  document.addEventListener("visibilitychange", hide);
  pause.addEventListener("click", () => { wanted = !wanted; pause.textContent = wanted ? "Pause" : "Play"; run(); });
  fit(); paint(); size.observe(canvas); watch.observe(root); root.classList.add("ready");
}
