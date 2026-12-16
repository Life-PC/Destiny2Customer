// Removes the stand-in rifle (materials named w_*) from a guardian rig glb and repacks the binary chunk,
// so only the skeleton, gloves and animation clips remain. The game mounts its own procedural weapons instead.
// usage: node strip_rig_weapon.js in.glb out.glb
const fs = require('fs');
const [, , IN, OUT] = process.argv;
const b = fs.readFileSync(IN);
const jl = b.readUInt32LE(12);
const j = JSON.parse(b.slice(20, 20 + jl).toString('utf8'));
const binStart = 20 + jl + 8, bin = b.slice(binStart, binStart + b.readUInt32LE(20 + jl));

const isWeapon = m => /^w_/.test(j.materials[m]?.name || '');
// 1. meshes that only use weapon materials go; nodes keep their transforms but lose the mesh
const keepMesh = j.meshes.map(m => !m.primitives.every(p => p.material != null && isWeapon(p.material)));
for (const n of j.nodes) if (n.mesh != null && !keepMesh[n.mesh]) { delete n.mesh; n.name = 'weapon_mount'; }

// reindex helper: keep[i] → new index (or -1)
const remap = keep => { let k = 0; return keep.map(x => (x ? k++ : -1)); };
const meshMap = remap(keepMesh);
j.meshes = j.meshes.filter((_, i) => keepMesh[i]);
for (const n of j.nodes) if (n.mesh != null) n.mesh = meshMap[n.mesh];

// 2. materials / textures / images / samplers still in use
const usedMat = new Set(); j.meshes.forEach(m => m.primitives.forEach(p => p.material != null && usedMat.add(p.material)));
const matMap = remap(j.materials.map((_, i) => usedMat.has(i)));
j.materials = j.materials.filter((_, i) => usedMat.has(i));
j.meshes.forEach(m => m.primitives.forEach(p => { if (p.material != null) p.material = matMap[p.material]; }));
const texRefs = [];
const walk = o => { if (o && typeof o === 'object') for (const [k, v] of Object.entries(o)) { if (/Texture$/.test(k) && v && typeof v.index === 'number') texRefs.push(v); else walk(v); } };
j.materials.forEach(walk);
const usedTex = new Set(texRefs.map(r => r.index));
const texMap = remap((j.textures || []).map((_, i) => usedTex.has(i)));
j.textures = (j.textures || []).filter((_, i) => usedTex.has(i));
texRefs.forEach(r => { r.index = texMap[r.index]; });
const usedImg = new Set(j.textures.map(t => t.source)), usedSmp = new Set(j.textures.map(t => t.sampler).filter(x => x != null));
const imgMap = remap((j.images || []).map((_, i) => usedImg.has(i))), smpMap = remap((j.samplers || []).map((_, i) => usedSmp.has(i)));
j.images = (j.images || []).filter((_, i) => usedImg.has(i));
j.samplers = (j.samplers || []).filter((_, i) => usedSmp.has(i));
j.textures.forEach(t => { t.source = imgMap[t.source]; if (t.sampler != null) t.sampler = smpMap[t.sampler]; });

// 3. accessors still in use (primitives, skins, animations)
const accRefs = [];
const ref = (o, k) => { if (o && o[k] != null) accRefs.push([o, k]); };
j.meshes.forEach(m => m.primitives.forEach(p => { for (const k in p.attributes) ref(p.attributes, k); ref(p, 'indices'); (p.targets || []).forEach(t => { for (const k in t) ref(t, k); }); }));
(j.skins || []).forEach(s => ref(s, 'inverseBindMatrices'));
(j.animations || []).forEach(a => a.samplers.forEach(s => { ref(s, 'input'); ref(s, 'output'); }));
const usedAcc = new Set(accRefs.map(([o, k]) => o[k]));
const accMap = remap(j.accessors.map((_, i) => usedAcc.has(i)));
j.accessors = j.accessors.filter((_, i) => usedAcc.has(i));
accRefs.forEach(([o, k]) => { o[k] = accMap[o[k]]; });

// 4. buffer views still in use → new packed binary chunk
const usedBV = new Set([...j.accessors.map(a => a.bufferView), ...j.images.map(im => im.bufferView)].filter(x => x != null));
const bvMap = remap(j.bufferViews.map((_, i) => usedBV.has(i)));
const parts = []; let off = 0;
j.bufferViews = j.bufferViews.filter((_, i) => usedBV.has(i)).map(bv => {
  const data = bin.slice(bv.byteOffset || 0, (bv.byteOffset || 0) + bv.byteLength);
  const pad = (4 - (off % 4)) % 4; if (pad) { parts.push(Buffer.alloc(pad)); off += pad; }
  const nb = { ...bv, buffer: 0, byteOffset: off }; parts.push(data); off += data.length; return nb;
});
j.accessors.forEach(a => { if (a.bufferView != null) a.bufferView = bvMap[a.bufferView]; });
j.images.forEach(im => { if (im.bufferView != null) im.bufferView = bvMap[im.bufferView]; });
let newBin = Buffer.concat(parts); const binPad = (4 - (newBin.length % 4)) % 4; newBin = Buffer.concat([newBin, Buffer.alloc(binPad)]);
j.buffers = [{ byteLength: newBin.length }];
for (const k of ['textures', 'images', 'samplers']) if (!j[k].length) delete j[k];

let js = Buffer.from(JSON.stringify(j), 'utf8'); js = Buffer.concat([js, Buffer.alloc((4 - (js.length % 4)) % 4, 0x20)]);
const head = Buffer.alloc(12); head.write('glTF', 0); head.writeUInt32LE(2, 4); head.writeUInt32LE(12 + 8 + js.length + 8 + newBin.length, 8);
const ch = (len, type) => { const c = Buffer.alloc(8); c.writeUInt32LE(len, 0); c.write(type, 4); return c; };
fs.writeFileSync(OUT, Buffer.concat([head, ch(js.length, 'JSON'), js, ch(newBin.length, 'BIN\0'), newBin]));
console.log(IN, '→', OUT, b.length, '→', fs.statSync(OUT).size, 'bytes; meshes', j.meshes.length, 'materials', j.materials.map(m => m.name).join(','));
