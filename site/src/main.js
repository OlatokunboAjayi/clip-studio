import '@fontsource/anton/latin-400.css'
import '@fontsource/inter/latin-400.css'
import '@fontsource/inter/latin-600.css'
import '@fontsource/inter/latin-800.css'
import * as THREE from 'three'
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js'
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js'
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js'
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js'
import Lenis from 'lenis'

// ---------- config ----------
const Q = new URLSearchParams(location.search)
const DEBUG_P = Q.has('p') ? Math.min(1, Math.max(0, parseFloat(Q.get('p')) || 0)) : null
const CLEAN = Q.has('clean')
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
const coarse = matchMedia('(pointer: coarse)').matches
const BG = new THREE.Color(0x0b0b0e), YEL = new THREE.Color(0xffe600)
const FOV = 50, SH = 2, FILL = (SH / 2) / Math.tan(FOV * Math.PI / 360)
const CUTS = [0, 0.27, 0.54, 0.80, 1]
const HOLD_R = 0.05, HOLD_T = 0.006
const warp = r => r < HOLD_R ? r / HOLD_R * HOLD_T : HOLD_T + (r - HOLD_R) / (1 - HOLD_R) * (1 - HOLD_T)
const unwarp = t => t < HOLD_T ? t / HOLD_T * HOLD_R : HOLD_R + (t - HOLD_T) / (1 - HOLD_T) * (1 - HOLD_R)
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x))
// approach ease: start slope 0.6, end slope 0.08, so perceived zoom speed matches across each cut
const ease = u => { const s0 = .6, s1 = .08; return s0 * u + (3 - 2 * s0 - s1) * u * u + (s0 + s1 - 2) * u * u * u }
const rnd = (() => { let s = 7; return () => (s = (s * 16807) % 2147483647) / 2147483647 })()

const canvas = document.getElementById('gl')
const body = document.body
let renderer
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' })
  if (!renderer.getContext()) throw new Error('no gl')
} catch (e) { body.classList.add('no-gl', 'ready'); setupHud(null); throw e }
renderer.setClearColor(BG, 1)
renderer.toneMapping = THREE.NoToneMapping

let W = innerWidth, H = canvas.clientHeight || innerHeight, aspect = W / H
const pr = () => Math.min(devicePixelRatio || 1, coarse ? 1.6 : 2, Math.sqrt(4.6e6 / (W * H)))
const fit = () => Math.max(1, 1.5 / aspect)

// ---------- shared points material ----------
const pointsUniforms = { uPx: { value: 1 }, uTime: { value: 0 }, uReveal: { value: 0 }, uBg: { value: BG }, uBeat: { value: 0 } }
function pointsMat(extra = {}, vertexBody = '') {
  return new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, vertexColors: true,
    uniforms: { ...pointsUniforms, uFog: { value: extra.fog ?? 0.03 }, uReveal: extra.reveal ? pointsUniforms.uReveal : { value: 1 } },
    vertexShader: `
      attribute float aSize; attribute float aRnd; ${extra.decl || ''}
      uniform float uPx, uTime, uFog, uReveal, uBeat; uniform vec3 uBg;
      varying vec3 vC; varying float vA;
      void main(){
        vec3 p = position; vC = color; vA = 1.0;
        ${vertexBody}
        vec4 mv = modelViewMatrix * vec4(p,1.0);
        gl_Position = projectionMatrix * mv;
        float d = -mv.z;
        float f = 1.0 - exp(-pow(uFog*d, 2.0));
        vC = mix(vC, uBg, f);
        vA *= smoothstep(aRnd, aRnd + 0.08, uReveal * 1.08);
        gl_PointSize = clamp(aSize * uPx * 34.0 / max(d, 0.1), 1.0, 48.0);
      }`,
    fragmentShader: `
      varying vec3 vC; varying float vA;
      void main(){ float d = length(gl_PointCoord - 0.5); if(d > 0.5) discard;
        gl_FragColor = vec4(vC, vA * smoothstep(0.5, 0.32, d)); }`
  })
}
function pointsGeo(pos, col, size) {
  const g = new THREE.BufferGeometry(), n = pos.length / 3
  const r = new Float32Array(n); for (let i = 0; i < n; i++) r[i] = rnd()
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3))
  g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3))
  g.setAttribute('aSize', new THREE.Float32BufferAttribute(size, 1))
  g.setAttribute('aRnd', new THREE.Float32BufferAttribute(r, 1))
  return g
}
// dust that never sits between the camera and a screen at the cut
function dust(n, spread, colors = [0x3a3a44, 0x6a6a76, 0x9a9aa6]) {
  const p = [], c = [], s = [], tmp = new THREE.Color()
  while (p.length / 3 < n) {
    const x = (rnd() - .5) * spread[0], y = (rnd() - .5) * spread[1], z = spread[2] + rnd() * spread[3]
    if (z > -2.5 && Math.hypot(x, y) < 4.5) continue
    p.push(x, y, z); tmp.set(colors[(rnd() * colors.length) | 0]); c.push(tmp.r, tmp.g, tmp.b); s.push(.8 + rnd() * 1.4)
  }
  return new THREE.Points(pointsGeo(p, c, s), pointsMat({ reveal: true }))
}

