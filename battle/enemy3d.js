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

  window.Enemy3D = { init, has: k => has(k), create, update, updatePlayer, createGuardian, setPieces };
})();
