/* momo3d.js – der ganze Momo in 3D aus seinen echten Baugruppen (web/momo3d.bin, gebaut mit gen_momo3d.py).
   const m = momo3d(element, {bereit, fehler});  m.lage(vorn, links) in Grad;  m.foto(vorn, links, breite, hoehe, 'vorn'|'seite') → Bild-Adresse.
   Braucht three.js r134 (web/three.min.js). Zeichnet nur, wenn sich etwas bewegt. */
window.momo3d = function (halter, an) {
  const T = window.THREE, GRAD = Math.PI / 180, ruhig = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let r; try { r = new T.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true }); } catch (e) { an.fehler(); return null; }
  r.setPixelRatio(Math.min(2, devicePixelRatio || 1)); r.outputEncoding = T.sRGBEncoding; r.toneMapping = T.ACESFilmicToneMapping; r.toneMappingExposure = 1.02;
  r.shadowMap.enabled = true; r.shadowMap.type = T.PCFSoftShadowMap; r.domElement.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;display:block';
  r.domElement.setAttribute('role', 'img'); r.domElement.setAttribute('aria-label', 'Momo in 3D, geneigt wie der echte');
  const sz = new T.Scene(), kam = new T.PerspectiveCamera(24, 4 / 3, .05, 20), mitte = new T.Vector3(0, .262, -.01);
  sz.add(new T.HemisphereLight(0xffffff, 0x9aa4ae, .75));
  const licht = new T.DirectionalLight(0xfff6ea, 1.9); licht.position.set(.9, 1.7, 1.2); licht.castShadow = true; licht.shadow.mapSize.set(2048, 2048); licht.shadow.radius = 5; licht.shadow.normalBias = .004;
  Object.assign(licht.shadow.camera, { left: -.7, right: .7, top: .8, bottom: -.6, near: .3, far: 4 }); sz.add(licht);
  const kante = new T.DirectionalLight(0x9fe8e4, .7); kante.position.set(-1.2, .8, -1.1); sz.add(kante);
  const boden = new T.Mesh(new T.CircleGeometry(.9, 64), new T.ShadowMaterial({ opacity: .22 })); boden.rotation.x = -Math.PI / 2; boden.receiveShadow = true; sz.add(boden);
  const zeichen = new T.MeshBasicMaterial({ color: 0x12a8a1, transparent: true, opacity: .75, toneMapped: false });
  const ring = new T.Mesh(new T.RingGeometry(.272, .276, 96), zeichen); ring.rotation.x = -Math.PI / 2; ring.position.y = .0008; sz.add(ring);
  const pf = new T.Shape(); pf.moveTo(-.022, 0); pf.lineTo(0, .03); pf.lineTo(.022, 0); pf.closePath();      /* Pfeil am Ring: da ist vorn */
  const pfeil = new T.Mesh(new T.ShapeGeometry(pf), zeichen); pfeil.rotation.x = Math.PI / 2; pfeil.position.set(0, .001, .285); pfeil.material.side = T.DoubleSide; sz.add(pfeil);
  const dreh = new T.Group(), g = new T.Group(); dreh.add(g); sz.add(dreh); dreh.rotation.order = 'XZY';
  const mass = { hoch: .2 }, ziel = [0, 0], ist = [0, 0]; let probe = [], da = false, plan = false;
  const stellen = (v, l) => { dreh.rotation.set(v * GRAD, 0, -l * GRAD); dreh.position.y = 0; dreh.updateMatrix(); let tief = 9; const p = new T.Vector3();      /* steht auf dem Boden, egal wie er gekippt ist */
    for (const q of probe) tief = Math.min(tief, p.copy(q).applyMatrix4(dreh.matrix).y); dreh.position.y = -tief; };
  const blick = art => { const hoch = .37, w = kam.aspect; const d = Math.max(hoch, .37 / w) / Math.tan(12 * GRAD);
    const ri = art === 'vorn' ? [0, .1, 1] : art === 'seite' ? [1, .1, 0] : [.62, .26, 1], n = Math.hypot(...ri); kam.position.set(...ri.map((x, i) => x / n * d + mitte.getComponent(i))); kam.lookAt(mitte); kam.updateProjectionMatrix(); };
  const groesse = () => { const b = halter.clientWidth, h = halter.clientHeight; if (!b || !h) return; r.setSize(b, h, false); kam.aspect = b / h; blick(); neu(); };
  const bild = () => { plan = false; if (!da) return; const f = ruhig ? 1 : .22; let weiter = false;
    for (const i of [0, 1]) { ist[i] += (ziel[i] - ist[i]) * f; if (Math.abs(ziel[i] - ist[i]) > .02) weiter = true; else ist[i] = ziel[i]; }
    stellen(ist[0], ist[1]); r.render(sz, kam); if (weiter) neu(); };
  const neu = () => { if (!plan) { plan = true; requestAnimationFrame(bild); } };
  const gesicht = s => { const [a, b] = s, c = document.createElement('canvas'); c.width = 1024; c.height = Math.round(1024 * (b[1] - a[1]) / (b[0] - a[0])); const x = c.getContext('2d'), k = c.height / 380, m = c.width / 2;
    x.fillStyle = x.strokeStyle = '#5FE3DF'; x.lineWidth = 10 * k; x.lineCap = 'round';
    const rund = (X, Y, w, h, q) => { x.beginPath(); x.moveTo(X + q, Y); x.arcTo(X + w, Y, X + w, Y + h, q); x.arcTo(X + w, Y + h, X, Y + h, q); x.arcTo(X, Y + h, X, Y, q); x.arcTo(X, Y, X + w, Y, q); x.fill(); };
    rund(m - 208 * k, 72 * k, 156 * k, 176 * k, 50 * k); rund(m + 52 * k, 72 * k, 156 * k, 176 * k, 50 * k); x.beginPath(); x.moveTo(m - 30 * k, 272 * k); x.quadraticCurveTo(m, 302 * k, m + 30 * k, 272 * k); x.stroke();
    const t = new T.CanvasTexture(c); t.encoding = T.sRGBEncoding; t.anisotropy = 8;
    const o = new T.Mesh(new T.PlaneGeometry(b[0] - a[0], b[1] - a[1]), new T.MeshBasicMaterial({ map: t, transparent: true, toneMapped: false })); o.position.set((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, b[2] + .0006); return o; };
  const frage = (document.querySelector('script[src*="momo.js?"]') || { src: '' }).src.split('?')[1];
  fetch('/web/momo3d.bin' + (frage ? '?' + frage : '')).then(a => { if (!a.ok) throw a.status; return a.arrayBuffer(); }).then(b => {
    const n = new DataView(b).getUint32(0, true), k = JSON.parse(new TextDecoder().decode(new Uint8Array(b, 4, n))); let o = 4 + n;
    mass.hoch = k.masse[1][1] * .45;
    for (const t of k.teile) { const geo = new T.BufferGeometry(), roh = new Int16Array(b, o, t.punkte * 3), p = new Float32Array(roh.length); for (let i = 0; i < p.length; i++) p[i] = roh[i] / k.skala;
      o += Math.ceil(t.punkte * 6 / 4) * 4; geo.setAttribute('position', new T.BufferAttribute(p, 3));
      geo.setAttribute('normal', new T.InterleavedBufferAttribute(new T.InterleavedBuffer(new Int8Array(b, o, t.punkte * 4), 4), 3, 0, true)); o += t.punkte * 4;
      geo.setIndex(new T.BufferAttribute(new Uint32Array(b, o, t.dreiecke * 3), 1)); o += t.dreiecke * 12;
      const f = new T.Color(...t.farbe).convertSRGBToLinear(), metall = Math.abs(t.farbe[0] - .706) < .01, dunkel = Math.max(...t.farbe) < .2;
      const s = new T.Mesh(geo, new T.MeshStandardMaterial({ color: f, roughness: metall ? .35 : dunkel ? .5 : .68, metalness: metall ? .5 : 0 })); s.castShadow = s.receiveShadow = true; g.add(s);
      for (let i = 0; i < p.length; i += 3 * 37) probe.push(new T.Vector3(p[i], p[i + 1] - mass.hoch, p[i + 2])); }
    g.add(gesicht(k.schirm)); g.position.y = -mass.hoch; da = true; halter.appendChild(r.domElement); groesse(); bild(); an.bereit && an.bereit();
  }).catch(e => { console.warn('momo3d:', e); an.fehler && an.fehler(); });
  window.ResizeObserver ? new ResizeObserver(groesse).observe(halter) : addEventListener('resize', groesse);
  return { lage(v, l) { if (v === ziel[0] && l === ziel[1]) return; ziel[0] = v; ziel[1] = l; neu(); },
    foto(v, l, b, h, art) { if (!da) return ''; r.setSize(b, h, false); kam.aspect = b / h; blick(art); stellen(v, l); ring.visible = pfeil.visible = false; r.render(sz, kam); const u = r.domElement.toDataURL('image/png');
      ring.visible = pfeil.visible = true; groesse(); stellen(ist[0], ist[1]); r.render(sz, kam); return u; } };
};
