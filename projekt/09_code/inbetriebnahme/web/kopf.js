/* kopf.js – Momos Kopf als lebendiges 3D-Modell für die Live-Ansicht und die Anmeldeseite.
   Weißes Gehäuse, schwarze Gesichtsblende, zwei Antennen (wie Kopf v5). Er schaut dem Mauszeiger nach, blinzelt, bewegt den
   Mund beim Sprechen und die Antennen je nach Zustand. Zeichnet sofort eine flache Fassung und ersetzt sie durch das
   3D-Modell, sobald /web/three.min.js geladen ist (three.js r134, liegt lokal). Ohne WebGL bleibt die flache Fassung.
   Aufruf:  const k = momoKopf(element);  k.zustand('spricht');  k.schlag('antwort');  k.schau(.9, .2);
   Zustände: hört zu | denkt | spricht | schläft | tanzt | sucht (alles andere: ruhig). */
window.momoKopf = function (halter) {
  const ruhig = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const k = { ziel: [.45, .08], ant: [0, 0], antZiel: [0, 0], tanz: 0, spricht: 0, schlaf: 0, denkt: 0, zucken: 0,
    zustand(z) { z = (z || '').toLowerCase();
      k.spricht = z.indexOf('spricht') >= 0 ? 1 : 0; k.schlaf = /schl[aä]f/.test(z) ? 1 : 0; k.tanz = z.indexOf('tanz') >= 0 ? 1 : 0; k.denkt = /denkt|sucht|schl[aä]gt nach/.test(z) ? 1 : 0;
      k.antZiel = k.schlaf ? [.5, -.5] : k.denkt ? [-.2, .08] : z.indexOf('hört') >= 0 ? [.16, -.16] : z.indexOf('müde') >= 0 ? [.3, -.3] : [0, 0]; if (k.neu) k.neu(); },
    schlag() { k.zucken = performance.now(); if (k.neu) k.neu(); },
    /* schau(x, y): Blick festhalten (−1 … 1), z. B. wegsehen beim Passwort; schau() gibt ihn wieder frei */
    schau(x, y) { k.fest = x != null; if (k.fest) k.ziel = [x, y || 0]; if (k.neu) k.neu(); } };
  halter.style.position = halter.style.position || 'relative';
  const leinwand = () => { const c = document.createElement('canvas'); c.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;display:block'; c.setAttribute('role', 'img'); c.setAttribute('aria-label', 'Momos Kopf'); return c; };

  /* flache Fassung: sofort da, bleibt ohne WebGL */
  const flach = leinwand(); flach.width = 520; flach.height = 540; flach.style.objectFit = 'contain'; halter.appendChild(flach);
  (function () { const x = flach.getContext('2d'); if (!x) return;
    const ru = (X, Y, W, H, A) => { x.beginPath(); x.moveTo(X + A, Y); x.arcTo(X + W, Y, X + W, Y + H, A); x.arcTo(X + W, Y + H, X, Y + H, A); x.arcTo(X, Y + H, X, Y, A); x.arcTo(X, Y, X + W, Y, A); x.fill(); };
    x.strokeStyle = x.fillStyle = '#efede6'; x.lineWidth = 7; [[190, 150, 170, 40], [330, 150, 350, 40]].forEach(([a1, b1, a2, b2]) => { x.beginPath(); x.moveTo(a1, b1); x.lineTo(a2, b2); x.stroke(); x.beginPath(); x.arc(a2, b2, 15, 0, 7); x.fill(); });
    ru(90, 150, 340, 300, 44); x.fillStyle = '#030405'; ru(118, 180, 284, 236, 30); x.fillStyle = '#5FE3DF'; ru(165, 240, 70, 80, 24); ru(285, 240, 70, 80, 24); })();

  const bauen = () => { const T = window.THREE; if (!T) return; const c = leinwand(); let r;
    try { r = new T.WebGLRenderer({ canvas: c, antialias: true, alpha: true }); } catch (e) { return; }
    r.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    const sz = new T.Scene(), cam = new T.PerspectiveCamera(30, 1, .1, 50);
    sz.add(new T.HemisphereLight(0xffffff, 0x20262c, .95)); const d = new T.DirectionalLight(0xffffff, .9); d.position.set(3, 5, 6); sz.add(d);
    const schein = new T.PointLight(0x5fe3df, .8, 7); schein.position.set(0, -.6, 3); sz.add(schein);
    const g = new T.Group(); g.position.y = -.42; sz.add(g);
    const eck = (w, h, a) => { const s = new T.Shape(), x = -w / 2, y = -h / 2; s.moveTo(x + a, y); s.lineTo(x + w - a, y); s.quadraticCurveTo(x + w, y, x + w, y + a); s.lineTo(x + w, y + h - a); s.quadraticCurveTo(x + w, y + h, x + w - a, y + h); s.lineTo(x + a, y + h); s.quadraticCurveTo(x, y + h, x, y + h - a); s.lineTo(x, y + a); s.quadraticCurveTo(x, y, x + a, y); return s; };
    const D = 1.5, B = .15, haut = new T.MeshStandardMaterial({ color: 0xefede6, roughness: .6 });
    const geo = new T.ExtrudeGeometry(eck(2.06 - 2 * B, 1.76 - 2 * B, .2), { depth: D, bevelEnabled: true, bevelSize: B, bevelThickness: B, bevelSegments: 10, curveSegments: 18 }); geo.translate(0, 0, -D / 2);
    g.add(new T.Mesh(geo, haut));
    const vorn = D / 2 + B;
    const visier = new T.Mesh(new T.ShapeGeometry(eck(1.7, 1.34, .17), 18), new T.MeshStandardMaterial({ color: 0x030405, roughness: .42, metalness: .25 })); visier.position.z = vorn + .004; g.add(visier);
    [-.16, .16].forEach(x => { const l = new T.Mesh(new T.CircleGeometry(.035, 20), new T.MeshStandardMaterial({ color: 0x1b2026, roughness: .3 })); l.position.set(x, .54, vorn + .008); g.add(l); });
    const fc = document.createElement('canvas'); fc.width = 640; fc.height = 380; const fx = fc.getContext('2d'), tex = new T.CanvasTexture(fc);
    const gesicht = new T.Mesh(new T.PlaneGeometry(1.5, .89), new T.MeshBasicMaterial({ map: tex, transparent: true })); gesicht.position.set(0, -.1, vorn + .012); g.add(gesicht);
    const ant = [-1, 1].map(s => { const a = new T.Group(); a.position.set(s * .44, .86, -.15);
      const st = new T.Mesh(new T.CylinderGeometry(.022, .026, .78, 12), haut); st.position.y = .39; const ku = new T.Mesh(new T.SphereGeometry(.09, 24, 18), haut); ku.position.y = .82; a.add(st, ku); g.add(a); return a; });
    const rund = (x, y, w, h, a) => { a = Math.min(a, w / 2, h / 2); fx.beginPath(); fx.moveTo(x + a, y); fx.arcTo(x + w, y, x + w, y + h, a); fx.arcTo(x + w, y + h, x, y + h, a); fx.arcTo(x, y + h, x, y, a); fx.arcTo(x, y, x + w, y, a); fx.fill(); };
    let blick = [0, 0], dreh = [-.2, 0], antV = [0, 0], t0 = performance.now(), an = true, laeuft = false;
    const malen = t => { fx.clearRect(0, 0, 640, 380); fx.fillStyle = '#5FE3DF'; fx.strokeStyle = '#5FE3DF'; fx.lineWidth = 10; fx.lineCap = 'round';
      const z = (t % 4200) / 4200, zu = k.schlaf ? .05 : z > .93 ? Math.max(.05, Math.abs((z - .965) / .035)) : 1;
      const dx = blick[0] * 26, dy = blick[1] * 16 - (k.denkt ? 14 : 0), h = 176 * zu;
      rund(112 + dx, 62 + dy + (176 - h) / 2, 156, h, 50); rund(372 + dx, 62 + dy + (176 - h) / 2, 156, h, 50);
      if (k.spricht) { const o = 10 + 22 * Math.abs(Math.sin(t / 95)); rund(290 + dx * .5, 268 + dy * .5, 60, o, 16); }
      else if (!k.schlaf) { fx.beginPath(); fx.moveTo(290 + dx * .5, 262 + dy * .5); fx.quadraticCurveTo(320 + dx * .5, 292 + dy * .5, 350 + dx * .5, 262 + dy * .5); fx.stroke(); }
      tex.needsUpdate = true; };
    /* Kamera so weit weg, dass der ganze Kopf im Feld bleibt: Antennenspitzen oben (y 1,35), Unterkante unten (y −1,30),
       dazu Nicken, Wippen und die Drehung zum Mauszeiger (halbe Breite bis 1,4). Vorher stand die Kamera fest; neigte er
       sich nach unten, schnitt der Rand des Feldes ihn ab. */
    const HOCH = 1.62, BREIT = 1.5, MITTE = .02, TAN = Math.tan(15 * Math.PI / 180);
    const mass = () => { const w = halter.clientWidth, h = halter.clientHeight; if (!w || !h) return false;
      if (c.width !== Math.round(w * r.getPixelRatio()) || c.height !== Math.round(h * r.getPixelRatio())) { r.setSize(w, h, false); cam.aspect = w / h;
        cam.position.set(0, MITTE, Math.max(HOCH / TAN, BREIT / (TAN * cam.aspect)) + .9); cam.lookAt(0, MITTE, 0); cam.updateProjectionMatrix(); } return true; };
    const bild = t => { laeuft = false; if (!mass()) return;
      blick[0] += (k.ziel[0] - blick[0]) * .3; blick[1] += (k.ziel[1] - blick[1]) * .3;
      dreh[0] += (k.ziel[0] * .36 - .2 - dreh[0]) * .17; dreh[1] += (k.ziel[1] * .16 + (k.schlaf ? .14 : 0) - dreh[1]) * .17;
      g.rotation.y = dreh[0]; g.rotation.x = dreh[1] + .04; g.position.y = -.42 + Math.sin(t / 1400) * .03;
      const zuck = t - k.zucken < 500 ? Math.sin((t - k.zucken) / 40) * .18 * (1 - (t - k.zucken) / 500) : 0;
      for (let i = 0; i < 2; i++) { const s = i ? 1 : -1, ziel = k.antZiel[i] + (k.tanz ? Math.sin(t / 150 + i * Math.PI) * .38 : 0) + (k.spricht ? Math.sin(t / 110 + i) * .06 : 0) + zuck * s;
        antV[i] = (antV[i] + (ziel - k.ant[i]) * .09) * .82; k.ant[i] += antV[i]; ant[i].rotation.z = -s * .12 + k.ant[i]; ant[i].rotation.x = -.1; }
      malen(t - t0); r.render(sz, cam); if (!ruhig && an) weiter(); };
    const weiter = () => { if (!laeuft) { laeuft = true; requestAnimationFrame(bild); } };
    k.neu = weiter;
    addEventListener('pointermove', e => { if (k.fest) return; const b = halter.getBoundingClientRect(); k.ziel = [Math.max(-1, Math.min(1, (e.clientX - b.left - b.width / 2) / 520)), Math.max(-1, Math.min(1, (e.clientY - b.top - b.height / 2) / 420))]; if (ruhig) weiter(); }, { passive: true });
    addEventListener('resize', weiter);
    if (window.ResizeObserver) new ResizeObserver(weiter).observe(halter);        /* Feld ändert seine Größe auch ohne Fenster-Änderung */
    document.addEventListener('visibilitychange', () => { an = !document.hidden; if (an) weiter(); });
    halter.appendChild(c); mass(); bild(performance.now()); flach.remove();
    if (!ruhig && window.gsap) gsap.from(g.scale, { x: .6, y: .6, z: .6, duration: 1.1, ease: 'elastic.out(1,.55)' });
  };
  if (window.THREE) bauen();
  else { const s = document.createElement('script'); const ich = (document.querySelector('script[src*="kopf.js"]') || {}).src || ''; s.src = '/web/three.min.js' + (ich.indexOf('?') > 0 ? ich.slice(ich.indexOf('?')) : ''); s.onload = bauen; document.head.appendChild(s); }
  return k;
};