// ---------- canvas textures (Anton) ----------
function tex(cv) { const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t }
const CAPS = [['HE REALLY', 'SAID', 'THAT', 'TikTok'], ['NOBODY WAS', 'READY', '', 'Reels'], ['WAIT FOR', 'THE END', '', 'Shorts'], ['THIS IS', 'CRAZY', '', 'X'], ['HOLD', 'ON', 'WHAT', 'TikTok'], ['THE CHAT', 'LOST IT', '', 'Shorts']]
const HUES = [[255, 120, 60], [80, 140, 255], [200, 80, 255], [40, 200, 160], [255, 80, 120], [120, 200, 255]]
function cardTex(i) {
  const cv = document.createElement('canvas'); cv.width = 360; cv.height = 640; const g = cv.getContext('2d')
  const [r, gg, b] = HUES[i % HUES.length]
  const bg = g.createLinearGradient(0, 0, 0, 640); bg.addColorStop(0, `rgb(${r * .22},${gg * .22},${b * .22})`); bg.addColorStop(1, '#0b0b0e')
  g.fillStyle = bg; g.fillRect(0, 0, 360, 640)
  for (let k = 0; k < 5; k++) { const rg = g.createRadialGradient(60 + k * 70, 160 + (k % 3) * 90, 0, 60 + k * 70, 160 + (k % 3) * 90, 140)
    rg.addColorStop(0, `rgba(${r},${gg},${b},.35)`); rg.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = rg; g.fillRect(0, 0, 360, 640) }
  g.fillStyle = 'rgba(255,255,255,.12)'; g.beginPath(); g.arc(180, 250, 70, 0, 7); g.fill(); g.fillRect(95, 330, 170, 150)
  const [a, hi, c, plat] = CAPS[i % CAPS.length]
  g.font = '800 22px Inter'; g.fillStyle = '#f3f3f5'; g.fillText(plat, 22, 44)
  g.textAlign = 'center'; g.font = '400 50px Anton'; g.lineWidth = 8; g.strokeStyle = '#0b0b0e'
  const line = (txt, y, col) => { if (!txt) return; g.strokeText(txt, 180, y); g.fillStyle = col; g.fillText(txt, 180, y) }
  line(a, 470, '#f3f3f5'); line(hi, 526, '#FFE600'); line(c, 582, '#f3f3f5')
  g.fillStyle = 'rgba(255,255,255,.18)'; g.fillRect(22, 612, 316, 6); g.fillStyle = '#FFE600'; g.fillRect(22, 612, 120 + i * 30, 6)
  return tex(cv)
}
function frameTex(i) {
  const cv = document.createElement('canvas'); cv.width = 384; cv.height = 216; const g = cv.getContext('2d')
  const [r, gg, b] = HUES[(i + 2) % HUES.length]
  g.fillStyle = `rgb(${r * .14},${gg * .14},${b * .14})`; g.fillRect(0, 0, 384, 216)
  for (let k = 0; k < 3; k++) { const rg = g.createRadialGradient(80 + k * 110, 100, 0, 80 + k * 110, 100, 110)
    rg.addColorStop(0, `rgba(${r},${gg},${b},.28)`); rg.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = rg; g.fillRect(0, 0, 384, 216) }
  g.fillStyle = 'rgba(255,255,255,.1)'; g.beginPath(); g.arc(192, 92, 38, 0, 7); g.fill(); g.fillRect(140, 136, 104, 80)
  g.font = '600 16px Inter'; g.fillStyle = 'rgba(243,243,245,.7)'; g.fillText(`0${i}:${(17 * i + 12) % 60}`.padEnd(5, '0'), 14, 202)
  return tex(cv)
}

