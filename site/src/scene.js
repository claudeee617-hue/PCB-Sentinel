// Lit 3D view of the sample board. Build: see site/README.md
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { Reflector } from "three/examples/jsm/objects/Reflector.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { GTAOPass } from "three/examples/jsm/postprocessing/GTAOPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";

const R = window.RUN, B = R.board, box = document.querySelector("#gl");
const [x0, y0, x1, y1] = B.box, W = x1 - x0, H = y1 - y0;
const X = x => x - x0 - W / 2, Z = y => y - y0 - H / 2;

function start() {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.6));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  box.append(renderer.domElement);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x060911);
  const camera = new THREE.PerspectiveCamera(36, 1, 1, 600);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.enableZoom = false; controls.enablePan = false;
  controls.maxPolarAngle = 1.35; controls.autoRotateSpeed = 0.9;

  // Board artwork painted on canvases: colour, height (for normals) and roughness.
  const S = 1024 / W, cv = () => Object.assign(document.createElement("canvas"), { width: 1024, height: Math.round(H * S) });
  function paint(bg, copper, pad, text) {
    const c = cv(), g = c.getContext("2d");
    g.fillStyle = bg; g.fillRect(0, 0, c.width, c.height);
    g.lineCap = g.lineJoin = "round"; g.strokeStyle = copper;
    for (const t of B.tracks.filter(t => t.l === "F.Cu")) {
      g.lineWidth = t.w * S; g.beginPath();
      t.p.forEach(([x, y], i) => g[i ? "lineTo" : "moveTo"]((x - x0) * S, (y - y0) * S)); g.stroke();
    }
    g.fillStyle = pad;
    for (const p of B.parts) for (const [x, y, w, h, th] of p.pads) {
      if (th) { g.beginPath(); g.arc((x - x0) * S, (y - y0) * S, w / 2 * S, 0, 7); g.fill(); }
      else g.fillRect((x - w / 2 - x0) * S, (y - h / 2 - y0) * S, w * S, h * S);
    }
    for (const [x, y, s] of B.vias) { g.beginPath(); g.arc((x - x0) * S, (y - y0) * S, s / 2 * S, 0, 7); g.fill(); }
    if (text) {
      g.fillStyle = text; g.font = `600 ${1.7 * S}px sans-serif`; g.textAlign = "center";
      for (const p of B.parts) g.fillText(p.ref, (p.x - x0) * S, (p.y - y0 - 2) * S);
    }
    return c;
  }
  const colour = new THREE.CanvasTexture(paint("#17503a", "#2c7354", "#d9b45a", "#eef4ff"));
  colour.colorSpace = THREE.SRGBColorSpace; colour.anisotropy = 8;
  // Glossy pads, satin traces, matte mask (roughness is read from the green channel).
  const rough = new THREE.CanvasTexture(paint("rgb(0,200,0)", "rgb(0,115,0)", "rgb(0,55,0)", "rgb(0,235,0)"));
  const normal = (() => {
    const src = paint("#000", "#808080", "#fff", "#c0c0c0"), w = src.width, h = src.height;
    const soft = cv().getContext("2d"); soft.filter = "blur(2px)"; soft.drawImage(src, 0, 0);
    const d = soft.getImageData(0, 0, w, h).data, out = new ImageData(w, h);
    const at = (x, y) => d[(Math.min(h - 1, Math.max(0, y)) * w + Math.min(w - 1, Math.max(0, x))) * 4] / 255;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const v = new THREE.Vector3((at(x - 1, y) - at(x + 1, y)) * 2.5, (at(x, y + 1) - at(x, y - 1)) * 2.5, 1).normalize();
      out.data.set([v.x * 127 + 128, v.y * 127 + 128, v.z * 127 + 128, 255], (y * w + x) * 4);
    }
    const c = cv(); c.getContext("2d").putImageData(out, 0, 0);
    return new THREE.CanvasTexture(c);
  })();

  // Shared shader additions: world-space grain and a cool Fresnel rim.
  const grain = { value: 1 }, rim = { value: 1 };
  function patch(m) {
    m.onBeforeCompile = s => {
      s.uniforms.uGrain = grain; s.uniforms.uRim = rim;
      s.vertexShader = "varying vec3 vW;\n" + s.vertexShader.replace("#include <project_vertex>", "#include <project_vertex>\nvW=(modelMatrix*vec4(transformed,1.0)).xyz;");
      s.fragmentShader = `varying vec3 vW; uniform float uGrain; uniform float uRim;
float h3(vec3 p){return fract(sin(dot(p,vec3(127.1,311.7,74.7)))*43758.5453);}
float vn(vec3 p){vec3 i=floor(p),f=fract(p);f=f*f*(3.0-2.0*f);
return mix(mix(mix(h3(i),h3(i+vec3(1,0,0)),f.x),mix(h3(i+vec3(0,1,0)),h3(i+vec3(1,1,0)),f.x),f.y),
mix(mix(h3(i+vec3(0,0,1)),h3(i+vec3(1,0,1)),f.x),mix(h3(i+vec3(0,1,1)),h3(i+vec3(1,1,1)),f.x),f.y),f.z);}
` + s.fragmentShader
        .replace("#include <color_fragment>", "#include <color_fragment>\ndiffuseColor.rgb*=1.0+uGrain*(vn(vW*3.0)*0.6+vn(vW*11.0)*0.4-0.5)*0.55;")
        .replace("#include <opaque_fragment>", "outgoingLight+=uRim*vec3(0.1,0.75,0.95)*pow(1.0-clamp(dot(normalize(vNormal),normalize(vViewPosition)),0.0,1.0),4.0)*0.6;\n#include <opaque_fragment>");
    };
    return m;
  }
  const std = o => patch(new THREE.MeshStandardMaterial(o));
  const edge = std({ color: 0x6b7f45, roughness: 0.8 });
  const top = std({ map: colour, normalMap: normal, roughnessMap: rough, roughness: 1, metalness: 0.15 });
  const board = new THREE.Group(); scene.add(board);
  const add = (geo, mat, x, y, z) => {
    const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z);
    m.castShadow = m.receiveShadow = true; board.add(m); return m;
  };
  add(new THREE.BoxGeometry(W, 1.6, H), [edge, edge, top, edge, edge, edge], 0, 0, 0);

  // Simplified part bodies placed from the real pad positions (not the vendor 3D models).
  const black = std({ color: 0x151821, roughness: 0.45 }), tan = std({ color: 0xb08a55, roughness: 0.55 }),
    tin = std({ color: 0xd5dbe5, roughness: 0.25, metalness: 0.85 }), gold = std({ color: 0xe0b84f, roughness: 0.3, metalness: 0.9 });
  // Fake subsurface scattering: the LED lens wraps its own light through the material.
  const led = patch(new THREE.MeshPhysicalMaterial({ color: 0xff8a8a, roughness: 0.25, transmission: 0.55, thickness: 1.4, emissive: 0xff3048, emissiveIntensity: 1.6 }));
  for (const p of B.parts) {
    const pads = p.pads, cx = pads.reduce((a, q) => a + q[0], 0) / pads.length, cy = pads.reduce((a, q) => a + q[1], 0) / pads.length;
    const sx = Math.max(...pads.map(q => q[0])) - Math.min(...pads.map(q => q[0])), sz = Math.max(...pads.map(q => q[1])) - Math.min(...pads.map(q => q[1]));
    if (p.ref[0] === "J") {
      add(new THREE.BoxGeometry(sx + 2.4, 2.2, sz + 2.4), black, X(cx), 1.9, Z(cy));
      for (const q of pads) add(new THREE.BoxGeometry(0.7, 6, 0.7), gold, X(q[0]), 3.4, Z(q[1]));
    } else if (p.ref[0] === "U") {
      add(new THREE.BoxGeometry(Math.max(sx * 0.62, 1.4), 1.1, Math.max(sz * 0.9, 1.4)), black, X(cx), 1.45, Z(cy));
      for (const q of pads) add(new THREE.BoxGeometry(q[2], 0.3, q[3] * 0.6), tin, X(q[0]), 0.95, Z(q[1]));
    } else {
      const along = sx >= sz, len = Math.max(sx, sz), body = p.ref[0] === "C" ? tan : p.ref[0] === "D" ? led : black;
      add(new THREE.BoxGeometry(along ? len * 0.72 : 1.5, p.ref[0] === "C" ? 1.2 : 0.8, along ? 1.5 : len * 0.72), body, X(cx), 1.3, Z(cy));
      for (const q of pads) add(new THREE.BoxGeometry(along ? 0.6 : 1.55, 0.95, along ? 1.55 : 0.6), tin, X(q[0]), 1.28, Z(q[1]));
    }
  }
  // Fault markers from the recorded run. Only these (and the LED) are bright enough to bloom.
  const parts = board.children.slice(1).map((m, i) => ({ m, y: m.position.y, lag: (i % 11) / 30 }));
  let landed = 0;
  const rings = [];
  const red = new THREE.MeshBasicMaterial({ color: new THREE.Color(4, 0.5, 0.7) }), amber = new THREE.MeshBasicMaterial({ color: new THREE.Color(3, 1.8, 0.2) });
  const seen = new Set();
  for (const f of R.findings) {
    if (!("x" in f) || f.x < x0 || f.x > x1 || f.y < y0 || f.y > y1) continue;
    const key = `${Math.round(f.x / 2)},${Math.round(f.y / 2)}`;
    if (seen.has(key) || !["FAIL", "WARNING"].includes(f.state)) continue;
    seen.add(key);
    const m = new THREE.Mesh(new THREE.TorusGeometry(1.25, 0.09, 8, 40), f.state === "FAIL" ? red : amber);
    m.rotation.x = -Math.PI / 2; m.position.set(X(f.x), 1.15, Z(f.y)); board.add(m); rings.push(m);
  }

  const hemi = new THREE.HemisphereLight(0xbcd6ff, 0x1a2136, 1.7);
  const sun = new THREE.DirectionalLight(0xfff0dd, 3.4);
  sun.position.set(-30, 48, 22); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.radius = 5; sun.shadow.bias = -0.0005;
  Object.assign(sun.shadow.camera, { left: -45, right: 45, top: 45, bottom: -45, near: 1, far: 140 });
  const back = new THREE.DirectionalLight(0x22d3ee, 1.1); back.position.set(30, 14, -36);
  scene.add(hemi, sun, back);

  // Bench: a planar mirror under a tinted, slightly see-through sheet.
  const mirror = new Reflector(new THREE.PlaneGeometry(600, 600), { textureWidth: 1024, textureHeight: 1024, color: 0x8899aa });
  mirror.rotation.x = -Math.PI / 2; mirror.position.y = -6;
  const tint = new THREE.Mesh(new THREE.PlaneGeometry(600, 600), new THREE.MeshStandardMaterial({ color: 0x080d18, roughness: 0.6, transparent: true, opacity: 0.86 }));
  tint.rotation.x = -Math.PI / 2; tint.position.y = -5.98; tint.receiveShadow = true;
  scene.add(mirror, tint);
  const fog = new THREE.FogExp2(0x060911, 0.0048);

  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const ao = new GTAOPass(scene, camera, 2, 2);
  ao.updateGtaoMaterial({ radius: 2.2, distanceExponent: 1.5, thickness: 2, scale: 1.3 });
  composer.addPass(ao);
  const bloom = new UnrealBloomPass(new THREE.Vector2(2, 2), 0.7, 0.45, 1.05);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());

  const effects = {
    "Grain": on => grain.value = on ? 1 : 0,
    "Normal map": on => top.normalScale.setScalar(on ? 1 : 0),
    "Roughness map": on => { top.roughnessMap = on ? rough : null; top.roughness = on ? 1 : 0.55; top.needsUpdate = true; },
    "Ambient occlusion": on => ao.enabled = on,
    "Soft shadows": on => { sun.castShadow = on; },
    "LED glow-through": on => { led.transmission = on ? 0.55 : 0; led.emissiveIntensity = on ? 1.6 : 0; led.needsUpdate = true; },
    "Reflection": on => { mirror.visible = on; tint.material.opacity = on ? 0.86 : 1; },
    "Rim light": on => rim.value = on ? 1 : 0,
    "Fog": on => { scene.fog = on ? fog : null; },
    "Bloom": on => bloom.enabled = on,
    "ACES tone map": on => { renderer.toneMapping = on ? THREE.ACESFilmicToneMapping : THREE.NoToneMapping; renderer.toneMappingExposure = 1.3; }
  };
  const bar = document.querySelector("#fx"), state = {};
  const set = (name, on) => {
    state[name] = on; effects[name](on);
    [...bar.children].find(b => b.dataset.fx === name)?.setAttribute("aria-pressed", String(on));
  };
  for (const name of Object.keys(effects)) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn"; b.dataset.fx = name; b.textContent = name;
    b.onclick = () => set(name, !state[name]);
    bar.append(b); set(name, true);
  }
  const all = document.querySelector("#fx-all");
  all.onclick = () => {
    const on = !Object.values(state).every(Boolean);
    Object.keys(effects).forEach(n => set(n, on));
    all.textContent = on ? "Show plain plastic" : "Turn the lights on";
  };

  const fit = () => {
    const w = box.clientWidth, h = box.clientHeight;
    renderer.setSize(w, h); composer.setSize(w, h); camera.aspect = w / h;
    const d = Math.max(1, 1.25 / camera.aspect);
    camera.position.setLength(1); camera.position.set(0.5, 0.62, 0.78).multiplyScalar(56 * d);
    camera.updateProjectionMatrix(); controls.update();
  };
  new ResizeObserver(fit).observe(box); fit();
  let visible = true;
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; }).observe(box);
  renderer.setAnimationLoop(t => {
    if (!visible) return;
    const still = document.documentElement.classList.contains("still");
    controls.autoRotate = !still;
    // Parts drop onto the board as the section scrolls into view. The page scroll is left alone.
    const r = box.getBoundingClientRect();
    const want = still ? 1 : Math.min(1, Math.max(0, (innerHeight - r.top) / (innerHeight * 0.85)));
    landed += (want - landed) * 0.08;
    for (const q of parts) {
      const k = Math.min(1, Math.max(0, (landed - q.lag) / 0.65));
      q.m.position.y = q.y + (1 - k) ** 3 * 26;
    }
    board.rotation.y = (1 - landed) * -1.1;
    rings.forEach((m, i) => m.scale.setScalar(still ? 1 : 1 + 0.12 * Math.sin(t / 350 + i)));
    controls.update(); composer.render();
  });
  box.dataset.ready = "1";
}

new IntersectionObserver(([e], o) => {
  if (!e.isIntersecting) return;
  o.disconnect();
  try { start(); } catch (err) {
    console.warn(err);
    box.textContent = "This browser could not start 3D graphics. The rest of the page works without it.";
  }
}, { rootMargin: "300px" }).observe(box);
