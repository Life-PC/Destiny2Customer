/* Live 3D enemies and guardians (the default art mode; ?art=2d switches to pixel art).
 *
 * Each enemy gets its own 2D canvas that game.js draws like any painted sprite; every frame Enemy3D.update() poses the
 * enemy's glTF model (three.js AnimationMixer) and copies one shared WebGL render into that canvas. Game events drive
 * the clips: atkT rising → attack, hitT rising → hit, hp ≤ 0 → death, otherwise idle.
 *
 * The models come from art/models3d/models.json: fan-made recolours of Destiny 2 game models (Bungie's assets; this is
 * an unofficial, non-commercial fan game). If the list or a model fails to load the game falls back to the 2D art.
 */
(() => {
  const THREE_URL = 'https://esm.sh/three@0.170.0';
  const LIST_URL = 'art/models3d/models.json';
  const DRACO_URL = 'https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/libs/draco/gltf/';
  const PX_H = 320;                 // canvas height of one enemy (game.js scales painted sprites by height)
  // camera direction (glTF y-up). Models face +X; this view shows them facing screen-right in 3/4.
  const VIEW = [0.42, 0.12, 0.9];

  let T = null, GLTFLoader = null, DRACOLoader = null, draco = null, SkeletonUtils = null, renderer = null, list = null, ready = null;
  const cache = new Map();          // key → Promise<gltf>

  function init() {
    if (ready) return ready;
    ready = (async () => {
      try {
        const res = await fetch(LIST_URL, { cache: 'no-cache' });
        if (!res.ok) return false;
        list = Object.fromEntries((await res.json()).map(m => [m.key, new URL(m.glb, new URL(LIST_URL, location.href)).href]));
        [T, { GLTFLoader }, { DRACOLoader }, SkeletonUtils] = await Promise.all([
          import(THREE_URL),
          import(`${THREE_URL}/examples/jsm/loaders/GLTFLoader.js`),
          import(`${THREE_URL}/examples/jsm/loaders/DRACOLoader.js`),
          import(`${THREE_URL}/examples/jsm/utils/SkeletonUtils.js`),
        ]);
        draco = new DRACOLoader().setDecoderPath(DRACO_URL);   // armour pieces are Draco-compressed
        renderer = new T.WebGLRenderer({ alpha: true, antialias: true });
        renderer.setPixelRatio(1);
        renderer.outputColorSpace = T.SRGBColorSpace;
        renderer.toneMapping = T.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.1;
        renderer.setClearColor(0x000000, 0);
        return true;
      } catch (err) { console.warn('Enemy3D: live models unavailable', err); return false; }
    })();
    return ready;
  }

  const gltfLoader = () => new GLTFLoader().setDRACOLoader(draco);
  const has = key => !!(list && list[key]);
  function gltfOf(key) {
    if (!cache.has(key)) cache.set(key, new Promise((ok, ng) => gltfLoader().load(list[key], ok, undefined, ng)));
    return cache.get(key);
  }
  const pickClip = (clips, prefix, prefer = []) => {
    const c = clips.filter(a => a.name.startsWith(prefix));
    return prefer.map(p => c.find(a => a.name.toLowerCase().includes(p))).find(Boolean) || c[0] || null;
  };

  // one live enemy: own scene / camera / mixer, drawn into its own 2D canvas
  async function create(key) {
    if (!(await init()) || !has(key)) return null;
    const gltf = await gltfOf(key).catch(() => null);
    if (!gltf) return null;
    const model = SkeletonUtils.clone(gltf.scene);
    model.traverse(o => { if (o.isMesh) o.frustumCulled = false; });
    if (!key.startsWith('guardian_')) model.rotation.y = Math.PI;   // models face +x (screen right); enemies stand on the right and face the player
    return stage(key, model, gltf.animations);
  }
  function stage(key, model, clips) {
    const scene = new T.Scene();
    scene.add(new T.HemisphereLight(0xc8d0ff, 0x2a2430, 1.3));
    const key1 = new T.DirectionalLight(0xffffff, 2.6); key1.position.set(4, 6, 6); scene.add(key1);
    const rim = new T.DirectionalLight(0xbfd8ff, 3.4); rim.position.set(-5, 3, -6); scene.add(rim);
    scene.add(model);
    const mixer = new T.AnimationMixer(model);
    const anim = {
      idle: pickClip(clips, 'idle'),
      attack: pickClip(clips, 'action', ['melee', 'fire', 'attack', 'throw', 'cast']),
      hit: pickClip(clips, 'hit'),
      death: pickClip(clips, 'death'),
      // player clips (guardian models): named after game.js motions
      shoot: pickClip(clips, 'shoot'), punch: pickClip(clips, 'melee'), throw: pickClip(clips, 'throw'),
      super: pickClip(clips, 'super'),
    };
    // frame the idle pose: feet at the bottom, room above and to the sides for attacks
    if (anim.idle) { mixer.clipAction(anim.idle).play(); mixer.update(0.01); }
    model.updateMatrixWorld(true);
    const box = new T.Box3().setFromObject(model);
    const size = box.getSize(new T.Vector3()), ctr = box.getCenter(new T.Vector3());
    const dir = new T.Vector3(...VIEW).normalize();
    const R = size.length();
    const camH = size.y * 1.3;
    const right = new T.Vector3().crossVectors(new T.Vector3(0, 1, 0), dir).normalize();
    const halfW = Math.max(...[0, 1].flatMap(ix => [0, 1].flatMap(iz => [0, 1].map(iy => {
      const p = new T.Vector3(ix ? box.max.x : box.min.x, iy ? box.max.y : box.min.y, iz ? box.max.z : box.min.z);
      return Math.abs(p.sub(ctr).dot(right));
    })))) * 1.25;
    const aspect = Math.min(1.6, Math.max(0.55, halfW * 2 / camH));
    const cam = new T.OrthographicCamera(-camH * aspect / 2, camH * aspect / 2, camH / 2, -camH / 2, 0.01, R * 10);
    const look = new T.Vector3(ctr.x, box.min.y - size.y * 0.04 + camH / 2, ctr.z);
    cam.position.copy(look).addScaledVector(dir, R * 3); cam.lookAt(look);
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(PX_H * aspect); canvas.height = PX_H;
    canvas.art = true; canvas.illus = true;          // game.js: sized by height, smooth scaling
    const ctx = canvas.getContext('2d');
    const st = { key, model, scene, cam, mixer, anim, canvas, ctx, cur: null, state: '', prevAtk: 0, prevHit: 0, dead: false };
    play(st, 'idle');
    mixer.addEventListener('finished', ev => { if (ev.action === st.cur && st.state !== 'death') play(st, 'idle'); });
    draw(st);
    return st;
  }

  function play(st, state, { once = false, speed = 1 } = {}) {
    const clip = st.anim[state] || (state !== 'idle' ? null : null);
    if (!clip) return false;
    const a = st.mixer.clipAction(clip);
    a.reset(); a.timeScale = speed;
    a.setLoop(once ? T.LoopOnce : T.LoopRepeat, Infinity);
    a.clampWhenFinished = state === 'death';
    a.play();
    if (st.cur && st.cur !== a) st.cur.crossFadeTo(a, 0.15, false);
    st.cur = a; st.state = state;
    return true;
  }

  function draw(st) {
    const { canvas } = st;
    if (renderer.domElement.width !== canvas.width || renderer.domElement.height !== canvas.height)
      renderer.setSize(canvas.width, canvas.height, false);
    renderer.render(st.scene, st.cam);
    st.ctx.clearRect(0, 0, canvas.width, canvas.height);
    st.ctx.drawImage(renderer.domElement, 0, 0);   // same task as render → the drawing buffer is still valid
  }

  // called by game.js every frame before the enemy is drawn
  function update(e, dt) {
    const st = e.live; if (!st) return;
    if (e.hp <= 0 && !st.dead) { st.dead = true; if (!play(st, 'death', { once: true, speed: 1.3 })) st.cur?.stop(); }
    else if (!st.dead) {
      if (e.atkT > st.prevAtk + 0.3) play(st, 'attack', { once: true, speed: 1.4 });
      else if (e.hitT > st.prevHit + 0.3 && st.state !== 'attack') play(st, 'hit', { once: true, speed: 1.2 });
    }
    st.prevAtk = e.atkT; st.prevHit = e.hitT;
    st.mixer.update(dt / 1000);
    draw(st);
  }

  // player: game.js tells which motion runs (shoot / punch / throw / super / hit); idle otherwise
  function updatePlayer(st, motion, dt) {
    if (motion !== st.motion) {
      st.motion = motion;
      if (motion && st.anim[motion]) play(st, motion, { once: true, speed: 1.5 });
    }
    st.mixer.update(dt / 1000);
    draw(st);
  }

  /* ---------- Guardians assembled from armour pieces ----------
   * art/armor3d/rig_<class>.glb: the guardian skeleton with hands, rifle and the class's clips.
   * art/armor3d/parts/<item hash>.glb: one armour piece skinned to that skeleton (see publish/armor3d/). The piece's
   * meshes keep their own bind pose and are driven by the rig's bones of the same name, so pieces can be swapped live.
   * Pieces are not coloured: a shader multiplies the grey detail texture by the dye colour of each pixel's slot, read
   * from the dyemap (stored as the emissive texture, extras.d2_dye = 'map') or from the vertex colour ('vertex':
   * R 85/170/255 = armour / armour accent / cloth, G 85/170/255 = cloth accent / suit / suit accent). */
  const ARMOR_DIR = 'art/armor3d/';
  const DYE_SLOTS = ['armor', 'armor2', 'cloth', 'cloth2', 'suit', 'suit2'];
  const loadURL = url => { if (!cache.has(url)) cache.set(url, new Promise((ok, ng) => gltfLoader().load(url, ok, undefined, ng))); return cache.get(url); };
  let partList = null;
  async function armorReady() {
    if (!(await init())) return false;
    if (!partList) partList = fetch(ARMOR_DIR + 'parts.json', { cache: 'no-cache' }).then(r => r.ok ? r.json() : []).then(a => new Set(a.map(String))).catch(() => new Set());
    return (await partList).size > 0;
  }
  const hasPiece = async h => !!(h && partList && (await partList).has(String(h)));
  function dyeMaterial(src, kind, dye) {
    const m = new T.MeshStandardMaterial({ map: src.map, roughness: 0.5, metalness: 0.15, vertexColors: kind === 'vertex' });
    if (kind === 'map') { m.emissiveMap = src.emissiveMap; m.emissive = new T.Color(0, 0, 0); }
    m.userData.dye = dye;
    m.onBeforeCompile = sh => {
      sh.uniforms.dyeCol = { value: dye.cols };
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform vec3 dyeCol[6];')
        .replace('#include <color_fragment>', kind === 'map' ? `{
          vec3 d = texture2D(emissiveMap, vEmissiveMapUv).rgb;   // dyemap: black / red / yellow / green / cyan / blue
          vec3 P[6]; P[0] = vec3(0.); P[1] = vec3(1.,0.,0.); P[2] = vec3(1.,1.,0.); P[3] = vec3(0.,1.,0.); P[4] = vec3(0.,1.,1.); P[5] = vec3(0.,0.,1.);
          vec3 c = vec3(0.); float ws = 0.;
          for (int i = 0; i < 6; i++) { vec3 e = d - P[i]; float w = exp(-dot(e, e) / 0.08); c += w * dyeCol[i]; ws += w; }
          diffuseColor.rgb *= c / max(ws, 1e-4);
        }` : `{
          int r = int(floor(vColor.r * 3. + .5)), g = int(floor(vColor.g * 3. + .5));
          int k = r > 0 ? r - 1 : (g > 0 ? 2 + g : 0);
          vec3 c = dyeCol[0]; for (int i = 1; i < 6; i++) if (i == k) c = dyeCol[i];
          diffuseColor.rgb *= c;
        }`);
    };
    return m;
  }
  const dyeOf = pal => ({ cols: DYE_SLOTS.map(k => new T.Color(pal[k] || '#808080')) });   // sRGB hex → linear
  async function attachPiece(st, slot, hash) {
    const old = st.pieces[slot], cur = st.pieces[slot] = { hash, meshes: [] };
    old?.meshes.forEach(m => m.removeFromParent());
    if (hash && !(await hasPiece(hash))) hash = st.fallback?.[slot];   // no 3D model for this piece → the class's stand-in
    if (!hash || !(await hasPiece(hash))) return;
    const g = await loadURL(`${ARMOR_DIR}parts/${hash}.glb`).catch(() => null);
    if (!g || st.pieces[slot] !== cur) return;   // swapped again while loading
    const meshes = [];
    g.scene.traverse(o => { if (o.isSkinnedMesh) meshes.push(o); });
    for (const src of meshes) {
      const m = src.clone();
      const bones = src.skeleton.bones.map(b => st.bones[b.name] || st.bones[st.rootBone]);
      m.bind(new T.Skeleton(bones, src.skeleton.boneInverses), src.bindMatrix);
      m.material = dyeMaterial(src.material, src.material.userData?.d2_dye || (src.geometry.attributes.color ? 'vertex' : 'map'), st.dye);
      m.frustumCulled = false;
      st.model.add(m); cur.meshes.push(m);
    }
  }
  // cls 0 titan / 1 hunter / 2 warlock; pieces { head, arms, chest, legs, cls } item hashes; pal { armor: '#rrggbb', ... };
  // fallback: a piece per slot to show when an equipped piece has no 3D model
  async function createGuardian(cls, pieces, pal, fallback) {
    if (!(await armorReady())) return null;
    const rig = await loadURL(`${ARMOR_DIR}rig_${cls}.glb`).catch(() => null);
    if (!rig) return null;
    const model = SkeletonUtils.clone(rig.scene);
    model.traverse(o => { if (o.isMesh) o.frustumCulled = false; });
    const g = { model, bones: {}, dye: dyeOf(pal), pieces: {}, fallback };
    model.traverse(o => { if (o.isBone) g.bones[o.name] = o; });
    g.rootBone = Object.keys(g.bones)[0];
    await setPieces(g, pieces);                 // armour first, so the camera frames the dressed guardian
    return Object.assign(stage(`guardian_${cls}`, model, rig.animations), g);
  }
  // swap only the slots that changed (and recolour when a palette is given)
  async function setPieces(st, pieces, pal) {
    if (pal) { const d = dyeOf(pal); d.cols.forEach((c, i) => st.dye.cols[i].copy(c)); }
    await Promise.all(Object.entries(pieces || {}).filter(([sl, h]) => st.pieces[sl]?.hash !== h).map(([sl, h]) => attachPiece(st, sl, h)));
    if (st.canvas) draw(st);
  }

  /* ---------- Original weapons (procedural) ----------
   * Every weapon is built here from simple parts (boxes / cylinders) in this game's own style: a shape family per
   * weapon type (item subtype), varied per weapon by a seed (its item hash): lengths, sight, muzzle, magazine, fins,
   * body palette. Accent and glow strips take the element colour; exotics get gold trim and brighter glow.
   * Nothing comes from the game's weapon models. Built in the space of the hand's grip bone (19AB4BEF): barrel +X,
   * up +Y, hand at about x = 0.17, rotated like the rig's stand-in rifle (which is hidden). */
  const GRIP_BONE = '19AB4BEF';
  const BODY_PALETTES = [
    ['#2b2f36', '#5b6270', '#a9b0bb'], ['#3a3328', '#7a6a52', '#cfc3a6'], ['#1f2a2e', '#466069', '#9fc0c8'],
    ['#2e2433', '#5e4a6a', '#c3b2cf'], ['#e4e6ea', '#8d939c', '#3a3f47'], ['#263022', '#55684a', '#b6c7a6'],
    ['#3b2422', '#7a4a42', '#d8b0a6'], ['#14161a', '#3a3e46', '#c9a45a'],
  ];
  function rng(seed) {
    let s = (Number(seed) >>> 0) || 1;
    return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; };
  }
  const FAMILY = {   // item subtype → shape family
    6: 'rifle', 13: 'rifle', 14: 'rifle', 8: 'heavy', 24: 'smg', 17: 'pistol', 9: 'pistol', 7: 'shotgun',
    12: 'sniper', 22: 'linear', 11: 'fusion', 25: 'trace', 10: 'launcher', 23: 'gl', 18: 'sword', 33: 'glaive', 31: 'bow',
  };
  function buildWeapon(spec) {
    const r = rng(spec.seed), pick = a => a[Math.floor(r() * a.length)], between = (a, b) => a + (b - a) * r();
    const fam = FAMILY[spec.is] || 'rifle';
    const pal = pick(BODY_PALETTES), ex = spec.tier >= 6;
    const acc = new T.Color(spec.color || '#d8c48a');
    const mat = {
      body: new T.MeshStandardMaterial({ color: pal[0], metalness: 0.55, roughness: 0.45 }),
      plate: new T.MeshStandardMaterial({ color: pal[1], metalness: 0.4, roughness: 0.5 }),
      trim: new T.MeshStandardMaterial({ color: ex ? '#d9b04a' : pal[2], metalness: ex ? 0.9 : 0.3, roughness: ex ? 0.25 : 0.55 }),
      glow: new T.MeshStandardMaterial({ color: acc, emissive: acc, emissiveIntensity: ex ? 2.2 : 1.2, roughness: 0.3 }),
    };
    const g = new T.Group();
    const box = (m, w, h, d, x, y, z = 0, rz = 0) => { const o = new T.Mesh(new T.BoxGeometry(w, h, d), mat[m]); o.position.set(x, y, z); o.rotation.z = rz; g.add(o); return o; };
    const cyl = (m, rad, len, x, y, z = 0, seg = 10) => { const o = new T.Mesh(new T.CylinderGeometry(rad, rad, len, seg), mat[m]); o.rotation.z = Math.PI / 2; o.position.set(x + len / 2, y, z); g.add(o); return o; };
    const grip = (x = 0.17, ang = 0.25) => box('body', 0.035, 0.11, 0.03, x, -0.035, 0, ang);
    const sight = (x, y) => {
      const k = pick(['dot', 'scope', 'rail', 'holo']);
      if (k === 'scope') { cyl('body', 0.022, between(0.12, 0.2), x, y + 0.035); cyl('glow', 0.016, 0.006, x - 0.004, y + 0.035); }
      else if (k === 'holo') { box('trim', 0.05, 0.04, 0.006, x + 0.03, y + 0.035, 0.012); box('trim', 0.05, 0.04, 0.006, x + 0.03, y + 0.035, -0.012); box('glow', 0.003, 0.01, 0.01, x + 0.03, y + 0.04); }
      else if (k === 'rail') box('trim', between(0.12, 0.22), 0.012, 0.022, x + 0.06, y + 0.012);
      else { box('body', 0.04, 0.03, 0.03, x + 0.02, y + 0.025); box('glow', 0.004, 0.012, 0.012, x + 0.002, y + 0.03); }
    };
    const strip = (x0, len, y, z = 0.026) => { box('glow', len, 0.008, 0.004, x0 + len / 2, y, z); box('glow', len, 0.008, 0.004, x0 + len / 2, y, -z); };
    const muzzle = (x, y, rad) => { const k = pick(['brake', 'flare', 'plain', 'suppressor']);
      if (k === 'suppressor') cyl('body', rad * 1.5, 0.1, x, y); else if (k === 'brake') { cyl('trim', rad * 1.6, 0.03, x, y); cyl('body', rad * 1.3, 0.03, x + 0.035, y); }
      else if (k === 'flare') cyl('trim', rad * 1.4, 0.025, x, y); };
    if (fam === 'rifle' || fam === 'smg' || fam === 'heavy' || fam === 'shotgun' || fam === 'trace') {
      const L = { rifle: between(0.32, 0.42), smg: between(0.2, 0.26), heavy: between(0.42, 0.5), shotgun: between(0.34, 0.4), trace: between(0.34, 0.4) }[fam];
      const H = fam === 'heavy' ? 0.11 : fam === 'smg' ? 0.075 : 0.085;
      box('body', L, H, 0.05, 0.1 + L / 2 - 0.06, 0.1);                               // receiver
      box('plate', L * between(0.4, 0.7), H * 0.5, 0.056, 0.1 + L * 0.35, 0.11);      // side plate
      const bl = fam === 'shotgun' ? between(0.22, 0.3) : fam === 'smg' ? between(0.1, 0.16) : between(0.18, 0.3);
      const bx = 0.04 + L, rad = fam === 'shotgun' ? 0.02 : fam === 'heavy' ? 0.018 : 0.012;
      cyl('body', rad, bl, bx, 0.1);
      if (fam === 'shotgun' && r() < 0.6) cyl('body', rad, bl, bx, 0.135);           // double barrel
      if (fam === 'trace') { cyl('glow', 0.008, bl * 0.9, bx, 0.1, 0.02); box('plate', bl, 0.05, 0.06, bx + bl / 2, 0.1); }
      else box('plate', bl * between(0.5, 0.9), 0.035, 0.045, bx + bl * 0.4, 0.085);  // handguard
      muzzle(bx + bl, 0.1, rad);
      if (fam !== 'smg' || r() < 0.5) { const sl = between(0.12, 0.2); box('plate', sl, 0.06, 0.035, -sl / 2 + 0.05, 0.08, 0, between(-0.12, 0.05)); }   // stock
      const mag = pick(['straight', 'curved', 'drum', 'side']);
      if (fam !== 'trace' && fam !== 'shotgun') {
        if (mag === 'drum') cyl('plate', 0.04, 0.05, 0.2, 0.03).rotation.set(Math.PI / 2, 0, 0);
        else if (mag === 'side') box('plate', 0.06, 0.03, 0.08, 0.24, 0.11, 0.05);
        else box('plate', 0.04, fam === 'heavy' ? 0.07 : 0.1, 0.03, 0.24, 0.03, 0, mag === 'curved' ? 0.3 : 0.05);
      }
      grip(); sight(0.14, 0.1 + H / 2); strip(0.14, L * 0.5, 0.1 + H * 0.15);
    } else if (fam === 'pistol') {
      const L = spec.is === 9 ? between(0.2, 0.26) : between(0.15, 0.19);
      box('body', L, 0.06, 0.04, 0.15 + L / 2 - 0.04, 0.09);
      if (spec.is === 9) { cyl('plate', 0.03, 0.05, 0.14, 0.085).rotation.set(0, 0, Math.PI / 2); }   // cylinder
      cyl('body', 0.011, between(0.05, 0.1), 0.11 + L, 0.1);
      grip(0.17, 0.35); strip(0.14, L * 0.6, 0.105, 0.021); box('trim', L * 0.5, 0.01, 0.042, 0.2, 0.123);
    } else if (fam === 'sniper' || fam === 'linear' || fam === 'fusion') {
      const L = fam === 'fusion' ? between(0.32, 0.4) : between(0.44, 0.52);
      box('body', L, 0.08, 0.05, 0.1 + L / 2 - 0.06, 0.1);
      box('plate', L * 0.6, 0.04, 0.056, 0.1 + L * 0.3, 0.12);
      const bl = fam === 'fusion' ? 0.1 : between(0.25, 0.35), bx = 0.04 + L;
      if (fam === 'sniper') { cyl('body', 0.012, bl, bx, 0.1); muzzle(bx + bl, 0.1, 0.012); }
      else for (let i = 0; i < (fam === 'linear' ? 3 : 4); i++) {    // energy coils / prongs
        const a = i / (fam === 'linear' ? 3 : 4) * Math.PI * 2;
        cyl('trim', 0.008, bl, bx, 0.1 + Math.sin(a) * 0.025, Math.cos(a) * 0.025);
      }
      if (fam !== 'sniper') { cyl('glow', 0.018, 0.02, bx + bl * 0.5, 0.1); strip(0.1, L * 0.7, 0.1, 0.026); }
      box('plate', 0.18, 0.06, 0.035, -0.04, 0.08, 0, -0.05); box('plate', 0.04, 0.08, 0.03, 0.26, 0.04, 0, 0.1);
      grip(); if (fam !== 'fusion' || r() < 0.5) { cyl('body', 0.025, 0.2, 0.1, 0.17); cyl('glow', 0.018, 0.005, 0.098, 0.17); }
    } else if (fam === 'launcher' || fam === 'gl') {
      const L = fam === 'launcher' ? between(0.6, 0.72) : between(0.36, 0.44), rad = fam === 'launcher' ? 0.05 : 0.035;
      cyl('body', rad, L, -0.12, 0.13, 0, 12);
      cyl('trim', rad * 1.15, 0.03, -0.12 + L - 0.03, 0.13); cyl('trim', rad * 1.15, 0.03, -0.12, 0.13);
      if (fam === 'gl') { const d = new T.Mesh(new T.CylinderGeometry(0.05, 0.05, 0.06, 6), mat.plate); d.rotation.z = Math.PI / 2; d.position.set(0.12, 0.1, 0); g.add(d); }
      box('plate', L * 0.4, 0.03, rad * 1.6, 0.15, 0.13 + rad);
      strip(-0.05, L * 0.6, 0.13, rad + 0.002);
      grip(); box('body', 0.035, 0.09, 0.03, 0.32, -0.02); sight(0.05, 0.13 + rad);
    } else if (fam === 'sword' || fam === 'glaive') {
      const bl = fam === 'sword' ? between(0.55, 0.75) : between(0.4, 0.55);
      if (fam === 'glaive') cyl('body', 0.014, 0.5, -0.3, 0.0);                   // shaft
      box('trim', 0.03, 0.12, 0.06, 0.24, 0.0);                                   // guard
      const shape = new T.Shape(), w = between(0.035, 0.06), tip = pick([0.08, 0.14, 0.2]);
      shape.moveTo(0, -w); shape.lineTo(bl - tip, -w * between(0.6, 1)); shape.lineTo(bl, 0); shape.lineTo(bl - tip * 0.6, w); shape.lineTo(0, w * 0.8);
      const blade = new T.Mesh(new T.ExtrudeGeometry(shape, { depth: 0.012, bevelEnabled: true, bevelThickness: 0.004, bevelSize: 0.004, bevelSegments: 1 }), mat.plate);
      blade.position.set(0.25, 0, -0.008); g.add(blade);
      const edge = new T.Mesh(new T.BoxGeometry(bl * 0.8, 0.008, 0.022), mat.glow); edge.position.set(0.25 + bl * 0.42, 0.0, 0); g.add(edge);
      cyl('body', 0.018, 0.12, 0.1, 0.0); cyl('trim', 0.022, 0.02, 0.08, 0.0);     // hilt + pommel
    } else if (fam === 'bow') {
      cyl('body', 0.016, 0.12, 0.11, 0.0).rotation.set(0, 0, 0);                  // riser (vertical)
      const limbLen = between(0.32, 0.4), curve = between(0.05, 0.1);
      for (const sgn of [1, -1]) {
        const pts = [new T.Vector3(0.17, sgn * 0.06, 0), new T.Vector3(0.17 + curve, sgn * (0.06 + limbLen * 0.5), 0), new T.Vector3(0.17 - curve * 0.3, sgn * (0.06 + limbLen), 0)];
        g.add(new T.Mesh(new T.TubeGeometry(new T.CatmullRomCurve3(pts), 8, 0.012, 6), mat.plate));
        const tipM = new T.Mesh(new T.SphereGeometry(0.016, 8, 6), mat.glow); tipM.position.copy(pts[2]); g.add(tipM);
      }
      const str = new T.Mesh(new T.CylinderGeometry(0.002, 0.002, (0.06 + limbLen) * 2, 4), mat.glow); str.position.set(0.17 - curve * 0.3, 0, 0); g.add(str);
    }
    if (ex) { const crest = new T.Mesh(new T.OctahedronGeometry(0.015), mat.trim); crest.position.set(0.2, 0.0, 0.04); g.add(crest); }
    g.traverse(o => { if (o.isMesh) o.frustumCulled = false; });
    return g;
  }
  // spec { is: item subtype, seed: item hash, color: element colour, tier: 5 legendary / 6 exotic } (null = default rifle)
  function setWeapon(st, spec) {
    if (!st?.model) return;
    const key = spec ? `${spec.is}:${spec.seed}:${spec.color}:${spec.tier}` : 'default';
    if (st.weaponKey === key) return;
    st.weaponKey = key;
    st.model.traverse(o => { if (o.isMesh && /^w_/.test(o.material?.name || '')) o.visible = false; });   // the rig's stand-in rifle
    st.weapon?.removeFromParent();
    const bone = st.bones?.[GRIP_BONE] || st.model.getObjectByName(GRIP_BONE);
    if (!bone) return;
    const w = buildWeapon(spec || { is: 6, seed: 7, color: '#d8c48a', tier: 5 });
    w.quaternion.set(0.7071067690849304, 0, 0, 0.7071067690849304);   // same mounting as the stand-in rifle
    bone.add(w);
    st.weapon = w;
    if (st.canvas) draw(st);
  }

  window.Enemy3D = { init, has: k => has(k), create, update, updatePlayer, createGuardian, setPieces, setWeapon };
})();