// ---------- worlds ----------
const worlds = []
function world() {
  const scene = new THREE.Scene(); scene.background = BG
  const cam = new THREE.PerspectiveCamera(FOV, aspect, 0.05, 220)
  const w = { scene, cam, screen: null, frame: null, update: () => {} }
  worlds.push(w); return w
}
const rtOpts = { type: THREE.HalfFloatType, depthBuffer: true }
const rt = new THREE.WebGLRenderTarget(4, 4, rtOpts)
function addScreen(w) {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: rt.texture, toneMapped: false, fog: false, transparent: true, depthWrite: false }))
  m.renderOrder = 5; w.scene.add(m); w.screen = m
  const lg = new THREE.BufferGeometry().setFromPoints([[-.5, -.5], [.5, -.5], [.5, .5], [-.5, .5], [-.5, -.5]].map(([x, y]) => new THREE.Vector3(x, y, 0)))
  const f = new THREE.Line(lg, new THREE.LineBasicMaterial({ color: YEL, toneMapped: false })); w.scene.add(f); w.frame = f
  sizeScreen(w)
}
function sizeScreen(w) { if (!w.screen) return; w.screen.scale.set(SH * aspect, SH, 1); w.frame.scale.set(SH * aspect + .08, SH + .08, 1) }
const look = new THREE.Vector3()
// camera on approach: from a start pose to exactly filling the screen at the world origin
function approach(cam, u, t, start, tgt, roll = 0) {
  const e = ease(clamp(u)), k = (1 - e) * (1 - e)
  const bob = reduce ? 0 : k
  const zs = start[2] * fit()
  cam.position.set(start[0] * k + Math.sin(t * .4) * .12 * bob, start[1] * k + Math.sin(t * .55) * .08 * bob, FILL + (zs - FILL) * (1 - e))
  look.set(tgt[0] * k, tgt[1] * k, 0); cam.up.set(Math.sin(roll * k), Math.cos(roll * k), 0); cam.lookAt(look)
}

// W0 · hero: dot-matrix logo over a filmstrip; the middle frame is the way in
function buildHero(logoPts) {
  const w = world(); const s = w.scene
  s.add(dust(2600, [90, 46, -70, 80]))
  const logo = new THREE.Points(logoPts, pointsMat({ reveal: true, fog: .018 }))
  logo.position.set(0, 4.3, -7); s.add(logo)
  const strip = new THREE.Group(); s.add(strip)
  const fw = () => SH * aspect, gap = .32
  const frames = []
  for (let i = -4; i <= 4; i++) {
    if (i === 0) continue
    const m = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: frameTex(i + 4), toneMapped: false }))
    m.userData.i = i; frames.push(m); strip.add(m)
  }
  const holes = new THREE.InstancedMesh(new THREE.PlaneGeometry(.16, .1), new THREE.MeshBasicMaterial({ color: 0x26262e, toneMapped: false }), 240)
  strip.add(holes)
  const lay = () => {
    frames.forEach(m => { m.scale.set(fw(), SH, 1); m.position.set(m.userData.i * (fw() + gap), 0, -.02) })
    const span = 9 * (fw() + gap), M = new THREE.Matrix4()
    for (let k = 0; k < 120; k++) { const x = -span / 2 + k * span / 120
      M.makeTranslation(x, SH / 2 + .2, -.02); holes.setMatrixAt(k, M); M.makeTranslation(x, -SH / 2 - .2, -.02); holes.setMatrixAt(120 + k, M) }
    holes.instanceMatrix.needsUpdate = true
  }
  w.relayout = lay; lay(); addScreen(w)
  w.update = (u, t) => { const land = aspect > 1.05
    approach(w.cam, u, t, land ? [-4.6, .7, 15] : [0, .9, 15], land ? [-4.6, -.35, 0] : [0, -2.4 * fit(), 0]); logo.rotation.y = Math.sin(t * .25) * .06 }
  return w
}

// W1 · moments: an energy waveform, a playhead, clips rising out of the peaks
function buildMoments() {
  const w = world(); const s = w.scene
  s.add(dust(1800, [80, 40, -60, 70], [0x3a3a44, 0x6a6a76]))
  const N = 150, bars = new THREE.InstancedMesh(new THREE.BoxGeometry(.13, 1, .13), new THREE.MeshBasicMaterial({ toneMapped: false }), N)
  const hgt = [], peaks = [24, 62, 108, 131], M = new THREE.Matrix4(), C = new THREE.Color()
  for (let i = 0; i < N; i++) { let h = .25 + .35 * Math.abs(Math.sin(i * .37)) + .3 * Math.abs(Math.sin(i * 1.7 + 1))
    peaks.forEach(p => h += 2.4 * Math.exp(-((i - p) ** 2) / 14)); hgt.push(h) }
  s.add(bars)
  const X = i => -15 + i * 30 / (N - 1)
  const head = new THREE.Mesh(new THREE.PlaneGeometry(.05, 5), new THREE.MeshBasicMaterial({ color: YEL, toneMapped: false }))
  head.position.set(0, -.6, -1.6); s.add(head)
  const cards = peaks.slice(0, 3).map((p, j) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(1.15, 2.04), new THREE.MeshBasicMaterial({ map: cardTex(j), toneMapped: false, transparent: true }))
    m.position.set(X(p), 0, -3.2); s.add(m); return { m, x: X(p) }
  })
  addScreen(w)
  w.update = (u, t) => {
    approach(w.cam, u, t, [-3.2, .9, 12], [-.6, .5, 0], .05)
    const hx = -15 + 30 * clamp(.12 + u * .95 + (reduce ? 0 : Math.sin(t * .3) * .01))
    head.position.x = hx
    for (let i = 0; i < N; i++) {
      const passed = X(i) < hx, isPeak = peaks.some(p => Math.abs(i - p) < 4)
      const h = hgt[i] * (1 + (reduce ? 0 : .06 * Math.sin(t * 3 + i * .5)))
      M.makeScale(1, h, 1).setPosition(X(i), -2.6 + h / 2, -1.6); bars.setMatrixAt(i, M)
      bars.setColorAt(i, C.set(isPeak && passed ? 0xffe600 : passed ? 0xc4c4cf : 0x3a3a44))
    }
    bars.instanceMatrix.needsUpdate = true; bars.instanceColor.needsUpdate = true
    cards.forEach(c => { const q = clamp((hx - c.x) / 4); const e = 1 - (1 - q) ** 3
      c.m.position.y = -1.6 + e * 3.5; c.m.material.opacity = e; c.m.visible = q > 0; c.m.rotation.y = (1 - e) * .5 })
  }
  return w
}

// W2 · sound: rings of points pulsing out on a 130 bpm beat
function buildSound() {
  const w = world(); const s = w.scene
  s.add(dust(1400, [80, 40, -60, 70], [0x3a3a44, 0x6a6a76]))
  const p = [], c = [], z = [], tmp = new THREE.Color()
  for (let ring = 0; ring < 22; ring++) { const r0 = ring * .55, n = 90 + ring * 26, yel = ring % 5 === 0
    for (let k = 0; k < n; k++) { const a = k / n * Math.PI * 2; p.push(Math.cos(a), Math.sin(a), -1.4 - rnd() * .3)
      tmp.set(yel ? 0xffe600 : rnd() < .5 ? 0x9a9aa6 : 0x6a6a76); c.push(tmp.r, tmp.g, tmp.b); z.push(1.1 + rnd() * .8) }
    ;(w.r0 ||= []).push(...Array(n).fill(r0)) }
  const g = pointsGeo(p, c, z); g.setAttribute('aR0', new THREE.Float32BufferAttribute(w.r0, 1))
  const rings = new THREE.Points(g, pointsMat({ fog: .025, decl: 'attribute float aR0;' }, `
    float r = 1.7 + mod(aR0 + uTime * 0.85, 12.1);
    p.xy *= r * (1.0 + 0.04 * uBeat * exp(-r * 0.15));
    vA = smoothstep(1.7, 2.4, r) * (1.0 - smoothstep(10.5, 13.8, r)) * (0.65 + 0.35 * uBeat);`))
  s.add(rings)
  const eq = new THREE.InstancedMesh(new THREE.BoxGeometry(.18, 1, .18), new THREE.MeshBasicMaterial({ toneMapped: false }), 48)
  s.add(eq); const M = new THREE.Matrix4(), C = new THREE.Color()
  addScreen(w)
  w.update = (u, t) => {
    approach(w.cam, u, t, [0, -1.4, 12], [0, -.3, 0], -.08)
    for (let i = 0; i < 48; i++) { const x = (i - 23.5) * .36
      const h = .2 + (reduce ? .5 : (.5 + .5 * Math.sin(t * 6 + i * .7)) * (.6 + 1.6 * pointsUniforms.uBeat.value) * Math.exp(-Math.abs(x) * .12))
      M.makeScale(1, h, 1).setPosition(x, -2.7 + h / 2, -1.2); eq.setMatrixAt(i, M); eq.setColorAt(i, C.set(i % 6 === 0 ? 0xffe600 : 0xc4c4cf)) }
    eq.instanceMatrix.needsUpdate = true; eq.instanceColor.needsUpdate = true
  }
  return w
}

// W3 · post: a helix of finished clips going out to every platform
function buildPost() {
  const w = world(); const s = w.scene
  s.add(dust(2000, [90, 50, -70, 80]))
  const helix = new THREE.Group(); s.add(helix)
  const texs = CAPS.map((_, i) => cardTex(i))
  for (let i = 0; i < 22; i++) {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(1.25, 2.22), new THREE.MeshBasicMaterial({ map: texs[i % texs.length], toneMapped: false, side: THREE.DoubleSide }))
    const a = i * .62, y = -4.2 + i * .4; m.position.set(Math.cos(a) * 4.2, y, Math.sin(a) * 4.2); m.lookAt(0, y, 0); m.rotateY(Math.PI); helix.add(m)
  }
  w.update = (u, t) => {
    const e = 1 - (1 - clamp(u)) ** 2, f = fit()
    helix.position.x = aspect > 1 ? 2.6 : 0
    helix.rotation.y = (reduce ? 0 : t * .12) + u * 1.6
    w.cam.position.set(Math.sin(t * .3) * .15 * (reduce ? 0 : 1), -1.4 * e + .2, (12 - 1.5 * e) * f)
    look.set(helix.position.x * e * .6, -.2 * e, 0); w.cam.up.set(0, 1, 0); w.cam.lookAt(look)
  }
  return w
}

// ---------- logo points from text ----------
function logoGeo() {
  const cw = 1200, ch = 360, cv = document.createElement('canvas'); cv.width = cw; cv.height = ch; const g = cv.getContext('2d')
  g.font = '400 300px Anton'; g.textBaseline = 'middle'
  const wC = g.measureText('CLIP').width, wD = g.measureText('.').width, x0 = (cw - wC - wD) / 2
  g.fillStyle = '#fff'; g.fillText('CLIP', x0, ch / 2 + 10); g.fillStyle = '#f00'; g.fillText('.', x0 + wC, ch / 2 + 10)
  const d = g.getImageData(0, 0, cw, ch).data, p = [], c = [], s = [], WU = 15, tmp = new THREE.Color()
  for (let y = 0; y < ch; y += 5) for (let x = 0; x < cw; x += 5) {
    const i = (y * cw + x) * 4; if (d[i + 3] < 128) continue
    const red = d[i + 1] < 100
    for (let l = 0; l < 3; l++) { p.push((x - cw / 2) / cw * WU + (rnd() - .5) * .02, -(y - ch / 2) / cw * WU, (l - 1) * .22)
      tmp.set(red ? 0xffe600 : l === 1 ? 0xf3f3f5 : 0x9a9aa6); c.push(tmp.r, tmp.g, tmp.b); s.push(l === 1 ? 1.5 : 1.1) }
  }
  return pointsGeo(p, c, s)
}

// ---------- post-processing ----------
const LensShader = {
  uniforms: { tDiffuse: { value: null }, uK: { value: .06 }, uCA: { value: .0016 }, uVig: { value: .85 }, uGrain: { value: CLEAN ? 0 : .045 }, uTime: { value: 0 }, uAsp: { value: 1 } },
  vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`,
  fragmentShader: `
    uniform sampler2D tDiffuse; uniform float uK, uCA, uVig, uGrain, uTime, uAsp; varying vec2 vUv;
    float h(vec2 p){ return fract(sin(dot(p, vec2(12.9898,78.233))) * 43758.5453); }
    void main(){
      vec2 d = vUv - 0.5; float r2 = dot(d, d);
      vec2 uv = 0.5 + d * (1.0 + uK * r2) / (1.0 + uK * 0.5);
      vec2 o = d * uCA * (0.4 + r2 * 2.0);
      vec3 col = vec3(texture2D(tDiffuse, uv + o).r, texture2D(tDiffuse, uv).g, texture2D(tDiffuse, uv - o).b);
      col *= mix(1.0, smoothstep(0.95, 0.2, length(d * vec2(uAsp, 1.0)) / max(uAsp, 1.0) * 1.25), uVig);
      col += (h(vUv * 1000.0 + uTime) - 0.5) * uGrain;
      gl_FragColor = vec4(col, 1.0);
    }`
}
const composer = new EffectComposer(renderer)
const renderPass = new RenderPass(new THREE.Scene(), new THREE.PerspectiveCamera())
const bloom = new UnrealBloomPass(new THREE.Vector2(W, H), .5, .5, .62)
const lens = new ShaderPass(LensShader)
composer.addPass(renderPass); composer.addPass(bloom); composer.addPass(lens); composer.addPass(new OutputPass())
const scratch = new THREE.WebGLRenderTarget(64, 64, rtOpts)

function resize(force) {
  const nw = innerWidth, nh = canvas.clientHeight || innerHeight
  if (!force && coarse && nw === W && Math.abs(nh - H) < 160) return
  W = nw; H = nh; aspect = W / H
  const r = pr(); renderer.setPixelRatio(r); renderer.setSize(W, H, false)
  composer.setPixelRatio(r); composer.setSize(W, H)
  const v = renderer.getDrawingBufferSize(new THREE.Vector2()); rt.setSize(v.x, v.y)
  pointsUniforms.uPx.value = r; lens.uniforms.uAsp.value = aspect
  worlds.forEach(w => { w.cam.aspect = aspect; w.cam.updateProjectionMatrix(); sizeScreen(w); w.relayout && w.relayout() })
}

// ---------- timeline ----------
function place(t) { for (let i = 0; i < 3; i++) if (t < CUTS[i + 1]) return [i, (t - CUTS[i]) / (CUTS[i + 1] - CUTS[i])]; return [3, (t - CUTS[3]) / (1 - CUTS[3])] }
function renderAt(t, time) {
  const [i, u] = place(t), cur = worlds[i], child = worlds[i + 1]
  pointsUniforms.uTime.value = time; pointsUniforms.uBeat.value = reduce ? 0 : Math.pow(1 - ((time * 130 / 60) % 1), 3)
  cur.update(u, time)
  if (child && cur.screen) {
    child.update(0, time)
    // the child's own screen is still empty at u=0 (it fades in after the cut), so hiding it here matches
    if (child.screen) child.screen.visible = false
    renderer.setRenderTarget(rt); renderer.render(child.scene, child.cam); renderer.setRenderTarget(null)
    if (child.screen) child.screen.visible = true
  }
  if (cur.screen) cur.screen.material.opacity = i === 0 ? 1 : clamp(u / .12) ** 2
  renderPass.scene = cur.scene; renderPass.camera = cur.cam
  lens.uniforms.uTime.value = time % 100
  composer.render()
  return i
}

// ---------- HUD ----------
let lenis = null
function journeyLen() { const j = document.getElementById('journey'); return Math.max(1, j.offsetHeight - innerHeight) }
function setupHud(getT) {
  const chaps = [...document.querySelectorAll('.chap')], nav = document.getElementById('nav')
  document.querySelectorAll('a[href^="#"]').forEach(a => a.addEventListener('click', ev => {
    const id = a.getAttribute('href'), jt = a.dataset.jump
    if (id === '#') return
    ev.preventDefault()
    const y = jt != null && getT ? unwarp(+jt) * journeyLen() : id === '#top' ? 0 : (document.querySelector(id)?.getBoundingClientRect().top ?? 0) + scrollY - 64
    if (lenis) lenis.scrollTo(y, { duration: reduce ? 0 : 1.4 }); else scrollTo(0, y)
    const target = document.querySelector(id); if (target && jt == null) { target.setAttribute('tabindex', '-1'); setTimeout(() => target.focus({ preventScroll: true }), reduce ? 0 : 900) }
  }))
  document.querySelectorAll('.copy').forEach(b => b.addEventListener('click', async () => {
    const txt = document.getElementById(b.dataset.copy).textContent
    try { await navigator.clipboard.writeText(txt) } catch (e) {}
    b.textContent = 'Copied'; document.getElementById('copied').textContent = 'Install command copied'; setTimeout(() => b.textContent = 'Copy', 1800)
  }))
  return () => {
    const t = getT ? getT() : 0
    chaps.forEach(c => c.classList.toggle('on', getT ? t >= +c.dataset.in && t < +c.dataset.out : true))
    nav.classList.toggle('solid', scrollY > innerHeight * .6)
  }
}

// ---------- boot ----------
async function boot() {
  await Promise.all([document.fonts.load('400 300px Anton'), document.fonts.load('800 22px Inter')]).catch(() => {})
  buildHero(logoGeo()); buildMoments(); buildSound(); buildPost()
  resize(true)
  // pre-warm every world (never into rt, which a visible screen samples)
  for (const w of worlds) { w.update(0, 0); renderer.compile(w.scene, w.cam); renderer.setRenderTarget(scratch); renderer.render(w.scene, w.cam) }
  renderer.setRenderTarget(null)

  if (DEBUG_P == null) {
    lenis = new Lenis({ lerp: reduce ? 1 : .09, smoothWheel: !reduce })
  }
  let tCur = DEBUG_P ?? 0
  const getT = () => tCur
  const hud = setupHud(getT)
  addEventListener('resize', () => resize(false))
  if (DEBUG_P != null) { pointsUniforms.uReveal.value = 1; body.classList.add('ready') }
  else requestAnimationFrame(() => body.classList.add('ready'))
  const t0 = performance.now()
  let last = t0
  const frame = now => {
    const dt = Math.min(.05, (now - last) / 1000); last = now
    if (lenis) lenis.raf(now)
    if (DEBUG_P == null) tCur = warp(clamp(scrollY / journeyLen()))
    if (pointsUniforms.uReveal.value < 1) pointsUniforms.uReveal.value = reduce ? 1 : clamp((now - t0) / 1800)
    const time = DEBUG_P != null && Q.has('still') ? 3 : (now - t0) / 1000
    renderAt(tCur, time); hud()
    requestAnimationFrame(frame)
  }
  requestAnimationFrame(frame)
  window.__clip = { renderAt, place, CUTS, warp, unwarp, journeyLen, setT: t => { tCur = t } }
}
boot()
