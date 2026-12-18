/* szene3d.js – Momo in 3D (three.js r134 aus dem Dashboard, /web/three.min.js).
   Ein einziges 3D-Fenster für alle Seiten: es wird beim Seitenwechsel in den Platzhalter der Seite gehängt.
   Netze kommen aus dem übersetzten MuJoCo-Modell (/api/netz/<i>), Lagen der Körper 30-mal je Sekunde über /api/strom.
   Koordinaten wie MuJoCo: z nach oben, Momo schaut in +x.
   - Gesicht: eine Fläche vor dem Display am Kopf, gezeichnet wie im Dashboard (kopf.js), mit Ausdrücken je Geste.
   - Raum: leer · Zimmer · Halle · Draußen. Nur das Bild; die Physik ist in allen Räumen gleich (ebener Boden).
   - Gegenstände (Welt) lassen sich anklicken und mit der Maus verschieben (waagerecht) oder drehen. */
(function () {
  const T = window.THREE;
  const ruhig = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const lin = h => new T.Color(h).convertSRGBToLinear();

  /* ---------- Texturen aus dem Zeichenbrett (keine Bilddateien) ---------- */
  function textur(b, h, malen, wdh) {
    const c = document.createElement('canvas'); c.width = b; c.height = h;
    malen(c.getContext('2d'), b, h);
    const t = new T.CanvasTexture(c);
    t.encoding = T.sRGBEncoding; t.anisotropy = 8;
    if (wdh) { t.wrapS = t.wrapT = T.RepeatWrapping; t.repeat.set(wdh[0], wdh[1]); }
    return t;
  }
  const zufall = s => () => (s = (s * 16807) % 2147483647) / 2147483647;

  const TEX = {
    holzboden: () => textur(512, 512, (x, b, h) => {
      const z = zufall(7); x.fillStyle = '#b98d5c'; x.fillRect(0, 0, b, h);
      for (let i = 0; i < 8; i++) {
        const y = i * 64, versatz = (i % 2) * 128 + z() * 60;
        for (let k = -1; k < 3; k++) {
          const t = 150 + z() * 50; x.fillStyle = `rgb(${t + 28},${t - 12},${t - 62})`;
          x.fillRect(k * 256 + versatz, y, 254, 62);
          x.strokeStyle = 'rgba(70,40,15,.10)'; x.lineWidth = 1;
          for (let m = 0; m < 5; m++) { const yy = y + 8 + z() * 46; x.beginPath(); x.moveTo(k * 256 + versatz, yy); x.bezierCurveTo(k * 256 + versatz + 80, yy + z() * 6 - 3, k * 256 + versatz + 170, yy + z() * 6 - 3, k * 256 + versatz + 254, yy); x.stroke(); }
        }
        x.fillStyle = 'rgba(40,22,8,.35)'; x.fillRect(0, y + 62, b, 2);
      }
    }, [5, 5]),
    beton: () => textur(512, 512, (x, b, h) => {
      const z = zufall(3); x.fillStyle = '#9aa0a8'; x.fillRect(0, 0, b, h);
      for (let i = 0; i < 2600; i++) { const t = 130 + z() * 60; x.fillStyle = `rgba(${t},${t + 3},${t + 8},.22)`; x.fillRect(z() * b, z() * h, 1 + z() * 3, 1 + z() * 3); }
      x.strokeStyle = 'rgba(40,45,52,.5)'; x.lineWidth = 3; x.strokeRect(0, 0, b, h);
    }, [3, 3]),
    wiese: () => textur(512, 512, (x, b, h) => {
      const z = zufall(11); x.fillStyle = '#5fa052'; x.fillRect(0, 0, b, h);
      for (let i = 0; i < 5200; i++) { const g = 120 + z() * 80; x.strokeStyle = `rgba(${g - 70},${g + 20},${g - 80},.55)`; x.lineWidth = 1; const px = z() * b, py = z() * h; x.beginPath(); x.moveTo(px, py); x.lineTo(px + z() * 4 - 2, py - 3 - z() * 6); x.stroke(); }
    }, [6, 6]),
    kiste: () => textur(256, 256, (x, b, h) => {
      const z = zufall(5); x.fillStyle = '#c69a5e'; x.fillRect(0, 0, b, h);
      for (let i = 0; i < 4; i++) { const t = z() * 24; x.fillStyle = `rgb(${190 + t},${146 + t},${86 + t})`; x.fillRect(22, 22 + i * 53, b - 44, 51); }
      x.strokeStyle = 'rgba(80,48,18,.18)'; for (let i = 0; i < 26; i++) { const y = 24 + z() * 208; x.beginPath(); x.moveTo(22, y); x.lineTo(b - 22, y + z() * 4 - 2); x.stroke(); }
      x.fillStyle = '#a97a41'; x.fillRect(0, 0, b, 22); x.fillRect(0, h - 22, b, 22); x.fillRect(0, 0, 22, h); x.fillRect(b - 22, 0, 22, h);
      x.save(); x.translate(b / 2, h / 2); x.rotate(Math.atan2(h - 44, b - 44)); x.fillRect(-170, -11, 340, 22); x.restore();
      x.fillStyle = '#6d6f73'; [[11, 11], [b - 11, 11], [11, h - 11], [b - 11, h - 11]].forEach(p => { x.beginPath(); x.arc(p[0], p[1], 4, 0, 7); x.fill(); });
    }),
    ball: () => textur(512, 256, (x, b, h) => {
      const f = ['#f2715c', '#fdfdfb', '#5fe3df', '#fdfdfb', '#f2b544', '#fdfdfb'];
      f.forEach((c, i) => { x.fillStyle = c; x.fillRect(i * b / 6, 0, b / 6 + 1, h); });
      x.fillStyle = '#fdfdfb'; x.fillRect(0, 0, b, 16); x.fillRect(0, h - 16, b, 16);
    }),
    streifen: (a, c) => textur(256, 64, (x, b, h) => { x.fillStyle = a; x.fillRect(0, 0, b, h); x.fillStyle = c; for (let i = -1; i < 9; i++) { x.beginPath(); x.moveTo(i * 32, h); x.lineTo(i * 32 + 16, h); x.lineTo(i * 32 + 48, 0); x.lineTo(i * 32 + 32, 0); x.fill(); } }, [4, 1]),
    ringe: () => textur(256, 32, (x, b, h) => { for (let i = 0; i < 8; i++) { x.fillStyle = i % 2 ? '#fdfdfb' : '#e5483a'; x.fillRect(i * 32, 0, 32, h); } }, [1, 1]),
    rampe: () => textur(256, 256, (x, b, h) => {
      x.fillStyle = '#7f8794'; x.fillRect(0, 0, b, h); x.fillStyle = 'rgba(30,34,40,.35)';
      for (let i = 0; i < 8; i++) x.fillRect(0, i * 32 + 12, b, 6);
      x.fillStyle = '#f2b544'; x.fillRect(0, 0, 10, h); x.fillRect(b - 10, 0, 10, h);
    }),
    teppich: () => textur(256, 256, (x, b, h) => {
      x.fillStyle = '#2f7f86'; x.fillRect(0, 0, b, h); x.strokeStyle = '#8fe4e0'; x.lineWidth = 6; x.strokeRect(16, 16, b - 32, h - 32);
      x.strokeStyle = 'rgba(255,255,255,.25)'; x.lineWidth = 2; for (let i = 0; i < 6; i++) { x.beginPath(); x.arc(b / 2, h / 2, 18 + i * 16, 0, 7); x.stroke(); }
    }),
    holz: (grund) => textur(256, 256, (x, b, h) => {
      const z = zufall(19); x.fillStyle = grund || '#a0784f'; x.fillRect(0, 0, b, h);
      for (let i = 0; i < 70; i++) { const y = z() * h, d = 1 + z() * 2; x.strokeStyle = `rgba(60,34,14,${0.06 + z() * 0.12})`; x.lineWidth = d;
        x.beginPath(); x.moveTo(0, y); x.bezierCurveTo(b * .3, y + z() * 10 - 5, b * .7, y + z() * 10 - 5, b, y + z() * 6 - 3); x.stroke(); }
      for (let i = 0; i < 3; i++) { x.strokeStyle = 'rgba(70,40,15,.25)'; x.lineWidth = 1.5; const cx = z() * b, cy = z() * h; x.beginPath(); x.ellipse(cx, cy, 10 + z() * 8, 4 + z() * 3, 0, 0, 7); x.stroke(); }
    }),
    perser: (grund) => textur(512, 342, (x, b, h) => {
      const z = zufall(23); x.fillStyle = grund || '#8c3b3b'; x.fillRect(0, 0, b, h);
      x.strokeStyle = '#e9d8b4'; x.lineWidth = 10; x.strokeRect(14, 14, b - 28, h - 28);
      x.strokeStyle = '#26324f'; x.lineWidth = 16; x.strokeRect(34, 34, b - 68, h - 68);
      x.fillStyle = '#26324f'; x.beginPath(); x.ellipse(b / 2, h / 2, 110, 70, 0, 0, 7); x.fill();
      x.fillStyle = '#e9d8b4'; x.beginPath(); x.ellipse(b / 2, h / 2, 70, 42, 0, 0, 7); x.fill();
      x.fillStyle = grund || '#8c3b3b'; x.beginPath(); x.ellipse(b / 2, h / 2, 40, 22, 0, 0, 7); x.fill();
      for (let i = 0; i < 9000; i++) { const t = z(); x.fillStyle = `rgba(${t > .5 ? 255 : 0},${t > .5 ? 240 : 0},${t > .5 ? 220 : 0},.05)`; x.fillRect(z() * b, z() * h, 2, 2); }
      x.fillStyle = '#e9d8b4'; for (let i = 0; i < b; i += 8) { x.fillRect(i, 0, 3, 6); x.fillRect(i, h - 6, 3, 6); }
    }),
    stoff: (grund) => textur(256, 256, (x, b, h) => {
      const z = zufall(29); x.fillStyle = grund || '#5b7db1'; x.fillRect(0, 0, b, h);
      for (let i = 0; i < b; i += 4) { x.fillStyle = `rgba(255,255,255,${0.03 + z() * 0.04})`; x.fillRect(i, 0, 2, h); x.fillStyle = `rgba(0,0,0,${0.03 + z() * 0.04})`; x.fillRect(0, i, b, 2); }
      x.strokeStyle = 'rgba(0,0,0,.25)'; x.lineWidth = 3; x.beginPath(); x.moveTo(b / 2, 0); x.lineTo(b / 2, h); x.moveTo(0, h / 2); x.lineTo(b, h / 2); x.stroke();
    }),
    schrank: (grund) => textur(256, 512, (x, b, h) => {
      x.fillStyle = grund || '#e8e2d6'; x.fillRect(0, 0, b, h);
      x.strokeStyle = 'rgba(60,50,40,.35)'; x.lineWidth = 3; x.strokeRect(8, 8, b / 2 - 10, h * .62); x.strokeRect(b / 2 + 2, 8, b / 2 - 10, h * .62);
      x.strokeRect(8, h * .62 + 18, b - 16, h * .16); x.strokeRect(8, h * .78 + 26, b - 16, h * .16);
      x.fillStyle = '#9aa0a6'; x.fillRect(b / 2 - 16, h * .3, 6, 46); x.fillRect(b / 2 + 10, h * .3, 6, 46); x.fillRect(b / 2 - 24, h * .7, 48, 6); x.fillRect(b / 2 - 24, h * .87, 48, 6);
    }),
    wand: (grund) => textur(512, 256, (x, b, h) => {
      const z = zufall(31); x.fillStyle = grund || '#efe6d8'; x.fillRect(0, 0, b, h);
      for (let i = 0; i < 6000; i++) { const t = z() > .5 ? 255 : 0; x.fillStyle = `rgba(${t},${t},${t},.035)`; x.fillRect(z() * b, z() * h, 2, 2); }
      x.fillStyle = '#fbf8f2'; x.fillRect(0, h - 22, b, 22); x.fillStyle = 'rgba(0,0,0,.12)'; x.fillRect(0, h - 23, b, 2);
    }),
    auto: (grund) => textur(256, 128, (x, b, h) => {
      x.fillStyle = grund || '#e5483a'; x.fillRect(0, 0, b, h);
      x.fillStyle = '#bfe3f2'; x.fillRect(b * .3, 10, b * .4, h * .35); x.fillStyle = '#fdfdfb'; x.font = '700 40px sans-serif'; x.fillText('7', b * .44, h * .85);
    }),
    klotz: (grund, zeichen) => textur(128, 128, (x, b, h) => {
      x.fillStyle = grund || '#f2b544'; x.fillRect(0, 0, b, h); x.strokeStyle = 'rgba(0,0,0,.18)'; x.lineWidth = 8; x.strokeRect(4, 4, b - 8, h - 8);
      x.fillStyle = '#22252a'; x.font = '800 78px sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(zeichen || 'M', b / 2, h / 2 + 4);
    }),
    himmel: (oben, unten) => textur(8, 256, (x, b, h) => { const g = x.createLinearGradient(0, 0, 0, h); g.addColorStop(0, oben); g.addColorStop(1, unten); x.fillStyle = g; x.fillRect(0, 0, b, h); }),
  };

  /* ---------- Spiegel und Glas: ebene Spiegelung (nach three.js examples/js/objects/Reflector.js, MIT) ----------
     Momo sieht sich darin selbst – auch im Bild seiner Kopfkamera („Momos Augen“), daran soll er Spiegel und Glas erkennen.
     staerke 1 = Spiegel, klein = Glas (durchsichtig, schwache Spiegelung). Fläche: Ebene in x/y, Normale +z (lokal). */
  class Spiegel extends T.Mesh {
    constructor(geo, staerke, farbe) {
      const rt = new T.WebGLRenderTarget(1024, 1024, { minFilter: T.LinearFilter, magFilter: T.LinearFilter });
      const mat = new T.ShaderMaterial({
        transparent: staerke < 1, depthWrite: staerke >= 1, side: T.FrontSide,
        uniforms: { tDiffuse: { value: rt.texture }, textureMatrix: { value: new T.Matrix4() }, farbe: { value: new T.Color(farbe || 0xffffff) }, staerke: { value: staerke } },
        vertexShader: 'uniform mat4 textureMatrix; varying vec4 vUv; void main() { vUv = textureMatrix * vec4(position, 1.0); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
        fragmentShader: 'uniform sampler2D tDiffuse; uniform vec3 farbe; uniform float staerke; varying vec4 vUv; void main() { vec4 b = texture2DProj(tDiffuse, vUv); gl_FragColor = vec4(b.rgb * farbe, staerke < 1.0 ? staerke : 1.0); gl_FragColor = linearToOutputTexel(gl_FragColor); }',
      });
      super(geo, mat);
      const kam = new T.PerspectiveCamera(), ebene = new T.Plane(), clip = new T.Vector4(), q = new T.Vector4(), n = new T.Vector3(), rot = new T.Matrix4();
      const pS = new T.Vector3(), pK = new T.Vector3(), blick = new T.Vector3(), ziel = new T.Vector3(), lookAt = new T.Vector3();
      this.userData.spiegel = true;
      this.onBeforeRender = (r, szene, cam) => {
        if (this._innen) return;                                       // keine Spiegel im Spiegel (eine Stufe reicht)
        pS.setFromMatrixPosition(this.matrixWorld); pK.setFromMatrixPosition(cam.matrixWorld);
        rot.extractRotation(this.matrixWorld); n.set(0, 0, 1).applyMatrix4(rot);
        blick.subVectors(pS, pK); if (blick.dot(n) > 0) return;
        blick.reflect(n).negate().add(pS);
        rot.extractRotation(cam.matrixWorld); lookAt.set(0, 0, -1).applyMatrix4(rot).add(pK);
        ziel.subVectors(pS, lookAt).reflect(n).negate().add(pS);
        kam.position.copy(blick); kam.up.set(0, 1, 0).applyMatrix4(rot).reflect(n); kam.lookAt(ziel);
        kam.far = cam.far; kam.updateMatrixWorld(); kam.projectionMatrix.copy(cam.projectionMatrix);
        const tm = mat.uniforms.textureMatrix.value;
        tm.set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1).multiply(kam.projectionMatrix).multiply(kam.matrixWorldInverse).multiply(this.matrixWorld);
        ebene.setFromNormalAndCoplanarPoint(n, pS).applyMatrix4(kam.matrixWorldInverse);
        clip.set(ebene.normal.x, ebene.normal.y, ebene.normal.z, ebene.constant);
        const e = kam.projectionMatrix.elements;
        q.set((Math.sign(clip.x) + e[8]) / e[0], (Math.sign(clip.y) + e[9]) / e[5], -1, (1 + e[10]) / e[14]);
        clip.multiplyScalar(2 / clip.dot(q));
        e[2] = clip.x; e[6] = clip.y; e[10] = clip.z + 1 - 0.003; e[14] = clip.w;
        const vorher = r.getRenderTarget(), schatten = r.shadowMap.autoUpdate, vp = r.getViewport(new T.Vector4()), sc = r.getScissorTest();
        this.visible = false; szene.traverse(o => { if (o.userData.spiegel) o._innen = true; });
        r.shadowMap.autoUpdate = false; r.setScissorTest(false); r.setRenderTarget(rt); r.state.buffers.depth.setMask(true);
        if (r.autoClear === false) r.clear();
        r.render(szene, kam);
        szene.traverse(o => { if (o.userData.spiegel) o._innen = false; });
        r.shadowMap.autoUpdate = schatten; r.setRenderTarget(vorher); r.setViewport(vp); r.setScissorTest(sc);
        this.visible = true;
      };
    }
  }

  /* ---------- Normalen mit Kantenwinkel: ebene Flächen bleiben eben (Frontplatte), Rundungen bleiben rund ---------- */
  function kantenNormalen(v, f, grad) {
    const nf = f.length / 3, nv = v.length / 3, fn = new Float32Array(nf * 3), cosG = Math.cos(grad * Math.PI / 180);
    const anz = new Uint32Array(nv + 1);
    for (let i = 0; i < nf; i++) {
      const a = f[3 * i] * 3, b = f[3 * i + 1] * 3, c = f[3 * i + 2] * 3;
      const ux = v[b] - v[a], uy = v[b + 1] - v[a + 1], uz = v[b + 2] - v[a + 2], wx = v[c] - v[a], wy = v[c + 1] - v[a + 1], wz = v[c + 2] - v[a + 2];
      fn[3 * i] = uy * wz - uz * wy; fn[3 * i + 1] = uz * wx - ux * wz; fn[3 * i + 2] = ux * wy - uy * wx;      // Länge = 2 × Fläche (Gewicht)
      anz[f[3 * i] + 1]++; anz[f[3 * i + 1] + 1]++; anz[f[3 * i + 2] + 1]++;
    }
    for (let i = 0; i < nv; i++) anz[i + 1] += anz[i];
    const lage = anz.slice(0, nv), liste = new Uint32Array(nf * 3);
    for (let i = 0; i < nf; i++) for (let k = 0; k < 3; k++) liste[lage[f[3 * i + k]]++] = i;
    const pos = new Float32Array(nf * 9), nor = new Float32Array(nf * 9);
    for (let i = 0; i < nf; i++) {
      const ax = fn[3 * i], ay = fn[3 * i + 1], az = fn[3 * i + 2], al = Math.hypot(ax, ay, az) || 1;
      for (let k = 0; k < 3; k++) {
        const e = f[3 * i + k]; let x = 0, y = 0, z = 0;
        for (let j = anz[e]; j < anz[e + 1]; j++) {
          const g = liste[j], bx = fn[3 * g], by = fn[3 * g + 1], bz = fn[3 * g + 2], bl = Math.hypot(bx, by, bz) || 1;
          if ((ax * bx + ay * by + az * bz) / (al * bl) >= cosG) { x += bx; y += by; z += bz; }
        }
        const l = Math.hypot(x, y, z) || 1, o = 9 * i + 3 * k;
        pos[o] = v[3 * e]; pos[o + 1] = v[3 * e + 1]; pos[o + 2] = v[3 * e + 2];
        nor[o] = x / l; nor[o + 1] = y / l; nor[o + 2] = z / l;
      }
    }
    const geo = new T.BufferGeometry();
    geo.setAttribute('position', new T.BufferAttribute(pos, 3));
    geo.setAttribute('normal', new T.BufferAttribute(nor, 3));
    return geo;
  }

  /* ---------- Momos Gesicht (Display 5 Zoll): Augen und Mund wie im Dashboard, dazu Ausdrücke ---------- */
  const AUSDRUCK = {            // Geste (Anfang des Namens) → Ausdruck
    'Begrüßen': 'froh', 'Zustimmen': 'froh', 'Ablehnen': 'ernst', 'Fragen': 'denken', 'Nachdenken': 'denken', 'Freuen': 'froh',
    'Stolz': 'froh', 'Traurig': 'traurig', 'Wütend': 'wuetend', 'Erschrecken': 'staunen', 'Angst': 'angst', 'Verlegen': 'verlegen',
    'Verliebt': 'verliebt', 'Zwinkern': 'zwinkern', 'Gähnen': 'muede', 'Einschlafen': 'schlaf', 'Winken': 'froh', 'Zeigen': 'staunen',
    'Arme hoch': 'froh', 'Schulterzucken': 'denken', 'Tanzen': 'froh', 'Wippen': 'froh', 'Verbeugen': 'verlegen', 'Umschauen': 'staunen',
  };
  class Gesicht {
    constructor() {
      this.c = document.createElement('canvas'); this.c.width = 640; this.c.height = 380;
      this.x = this.c.getContext('2d');
      this.tex = new T.CanvasTexture(this.c); this.tex.encoding = T.sRGBEncoding;
      this.ausdruck = 'neutral'; this.bis = 0; this.spricht = 0; this.blick = [0, 0]; this.ziel = [0, 0];
      this.mesh = new T.Mesh(new T.PlaneGeometry(0.110, 0.0653), new T.MeshBasicMaterial({ map: this.tex, toneMapped: false }));
    }
    zeigen(name, sek) { this.ausdruck = name || 'neutral'; this.bis = sek ? performance.now() + sek * 1000 : 0; }
    fuerGeste(name) { const k = Object.keys(AUSDRUCK).find(a => (name || '').startsWith(a)); return k ? AUSDRUCK[k] : 'froh'; }
    malen(t) {
      if (this.bis && t > this.bis) { this.ausdruck = 'neutral'; this.bis = 0; }
      const x = this.x, a = this.ausdruck, F = '#5FE3DF';
      this.blick[0] += (this.ziel[0] - this.blick[0]) * .15; this.blick[1] += (this.ziel[1] - this.blick[1]) * .15;
      x.fillStyle = '#04090b'; x.fillRect(0, 0, 640, 380);
      x.fillStyle = F; x.strokeStyle = F; x.lineWidth = 12; x.lineCap = 'round'; x.lineJoin = 'round';
      x.shadowColor = 'rgba(95,227,223,.55)'; x.shadowBlur = 18;
      const rund = (px, py, w, h, r) => { r = Math.min(r, w / 2, h / 2); x.beginPath(); x.moveTo(px + r, py); x.arcTo(px + w, py, px + w, py + h, r); x.arcTo(px + w, py + h, px, py + h, r); x.arcTo(px, py + h, px, py, r); x.arcTo(px, py, px + w, py, r); x.fill(); };
      const z = (t % 4200) / 4200, blinzeln = z > .93 ? Math.max(.06, Math.abs((z - .965) / .035)) : 1;
      let dx = this.blick[0] * 26, dy = this.blick[1] * 16;
      if (a === 'denken') { dx -= 22; dy -= 20; } if (a === 'verlegen') { dy += 20; }
      const auge = (mx, seite) => {                                  // mx = Mitte des Auges, seite −1 links, +1 rechts
        const cy = 150 + dy, cx = mx + dx;
        if (a === 'froh' || (a === 'zwinkern' && seite > 0) || a === 'verlegen') { x.beginPath(); x.arc(cx, cy + 34, 64, Math.PI * 1.12, Math.PI * 1.88); x.stroke(); return; }
        if (a === 'schlaf') { x.beginPath(); x.arc(cx, cy - 10, 60, Math.PI * .15, Math.PI * .85); x.stroke(); return; }
        if (a === 'verliebt') { const s = 4.4 + .35 * Math.sin(t / 160); x.beginPath(); for (let i = 0; i <= 40; i++) { const w = i / 40 * 2 * Math.PI; const hx = 16 * Math.sin(w) ** 3, hy = -(13 * Math.cos(w) - 5 * Math.cos(2 * w) - 2 * Math.cos(3 * w) - Math.cos(4 * w)); i ? x.lineTo(cx + hx * s, cy + hy * s) : x.moveTo(cx + hx * s, cy + hy * s); } x.fill(); return; }
        let w = 156, h = 176;
        if (a === 'staunen') { w = 150; h = 200; } if (a === 'angst') { w = 96; h = 110; } if (a === 'muede') h = 70; if (a === 'traurig') h = 140; if (a === 'wuetend') h = 130;
        h *= (a === 'staunen' ? 1 : blinzeln);
        rund(cx - w / 2, cy - h / 2, w, h, a === 'staunen' ? 75 : 50);
        if (a === 'traurig' || a === 'wuetend') {                    // Lid schräg: traurig außen tief, wütend innen tief
          x.save(); x.shadowBlur = 0; x.fillStyle = '#04090b'; const innen = cx - seite * (w / 2 + 6), aussen = cx + seite * (w / 2 + 6), ob = cy - h / 2 - 8;
          x.beginPath(); x.moveTo(innen, ob); x.lineTo(aussen, ob);
          if (a === 'traurig') x.lineTo(aussen, ob + 74); else x.lineTo(innen, ob + 74);
          x.closePath(); x.fill(); x.restore();
        }
      };
      auge(190, -1); auge(450, 1);
      const mx = 320 + dx * .5, my = 292 + dy * .5;
      if (this.spricht > t) { const o = 12 + 26 * Math.abs(Math.sin(t / 95)); rund(mx - 32, my - 14, 64, o, 18); }
      else if (a === 'froh') { x.beginPath(); x.arc(mx, my - 26, 48, Math.PI * .12, Math.PI * .88); x.stroke(); }
      else if (a === 'traurig') { x.beginPath(); x.arc(mx, my + 34, 40, Math.PI * 1.2, Math.PI * 1.8); x.stroke(); }
      else if (a === 'wuetend' || a === 'ernst') { x.beginPath(); x.moveTo(mx - 34, my); x.lineTo(mx + 34, my); x.stroke(); }
      else if (a === 'staunen') { x.beginPath(); x.ellipse(mx, my + 4, 20, 26, 0, 0, 7); x.fill(); }
      else if (a === 'muede') { x.beginPath(); x.ellipse(mx, my + 2, 26, 22 + 10 * Math.sin(t / 400), 0, 0, 7); x.fill(); }
      else if (a === 'angst') { x.beginPath(); x.moveTo(mx - 44, my); for (let i = 0; i <= 8; i++) x.lineTo(mx - 44 + i * 11, my + (i % 2 ? -9 : 9)); x.stroke(); }
      else if (a === 'denken') { x.beginPath(); x.moveTo(mx - 6, my); x.lineTo(mx + 34, my - 8); x.stroke(); }
      else if (a === 'schlaf') { x.font = '600 46px sans-serif'; x.fillText('z', 520, 110 + 8 * Math.sin(t / 500)); x.font = '600 30px sans-serif'; x.fillText('z', 560, 70 + 8 * Math.sin(t / 500 + 1)); }
      else { x.beginPath(); x.moveTo(mx - 30, my - 8); x.quadraticCurveTo(mx, my + 22, mx + 30, my - 8); x.stroke(); }
      if (a === 'verlegen' || a === 'verliebt') { x.shadowBlur = 0; x.fillStyle = 'rgba(242,113,92,.75)'; x.beginPath(); x.ellipse(96, 250, 34, 18, 0, 0, 7); x.ellipse(544, 250, 34, 18, 0, 0, 7); x.fill(); }
      x.shadowBlur = 0;
      this.tex.needsUpdate = true;
    }
  }

  class Szene3D {
    constructor() {
      this.el = document.createElement('div');
      this.el.style.cssText = 'position:absolute;inset:0'; this.el.className = 'd3';
      this.r = new T.WebGLRenderer({ antialias: true });
      this.r.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
      this.r.shadowMap.enabled = true;
      this.r.shadowMap.type = T.PCFSoftShadowMap;
      this.r.outputEncoding = T.sRGBEncoding;
      this.r.toneMapping = T.ACESFilmicToneMapping; this.r.toneMappingExposure = 1.15; // Filmic wie Unreal
      this.r.domElement.setAttribute('aria-label', 'Momo in 3D. Maus: drehen, Rad: zoomen, rechte Taste: verschieben');
      this.r.domElement.tabIndex = 0;
      this.el.appendChild(this.r.domElement);
      this.sz = new T.Scene();
      this.cam = new T.PerspectiveCamera(36, 1, 0.02, 80);
      this.cam.up.set(0, 0, 1);
      this.cam.position.set(1.15, -0.62, 0.52);
      this.orbit = new T.OrbitControls(this.cam, this.r.domElement);
      this.orbit.target.set(0, 0, 0.22);
      this.orbit.enableDamping = true;
      this.orbit.dampingFactor = 0.12;
      this.orbit.minDistance = 0.25;
      this.orbit.maxDistance = 7;
      this.orbit.maxPolarAngle = Math.PI * 0.497;                    // nicht unter den Boden
      this.orbit.update();
      this.himmelLicht = new T.HemisphereLight(0xffffff, 0x8a9099, 0.75);
      this.sz.add(this.himmelLicht);
      const sonne = new T.DirectionalLight(0xffffff, 0.95);
      sonne.castShadow = true;
      sonne.shadow.mapSize.set(2048, 2048);
      Object.assign(sonne.shadow.camera, { left: -1.6, right: 1.6, top: 1.6, bottom: -1.6, near: 0.1, far: 8 });
      sonne.shadow.bias = -0.0004; sonne.shadow.radius = 3;
      this.sonne = sonne; this.sonneRichtung = new T.Vector3(1.2, -0.8, 2.4);
      this.sz.add(sonne, sonne.target);
      this.raumGruppe = new T.Group(); this.sz.add(this.raumGruppe);
      this.raumName = 'leer';
      this.koerper = [];
      this.dingeGruppe = new T.Group();
      this.sz.add(this.dingeGruppe);
      this.dinge = {};
      this.netzCache = {};
      this.folgen = true; // Kamera folgt Momo
      this.beimWaehlen = null;
      this.beimVerschieben = null;
      this.gewaehlt = null;
      this.gesicht = new Gesicht();
      // Momos Augen: Kopfkamera wie am echten Momo (Svpro 105° diagonal, 4:3 → 76° senkrecht), über dem Display
      this.augen = new T.PerspectiveCamera(76, 4 / 3, 0.01, 40);
      this.augen.matrixAutoUpdate = false;
      this.augenAn = false;
      this.augenRahmen = document.createElement('div');
      this.augenRahmen.className = 'momo-augen';
      this.augenRahmen.style.cssText = 'position:absolute;display:none;pointer-events:none;border:2px solid #5fe3df;border-radius:10px;box-shadow:0 6px 20px rgba(0,0,0,.35)';
      this.augenRahmen.innerHTML = '<span style="position:absolute;left:8px;top:6px;font:600 12px/1.2 system-ui,sans-serif;color:#fff;background:rgba(0,0,0,.45);padding:3px 7px;border-radius:6px">Momos Augen</span>';
      this.ring = new T.Mesh(new T.RingGeometry(0.9, 1, 48), new T.MeshBasicMaterial({ color: 0x5fe3df, transparent: true, opacity: 0.9, depthWrite: false }));
      this.ring.visible = false; this.ring.position.z = 0.003; this.sz.add(this.ring);
      this.tc = new T.TransformControls(this.cam, this.r.domElement);
      this.tc.setSize(0.8);
      this.tc.showZ = false;
      this.tc.addEventListener('dragging-changed', e => {
        this.orbit.enabled = !e.value;
        if (!e.value && this.gewaehlt && this.beimVerschieben) {
          const m = this.dinge[this.gewaehlt];
          this.beimVerschieben(this.gewaehlt, [m.position.x, m.position.y], (m.rotation.z * 180 / Math.PI % 360 + 360) % 360);
        }
      });
      this.sz.add(this.tc);
      this.ray = new T.Raycaster();
      let unten = null;
      this.r.domElement.addEventListener('pointerdown', e => { unten = [e.clientX, e.clientY]; });
      this.r.domElement.addEventListener('pointerup', e => {
        if (!unten || Math.hypot(e.clientX - unten[0], e.clientY - unten[1]) > 4 || this.tc.dragging) return;
        this._klick(e);
      });
      this.el.appendChild(this.augenRahmen);
      this.raum('leer');
      new ResizeObserver(() => this._groesse()).observe(this.el);
      window.addEventListener('momo-design', () => { if (this.raumName === 'leer') this.raum('leer'); });
      const los = t => { requestAnimationFrame(los); if (!window.MOMO_OHNE_3D) this._bild(t); };   // ohne3d: Bild macht die Unreal-App
      requestAnimationFrame(los);
    }

    einhaengen(halter) {
      if (halter && this.el.parentNode !== halter) { halter.appendChild(this.el); this._groesse(); }
    }

    /* ---------- Räume ---------- */
    raum(name) {
      this.raumName = name;
      const g = this.raumGruppe; g.clear();
      if (window.MOMO_OHNE_3D) return Promise.resolve();          // eingebettet in die Unreal-App: Räume zeigt Unreal
      this.sz.environment = null;
      if (name === 'zimmer' || name === 'halle' || name === 'draussen') {
        this._licht(0xffffff, 0x8a9099, 0.25, 0xffffff, 0.9, [1.2, -0.8, 2.4]);
        return this._raumNeu(name).catch(e => { console.warn('Raum ' + name + ': ' + e.message + ' – einfacher Raum'); if (this.raumName === name) this._raumAlt(name); })
          .then(() => { if (this.raumName === name) this.heim(); });   // nach dem Raumwechsel wieder auf Momo schauen
      }
      this.koerper.forEach(k => k.traverse(o => { if (o.isMesh && o.material && 'envMapIntensity' in o.material) o.material.envMapIntensity = 1; }));
      const ok = this._raumAlt(name); this.heim(); return ok;
    }

    /* ---------- Räume mit Poly-Haven-Inhalten ----------
       raum/raeume.json beschreibt die Räume. zimmer und halle kommen als raum/glb/<raum>.glb mit vorgerechnetem Licht
       (blender_backen.py) und werden unbeleuchtet gezeigt; ein Schattenfänger zeigt Momos Schatten auf dem Boden.
       draussen ist live (Himmel aus dem HDRI, Sonne mit Schatten). Momo wird immer live beleuchtet: Umgebungslicht aus dem
       HDRI des Raums, Sonne aus der Richtung, mit der auch gerechnet wurde. Physik und Boden bleiben aus welt.py. */
    async _raumNeu(name) {
      const R = await (this._raeume = this._raeume || fetch('/studio/raum/raeume.json').then(r => r.json()));
      const cfg = R[name], g = this.raumGruppe, basis = '/studio/raum/';
      if (!cfg || !T.GLTFLoader || !T.RGBELoader) throw new Error('Raumdaten oder Lader fehlen');
      const gltf = this._gltf = this._gltf || new T.GLTFLoader();
      const himmel = await this._hdri(basis + 'hdri/' + cfg.hdri + '_2k.hdr');
      if (this.raumName !== name) return;
      this.sz.environment = himmel.env;
      this.sz.fog = null;
      const s = cfg.sonne.richtung;
      this._licht(0xffffff, 0x8a8f96, cfg.momo_himmel || 0.08, new T.Color(...cfg.sonne.farbe).getHex(), cfg.momo_sonne || (cfg.gebacken ? 0.55 : 0.9), [-s[0] * 3, -s[1] * 3, -s[2] * 3]);
      const umg = cfg.gebacken ? 0.55 : 0.8;                         // Momos weißer Kunststoff soll nicht ausbrennen
      this.koerper.forEach(k => k.traverse(o => { if (o.isMesh && o.material && 'envMapIntensity' in o.material) o.material.envMapIntensity = umg; }));
      if (cfg.gebacken) {
        this.sz.background = lin(cfg.hintergrund || '#202329');
        this._glb = this._glb || {};
        if (!this._glb[name]) this._glb[name] = gltf.loadAsync(basis + 'glb/' + name + '.glb');
        const raum = await this._glb[name];
        if (this.raumName !== name) return;
        const sz = raum.scene.clone(true);
        sz.rotation.x = Math.PI / 2;                                   // glTF y oben → Studio z oben
        sz.traverse(o => {
          if (/^(decke|modern_ceiling_lamp)/.test(o.name || '')) { o.visible = false; return; }   // Decke weg: freie Sicht von oben
          if (!o.isMesh) return;
          const map = o.material.map; if (map) map.encoding = T.sRGBEncoding;
          o.material = new T.MeshBasicMaterial({ map, color: map ? 0xffffff : o.material.color, toneMapped: false });   // Licht und Farbe sind eingerechnet (glb_farbe.py)
          if (cfg.belichtung) o.material.color.multiplyScalar(cfg.belichtung);                       // raeume.json: heller zeigen als gerechnet
        });
        g.add(sz);
        if (cfg.himmel_hinter_fenster) {                               // draußen hinter den Fenstern: echter Park statt Farbe
          const aussen = await this._hdri(basis + 'hdri/' + cfg.himmel_hinter_fenster + '_2k.hdr');
          if (this.raumName !== name) return;
          const kuppel = new T.Mesh(new T.SphereGeometry(40, 48, 24), new T.MeshBasicMaterial({ map: aussen.bild, side: T.BackSide, fog: false }));
          kuppel.rotation.x = Math.PI / 2; g.add(kuppel);
        }
        this._fensterGlas(g, cfg);
        const b = cfg.boden, schatten = new T.Mesh(new T.PlaneGeometry(b.x[1] - b.x[0], b.y[1] - b.y[0]), new T.ShadowMaterial({ opacity: 0.32 }));
        schatten.position.set((b.x[0] + b.x[1]) / 2, (b.y[0] + b.y[1]) / 2, 0.003); schatten.receiveShadow = true; g.add(schatten);
      } else {
        this.sz.background = null;
        const kuppel = new T.Mesh(new T.SphereGeometry(45, 48, 24), new T.MeshBasicMaterial({ map: himmel.bild, side: T.BackSide, fog: false }));
        kuppel.rotation.x = Math.PI / 2; g.add(kuppel);
        const lader = this._tex = this._tex || new T.TextureLoader();
        const pbr = (name, wdh) => {
          const t = k => { const x = lader.load(basis + 'tex/' + name + '_' + k + '_1k.jpg'); x.wrapS = x.wrapT = T.RepeatWrapping; x.repeat.set(wdh[0], wdh[1]); x.anisotropy = 8; return x; };
          const map = t('diff'); map.encoding = T.sRGBEncoding;
          return new T.MeshStandardMaterial({ map, roughnessMap: t('rough'), normalMap: t('nor_gl'), roughness: 1 });
        };
        const bo = cfg.boden, n = bo.groesse * bo.wdh_je_m;
        const boden = new T.Mesh(new T.PlaneGeometry(bo.groesse, bo.groesse), pbr(bo.textur, [n, n])); boden.receiveShadow = true; g.add(boden);
        const w = cfg.weg, weg = new T.Mesh(new T.PlaneGeometry(w.x[1] - w.x[0], w.breite), pbr(w.textur, [(w.x[1] - w.x[0]) / 2, w.breite / 2]));
        weg.position.set((w.x[0] + w.x[1]) / 2, 0, 0.002); weg.receiveShadow = true; g.add(weg);
        this._baeume(g);
      }
      for (const m of cfg.modelle || []) {
        if (cfg.gebacken) break;                                       // in gebackenen Räumen stecken die Möbel schon in der .glb
        const x = await gltf.loadAsync(basis + 'modelle/' + m.name + '/' + m.name + '_1k.gltf');
        if (this.raumName !== name) return;
        const o = x.scene; o.rotation.x = Math.PI / 2;
        const h = new T.Group(); h.add(o); h.position.set(...m.pos); h.rotation.z = (m.dreh || 0) * Math.PI / 180;
        o.traverse(k => { if (k.isMesh) { k.castShadow = true; k.receiveShadow = true; } });
        g.add(h);
      }
    }

    /* Glasscheiben in die Fenster aus raeume.json (gebackene Räume haben nur die Rahmen): leicht spiegelnd, fast klar */
    _fensterGlas(g, cfg) {
      const b = cfg.boden, glas = new T.MeshPhysicalMaterial({ color: 0xf4f8fa, metalness: 0, roughness: 0.04, transparent: true,
        opacity: 0.14, envMapIntensity: 1.4, side: T.DoubleSide, depthWrite: false });
      for (const f of cfg.fenster || []) {
        const xw = f.wand === 'x+' || f.wand === 'x-', w = xw ? (f.wand === 'x+' ? b.x[1] : b.x[0]) : (f.wand === 'y+' ? b.y[1] : b.y[0]);
        const s = new T.Mesh(new T.PlaneGeometry(f.breite, f.hoehe), glas);
        s.rotation.set(Math.PI / 2, xw ? Math.PI / 2 : 0, 0);
        if (xw) s.position.set(w, f.mitte, f.unten + f.hoehe / 2); else s.position.set(f.mitte, w, f.unten + f.hoehe / 2);
        s.renderOrder = 2; g.add(s);
      }
    }

    async _hdri(url) {
      this._hdris = this._hdris || {};
      if (!this._hdris[url]) this._hdris[url] = new Promise((ok, fehler) => new T.RGBELoader().setDataType(T.HalfFloatType).load(url, bild => {
        bild.encoding = T.LinearEncoding;
        const s = new T.Scene(), k = new T.Mesh(new T.SphereGeometry(10, 48, 24), new T.MeshBasicMaterial({ map: bild, side: T.BackSide }));
        k.rotation.x = Math.PI / 2; s.add(k);                          // Himmel mit z nach oben, wie im Studio
        const pm = new T.PMREMGenerator(this.r), env = pm.fromScene(s, 0.02).texture; pm.dispose();
        ok({ bild, env });
      }, undefined, fehler));
      return this._hdris[url];
    }

    _baeume(g) {
      const stamm = new T.MeshStandardMaterial({ color: lin('#7a5637'), roughness: 1 }), laub = [lin('#3f8a45'), lin('#4f9d50'), lin('#357a3d')];
      const z = zufall(21);
      for (let i = 0; i < 16; i++) {
        const w = z() * 6.28, r = 5 + z() * 9, px = Math.cos(w) * r + 2, py = Math.sin(w) * r; if (Math.abs(py) < 1.8) continue;
        const h = 0.9 + z() * 1.2, b = new T.Group(); b.position.set(px, py, 0);
        const s = new T.Mesh(new T.CylinderGeometry(0.06, 0.09, h, 8), stamm); s.rotation.x = Math.PI / 2; s.position.z = h / 2; s.castShadow = true; b.add(s);
        for (let k = 0; k < 3; k++) { const kr = new T.Mesh(new T.IcosahedronGeometry(0.42 + z() * 0.25, 1), new T.MeshStandardMaterial({ color: laub[k], roughness: 1, flatShading: true })); kr.position.set(z() * .3 - .15, z() * .3 - .15, h + 0.2 + k * 0.25); kr.castShadow = true; b.add(kr); }
        g.add(b);
      }
    }

    _raumAlt(name) {
      const g = this.raumGruppe; g.clear();
      const cs = getComputedStyle(document.documentElement);
      const css = n => lin((cs.getPropertyValue(n) || '#888').trim());
      const boden = (tex, groesse, farbe) => { const m = new T.Mesh(new T.PlaneGeometry(groesse, groesse), new T.MeshStandardMaterial({ map: tex, color: farbe || 0xffffff, roughness: 0.85, metalness: 0 })); m.receiveShadow = true; g.add(m); return m; };
      const kuppel = (oben, unten) => { const m = new T.Mesh(new T.SphereGeometry(40, 24, 16), new T.MeshBasicMaterial({ map: TEX.himmel(oben, unten), side: T.BackSide, fog: false })); m.rotation.x = Math.PI / 2; g.add(m); };
      this.sz.fog = null;
      if (name === 'zimmer') {
        this.sz.background = lin('#e9dfd0');
        boden(TEX.holzboden(), 10);
        const wand = new T.MeshStandardMaterial({ color: lin('#efe6d8'), roughness: 0.95 }), leiste = new T.MeshStandardMaterial({ color: lin('#fbf8f2'), roughness: 0.6 });
        [[-2.2, 0, 0], [0, 2.4, Math.PI / 2]].forEach(([px, py, rz]) => {
          const w = new T.Mesh(new T.BoxGeometry(0.06, 10, 2.6), wand); w.position.set(px, py, 1.3); w.rotation.z = rz; w.receiveShadow = true; g.add(w);
          const l = new T.Mesh(new T.BoxGeometry(0.09, 10, 0.07), leiste); l.position.set(px + (rz ? 0 : 0.03), py - (rz ? 0.03 : 0), 0.035); l.rotation.z = rz; g.add(l);
        });
        const teppich = new T.Mesh(new T.CircleGeometry(0.6, 48), new T.MeshStandardMaterial({ map: TEX.teppich(), roughness: 1 })); teppich.position.set(0.1, 0, 0.002); teppich.receiveShadow = true; g.add(teppich);
        const fenster = new T.Mesh(new T.PlaneGeometry(1.3, 1.0), new T.MeshBasicMaterial({ map: TEX.himmel('#9fd0f5', '#e8f4fb') })); fenster.position.set(-2.165, 0.4, 1.35); fenster.rotation.set(Math.PI / 2, Math.PI / 2, 0); g.add(fenster);
        const rahmen = new T.Mesh(new T.BoxGeometry(0.03, 1.4, 1.1), leiste); rahmen.position.set(-2.18, 0.4, 1.35); g.add(rahmen);
        this._licht(0xfff4e4, 0x9a8a78, 0.8, 0xfff1dc, 0.9, [1.4, -1.2, 2.6]);
      } else if (name === 'halle') {
        this.sz.background = lin('#c9ced6'); this.sz.fog = new T.Fog(lin('#c9ced6'), 6, 22);
        boden(TEX.beton(), 40).material.map.repeat.set(26, 26);
        const linie = new T.MeshBasicMaterial({ color: lin('#f2b544') });
        [[0, -1.1, 14, 0.05], [0, 1.1, 14, 0.05]].forEach(([px, py, b, t]) => { const m = new T.Mesh(new T.PlaneGeometry(b, t), linie); m.position.set(px + 3, py, 0.002); g.add(m); });
        const saeule = new T.MeshStandardMaterial({ color: lin('#8d949e'), roughness: 0.8 });
        for (let i = 0; i < 5; i++) [-3.2, 3.2].forEach(py => { const s = new T.Mesh(new T.BoxGeometry(0.3, 0.3, 5), saeule); s.position.set(-2 + i * 3.2, py, 2.5); s.castShadow = true; g.add(s); const f = new T.Mesh(new T.BoxGeometry(0.34, 0.34, 0.5), new T.MeshStandardMaterial({ color: lin('#f2b544'), roughness: .7 })); f.position.set(-2 + i * 3.2, py, 0.25); g.add(f); });
        this._licht(0xeef3ff, 0x70767f, 0.85, 0xffffff, 0.75, [0.6, -0.5, 3]);
      } else if (name === 'draussen') {
        kuppel('#3f8fe0', '#d8ecfb'); this.sz.background = null; this.sz.fog = new T.Fog(lin('#d8ecfb'), 10, 38);
        boden(TEX.wiese(), 80).material.map.repeat.set(50, 50);
        const weg = new T.Mesh(new T.PlaneGeometry(30, 0.9), new T.MeshStandardMaterial({ color: lin('#cdb98f'), roughness: 1 })); weg.position.set(8, 0, 0.002); weg.receiveShadow = true; g.add(weg);
        const stamm = new T.MeshStandardMaterial({ color: lin('#7a5637'), roughness: 1 }), laub = [lin('#3f8a45'), lin('#4f9d50'), lin('#357a3d')];
        const z = zufall(21);
        for (let i = 0; i < 16; i++) {
          const w = z() * 6.28, r = 4 + z() * 9, px = Math.cos(w) * r + 2, py = Math.sin(w) * r; if (Math.abs(py) < 1.6) continue;
          const h = 0.9 + z() * 1.2, b = new T.Group(); b.position.set(px, py, 0);
          const s = new T.Mesh(new T.CylinderGeometry(0.06, 0.09, h, 8), stamm); s.rotation.x = Math.PI / 2; s.position.z = h / 2; s.castShadow = true; b.add(s);
          for (let k = 0; k < 3; k++) { const kr = new T.Mesh(new T.IcosahedronGeometry(0.42 + z() * 0.25, 1), new T.MeshStandardMaterial({ color: laub[k], roughness: 1, flatShading: true })); kr.position.set(z() * .3 - .15, z() * .3 - .15, h + 0.2 + k * 0.25); kr.castShadow = true; b.add(kr); }
          g.add(b);
        }
        this._licht(0xdcecff, 0x5a8a4a, 0.9, 0xfff6e0, 1.15, [1.6, -1.0, 2.2]);
      } else {                                                        // leerer Raum: Farben des Studios, Gitter
        this.sz.background = css('--netz');
        const m = new T.Mesh(new T.PlaneGeometry(14, 14), new T.ShadowMaterial({ opacity: 0.2 })); m.receiveShadow = true; g.add(m);
        const gitter = new T.GridHelper(8, 80, css('--achse'), css('--gitter')); gitter.rotation.x = Math.PI / 2; gitter.position.z = 0.0005; g.add(gitter);
        this._licht(0xffffff, 0x8a9099, 0.78, 0xffffff, 0.95, [1.2, -0.8, 2.4]);
      }
    }

    _licht(oben, unten, staerke, sonnenfarbe, sonnenstaerke, richtung) {
      this.himmelLicht.color.setHex(oben); this.himmelLicht.groundColor.setHex(unten); this.himmelLicht.intensity = staerke;
      this.sonne.color.setHex(sonnenfarbe); this.sonne.intensity = sonnenstaerke; this.sonneRichtung.set(...richtung);
    }

    _groesse() {
      const w = this.el.clientWidth, h = this.el.clientHeight;
      if (!w || !h) return;
      this.r.setSize(w, h, false);
      this.cam.aspect = w / h;
      this.cam.updateProjectionMatrix();
      this._augenRahmenSetzen();
    }

    _bild(t) {
      if (!this.el.isConnected) return;
      const rumpf = this.koerper[this.rumpf], ziel = this.orbit.target;
      if (rumpf) {
        if (this.folgen) {
          // Drei Tiefpässe hintereinander nehmen Momos Pendeln beim Gehen (2 Hz) heraus; gerechnet in Sekunden, gleich weich bei 60 und 120 Hz
          const a = 1 - Math.exp(-Math.min(0.1, Math.max(0, (t - (this._folgenT ?? t)) / 1000)) / 0.2);
          if (!this._folgenStufen) this._folgenStufen = [0, 1].map(() => ({ x: ziel.x, y: ziel.y }));
          let x = rumpf.position.x, y = rumpf.position.y;
          for (const s of this._folgenStufen) { s.x += (x - s.x) * a; s.y += (y - s.y) * a; x = s.x; y = s.y; }
          const dx = (x - ziel.x) * a, dy = (y - ziel.y) * a;
          ziel.x += dx; ziel.y += dy; this.cam.position.x += dx; this.cam.position.y += dy;
        } else this._folgenStufen = null;
        this._folgenT = t;
        this.sonne.position.copy(rumpf.position).setZ(0).add(this.sonneRichtung);     // Schatten wandert mit Momo
        this.sonne.target.position.set(rumpf.position.x, rumpf.position.y, 0);
      }
      if (this.ring.visible) this.ring.material.opacity = 0.55 + 0.35 * Math.sin(t / 260);
      this.gesicht.malen(t || 0);
      this.orbit.update();
      this.r.render(this.sz, this.cam);
      if (this.augenAn && this.augen.parent) this._augenZeichnen();
    }

    /* ---------- Momos Augen: Bild der Kopfkamera als Fenster oben links im 3D-Bild ---------- */
    _augenRechteck() {
      const w = this.el.clientWidth, h = this.el.clientHeight, b = Math.round(Math.min(w * 0.34, 420)), hh = Math.round(b * 3 / 4);
      return { x: 16, y: 64, b, h: hh, W: w, H: h };
    }

    _augenZeichnen() {
      const q = this._augenRechteck(), r = this.r, vorher = this.ring.visible;
      this.ring.visible = false; this.tc.visible = false;
      r.setScissorTest(true);
      r.setViewport(q.x, q.H - q.y - q.h, q.b, q.h); r.setScissor(q.x, q.H - q.y - q.h, q.b, q.h);
      r.render(this.sz, this.augen);
      r.setScissorTest(false); r.setViewport(0, 0, q.W, q.H);
      this.ring.visible = vorher; this.tc.visible = true;
      if (this._schnapp) {                                            // Bild speichern: direkt nach dem Zeichnen auslesen
        const pr = r.getPixelRatio(), c = document.createElement('canvas'); c.width = Math.round(q.b * pr); c.height = Math.round(q.h * pr);
        c.getContext('2d').drawImage(r.domElement, q.x * pr, q.y * pr, q.b * pr, q.h * pr, 0, 0, c.width, c.height);
        const fertig = this._schnapp; this._schnapp = null; fertig(c.toDataURL('image/png'));
      }
    }

    augenUmschalten(an) {
      this.augenAn = an === undefined ? !this.augenAn : !!an;
      this._augenRahmenSetzen();
      return this.augenAn;
    }

    augenBild() {                                                     // PNG des Kamerabilds (z. B. für die Erkennung)
      return new Promise(ok => { if (!this.augenAn) this.augenUmschalten(true); this._schnapp = ok; });
    }

    _augenRahmenSetzen() {
      const q = this._augenRechteck(), s = this.augenRahmen.style;
      s.display = this.augenAn ? 'block' : 'none';
      Object.assign(s, { left: q.x - 2 + 'px', top: q.y - 2 + 'px', width: q.b + 'px', height: q.h + 'px' });
    }

    async laden(szene) {
      const erstes = !this.koerper.length;
      this.koerper.forEach(g => this.sz.remove(g));
      this.koerper = szene.koerper.map(() => { const g = new T.Group(); this.sz.add(g); return g; });
      this.rumpf = Math.max(0, szene.koerper.indexOf('trunk_assembly'));
      this.koerperNamen = szene.koerper;
      const netze = [...new Set(szene.geoms.map(g => g.mesh))];
      await Promise.all(netze.map(i => this._netz(i, szene.version)));
      for (const g of szene.geoms) {
        const hell = (g.rgba[0] + g.rgba[1] + g.rgba[2]) / 3, metall = g.rgba[0] > 0.6 && g.rgba[0] < 0.78 && Math.abs(g.rgba[0] - g.rgba[2]) < 0.06;
        const mat = new T.MeshStandardMaterial({ color: new T.Color().setRGB(g.rgba[0], g.rgba[1], g.rgba[2]).convertSRGBToLinear(), roughness: metall ? 0.35 : hell < 0.25 ? 0.5 : 0.68, metalness: metall ? 0.75 : 0.03 });
        const m = new T.Mesh(this.netzCache[szene.version + ':' + g.mesh], mat);
        m.position.set(...g.pos);
        m.quaternion.set(g.quat[1], g.quat[2], g.quat[3], g.quat[0]);
        m.castShadow = true;
        m.receiveShadow = true;
        this.koerper[g.koerper].add(m);
      }
      const kopf = szene.koerper.indexOf('head_assembly');
      if (kopf >= 0 && szene.display) {                               // Gesicht vor das Display: rechts = Körper +y, oben = Körper +x
        const d = szene.display, f = this.gesicht.mesh;
        f.geometry.dispose(); f.geometry = new T.PlaneGeometry(d.breite, d.hoehe);
        f.matrixAutoUpdate = false;
        f.matrix.makeBasis(new T.Vector3(...d.rechts), new T.Vector3(...d.oben), new T.Vector3(...d.normal)).setPosition(...d.mitte);
        this.koerper[kopf].add(f);
        const R = new T.Vector3(...d.rechts), O = new T.Vector3(...d.oben), N = new T.Vector3(...d.normal);
        const p = new T.Vector3(...d.mitte).addScaledVector(O, d.hoehe / 2 + 0.014).addScaledVector(N, 0.004);   // Linse über dem Display (# MESSEN)
        this.augen.matrix.makeBasis(R, O, N.clone().negate()).setPosition(p);
        this.koerper[kopf].add(this.augen);
      }
      this.weltZeigen(szene.dinge || []);
      if (szene.welt && szene.welt.raum && szene.welt.raum !== this.raumName) this.raum(szene.welt.raum);
      if (erstes && window.gsap && !ruhig()) gsap.from(this.cam.position, { x: 2.6, y: -1.9, z: 1.5, duration: 1.4, ease: 'power3.out' });
    }

    async _netz(i, version) {
      const k = version + ':' + i;
      if (this.netzCache[k]) return;
      const b = await (await fetch('/api/netz/' + i)).arrayBuffer();
      const kopf = new Uint32Array(b, 0, 2), nv = kopf[0], nf = kopf[1];
      this.netzCache[k] = kantenNormalen(new Float32Array(b, 8, nv * 3), new Uint32Array(b, 8 + nv * 12, nf * 3), 38);
    }

    lage(pos, quat) {
      for (let i = 0; i < this.koerper.length; i++) {
        const g = this.koerper[i];
        g.position.set(pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]);
        g.quaternion.set(quat[4 * i + 1], quat[4 * i + 2], quat[4 * i + 3], quat[4 * i]);
      }
      for (const g of Object.values(this.dinge)) {                  // Bälle rollen (eigener Körper in der Physik)
        const b = g.userData.ball, i = b && this.koerperNamen ? this.koerperNamen.indexOf(b.koerper) : -1;
        if (i < 0 || 3 * i + 2 >= pos.length || (this.tc.dragging && this.tc.object === g)) continue;
        g.position.set(pos[3 * i], pos[3 * i + 1], pos[3 * i + 2] - b.r);
        g.rotation.set(0, 0, 0);
        b.netz.quaternion.set(quat[4 * i + 1], quat[4 * i + 2], quat[4 * i + 3], quat[4 * i]);
      }
      for (const g of Object.values(this.dinge)) {                  // Spielzeugauto rollt (eigener Körper mit Rädern, welt.py LOSE)
        const a = g.userData.lose, i = a && this.koerperNamen ? this.koerperNamen.indexOf(a.koerper) : -1;
        if (i < 0 || 3 * i + 2 >= pos.length || (this.tc.dragging && this.tc.object === g)) continue;
        const q = new T.Quaternion(quat[4 * i + 1], quat[4 * i + 2], quat[4 * i + 3], quat[4 * i]);
        const gier = Math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z));
        g.position.set(pos[3 * i], pos[3 * i + 1], 0);
        g.rotation.set(0, 0, gier);                                  // Gier am Gegenstand (Verschieben/Drehen bleibt wie bisher)
        a.achse.position.z = pos[3 * i + 2];
        a.achse.quaternion.setFromAxisAngle(new T.Vector3(0, 0, 1), -gier).multiply(q);   // Rest (Kippen) um die Mitte
      }
    }

    /* ---------- Gegenstände: je eine Gruppe am Boden (x, y, Drehung um z), darin das Bild ---------- */
    _ding(d) {
      const g = new T.Group(), m = d.mass, tint = lin(d.farbe);
      const std = o => new T.MeshStandardMaterial(Object.assign({ roughness: 0.75, metalness: 0.02 }, o));
      if (d.art === 'kiste') {
        const k = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), std({ map: TEX.kiste(), color: tint.clone().lerp(new T.Color(1, 1, 1), 0.55) }));
        k.position.z = m.hoehe / 2; g.add(k);
      } else if (d.art === 'stufe') {
        const s = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), std({ color: tint, roughness: 0.9 })); s.position.z = m.hoehe / 2; g.add(s);
        const kante = new T.Mesh(new T.BoxGeometry(0.03, m.breite, m.hoehe + 0.001), std({ map: TEX.streifen('#f2b544', '#22252a') })); kante.material.map.repeat.set(Math.max(1, m.breite * 6), 1);
        kante.position.set(-m.laenge / 2 + 0.015, 0, m.hoehe / 2 + 0.0005); g.add(kante);
      } else if (d.art === 'ball') {
        const b = new T.Mesh(new T.SphereGeometry(m.durchmesser / 2, 40, 24), std({ map: TEX.ball(), roughness: 0.35 })); b.rotation.x = Math.PI / 2 - 0.5; b.position.z = m.durchmesser / 2; g.add(b);
        if (d.koerper) g.userData.ball = { koerper: d.koerper, r: m.durchmesser / 2, netz: b };     // rollt: Lage aus dem Bild (welt.py)
      } else if (d.art === 'stange') {
        const r = m.durchmesser / 2, s = new T.Group(), mat = std({ map: TEX.ringe(), roughness: 0.5 }); mat.map.repeat.set(1, 1);
        const z = new T.Mesh(new T.CylinderGeometry(r, r, m.laenge, 28, 1), mat); z.rotation.z = Math.PI / 2; s.add(z);       // Achse entlang x
        [-1, 1].forEach(o => { const k = new T.Mesh(new T.SphereGeometry(r, 20, 12), std({ color: lin('#e5483a') })); k.position.x = o * m.laenge / 2; s.add(k); });
        s.position.z = r; g.add(s);
      } else if (d.art === 'rampe') {                                // Profil wie die Physik (welt.py rampen_profil): weicher Fuß, dann volle Neigung
        const a = Math.abs(m.neigung) * Math.PI / 180, lauf = m.laenge * Math.cos(a), t = Math.tan(a), l = lauf / 2, b = m.breite / 2;
        const f = Math.min(0.12, 0.4 * lauf), n = 4, pkt = [];
        for (let i = 0; i <= n; i++) { const s = f * i / n; pkt.push([-l + s, t * s * s / (2 * f)]); }
        pkt.push([l, Math.max(t * f / 2 + t * (lauf - f), 0.002)]);
        const pos = [], uv = [], tri = (A, B, C, ua, ub, uc) => { [A, B, C].forEach(P => pos.push(...P)); [ua, ub, uc].forEach(u => uv.push(...u)); };
        const L = m.laenge * 4;
        for (let i = 0; i < pkt.length - 1; i++) {
          const [x0, z0] = pkt[i], [x1, z1] = pkt[i + 1], u0 = (x0 + l) / lauf * L, u1 = (x1 + l) / lauf * L;
          tri([x0, -b, z0], [x1, -b, z1], [x1, b, z1], [0, u0], [0, u1], [1, u1]); tri([x0, -b, z0], [x1, b, z1], [x0, b, z0], [0, u0], [1, u1], [1, u0]);   // Lauffläche
          tri([x0, -b, 0], [x1, -b, 0], [x1, -b, z1], [0, 0], [0, 0], [0, 0]); tri([x0, -b, 0], [x1, -b, z1], [x0, -b, z0], [0, 0], [0, 0], [0, 0]);         // Seiten
          tri([x0, b, 0], [x1, b, z1], [x1, b, 0], [0, 0], [0, 0], [0, 0]); tri([x0, b, 0], [x0, b, z0], [x1, b, z1], [0, 0], [0, 0], [0, 0]);
        }
        const [xe, ze] = pkt[pkt.length - 1];
        tri([xe, -b, 0], [xe, b, 0], [xe, b, ze], [0, 0], [0, 0], [0, 0]); tri([xe, -b, 0], [xe, b, ze], [xe, -b, ze], [0, 0], [0, 0], [0, 0]);             // Rückwand
        const geo = new T.BufferGeometry(); geo.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); geo.setAttribute('uv', new T.Float32BufferAttribute(uv, 2)); geo.computeVertexNormals();
        const tex = TEX.rampe(); tex.wrapS = tex.wrapT = T.RepeatWrapping;
        g.add(new T.Mesh(geo, std({ map: tex, color: tint.clone().lerp(new T.Color(1, 1, 1), 0.5), side: T.DoubleSide })));
      }
      else if (d.art === 'schwelle') {
        const s = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), std({ map: TEX.holz(d.farbe), roughness: 0.6 })); s.position.z = m.hoehe / 2; g.add(s);
      } else if (d.art === 'teppich') {
        const tex = TEX.stoff(d.farbe), s = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), [std({ color: tint, roughness: 1 }), std({ color: tint, roughness: 1 }), std({ color: tint, roughness: 1 }), std({ color: tint, roughness: 1 }), std({ map: tex, roughness: 1 }), std({ color: tint, roughness: 1 })]);
        s.position.z = m.hoehe / 2; g.add(s);
      } else if (d.art === 'kuscheltier') {                           // kleiner Teddy aus Kugeln (Physik: Hüllquader)
        const fell = std({ color: tint, roughness: 1 }), hell = std({ color: tint.clone().lerp(new T.Color(1, 1, 1), 0.45), roughness: 1 }), h = m.hoehe;
        const kugel = (r, x, y, z, mat) => { const k = new T.Mesh(new T.SphereGeometry(r, 20, 14), mat || fell); k.position.set(x, y, z); g.add(k); return k; };
        kugel(h * 0.32, 0, 0, h * 0.32).scale.set(1.1, 1, 1);                           // Bauch
        kugel(h * 0.24, 0, 0, h * 0.74);                                                // Kopf
        [-1, 1].forEach(s_ => { kugel(h * 0.09, 0, s_ * h * 0.17, h * 0.93); kugel(h * 0.1, h * 0.12, s_ * h * 0.22, h * 0.12); kugel(h * 0.08, h * 0.05, s_ * h * 0.3, h * 0.42); });
        kugel(h * 0.09, h * 0.2, 0, h * 0.7, hell);                                     // Schnauze
        [-1, 1].forEach(s_ => kugel(h * 0.025, h * 0.21, s_ * h * 0.08, h * 0.8, std({ color: lin('#1d1d1f'), roughness: 0.3 })));
      } else if (d.art === 'becher') {                                // Kunststoffbecher, oben offen, mit Henkel
        const r = m.durchmesser / 2, mat = std({ color: tint, roughness: 0.35, side: T.DoubleSide });
        const b = new T.Mesh(new T.CylinderGeometry(r, r * 0.88, m.hoehe, 32, 1, true), mat); b.rotation.x = Math.PI / 2; b.position.z = m.hoehe / 2; g.add(b);
        const boden = new T.Mesh(new T.CircleGeometry(r * 0.88, 32), mat); boden.position.z = 0.002; g.add(boden);
        const henkel = new T.Mesh(new T.TorusGeometry(m.hoehe * 0.28, 0.006, 10, 24, Math.PI), mat); henkel.rotation.set(Math.PI / 2, 0, -Math.PI / 2); henkel.position.set(r + 0.002, 0, m.hoehe / 2); g.add(henkel);
      } else if (d.art === 'stift') {                                 // liegender Stift mit Spitze (Physik: Kapsel)
        const r = m.durchmesser / 2, s = new T.Group();
        const schaft = new T.Mesh(new T.CylinderGeometry(r, r, m.laenge * 0.86, 6), std({ color: tint, roughness: 0.5 })); s.add(schaft);
        const spitze = new T.Mesh(new T.ConeGeometry(r, m.laenge * 0.14, 6), std({ color: lin('#e8c99a'), roughness: 0.8 })); spitze.position.y = m.laenge * 0.5; s.add(spitze);
        s.rotation.z = -Math.PI / 2; s.position.z = r; g.add(s);
      } else if (d.art === 'schaumwuerfel') {
        const k = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), std({ color: tint, roughness: 1 })); k.position.z = m.hoehe / 2; g.add(k);
      } else if (d.art === 'kabel') {
        const r = m.durchmesser / 2, pkt = [];                         // liegt leicht gewellt (Bild), Physik: gerade Kapsel
        for (let i = 0; i <= 24; i++) { const u = i / 24 - 0.5; pkt.push(new T.Vector3(u * m.laenge, Math.sin(u * 9) * 0.015, r)); }
        g.add(new T.Mesh(new T.TubeGeometry(new T.CatmullRomCurve3(pkt), 64, r, 10, false), std({ color: tint, roughness: 0.45 })));
        const stecker = new T.Mesh(new T.BoxGeometry(0.035, 0.016, 0.012), std({ color: lin('#fdfdfb'), roughness: 0.4 })); stecker.position.set(m.laenge / 2 + 0.015, pkt[24].y, 0.006); g.add(stecker);
      } else if (d.art === 'spielzeug') {
        let ga = g;
        if (d.koerper) {                                              // rollt: Bild hängt an einer Achse in der Mitte des Hüllquaders
          const achse = new T.Group(), bild = new T.Group(); achse.position.z = m.hoehe / 2; bild.position.z = -m.hoehe / 2;
          achse.add(bild); g.add(achse); g.userData.lose = { koerper: d.koerper, achse };
          ga = bild;
        }
        const k = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite * 0.86, m.hoehe * 0.55), std({ map: TEX.auto(d.farbe), roughness: 0.35 })); k.position.z = m.hoehe * 0.45; ga.add(k);
        const dach = new T.Mesh(new T.BoxGeometry(m.laenge * 0.5, m.breite * 0.8, m.hoehe * 0.35), std({ color: lin('#bfe3f2'), roughness: 0.2, metalness: 0.1 })); dach.position.set(-m.laenge * 0.05, 0, m.hoehe * 0.85); ga.add(dach);
        const rad = m.hoehe * 0.22;
        [-1, 1].forEach(sx => [-1, 1].forEach(sy => { const w = new T.Mesh(new T.CylinderGeometry(rad, rad, m.breite * 0.16, 18), std({ color: lin('#22252a'), roughness: 0.8 })); w.position.set(sx * m.laenge * 0.32, sy * m.breite * 0.45, rad); ga.add(w); }));
      } else if (d.art === 'ring') {                                  // Stapelring (Physik: 8 Kapseln im Kreis, welt.teile)
        const r = Math.min(m.dicke, m.durchmesser / 3) / 2;
        const k = new T.Mesh(new T.TorusGeometry(m.durchmesser / 2 - r, r, 16, 48), std({ color: tint, roughness: 0.4 })); k.position.z = r; g.add(k);
      } else if (d.art === 'kegel') {                                 // Kegel wie beim Kegeln (Physik: 3 Kapseln r = Ø/2, Ø/3, Ø/6)
        const r = m.durchmesser / 2, h = m.hoehe, s = h / 0.12;
        const profil = [[0, 0], [r * 0.7, 0], [r, r * 0.6], [r, r * 1.2], [r * 0.62, 0.068 * s], [r * 0.5, 0.082 * s], [r * 0.38, 0.095 * s],
          [r * 0.36, 0.105 * s], [r * 0.25, h - 0.004 * s], [0, h]].map(([x, y]) => new T.Vector2(x, y));
        const k = new T.Mesh(new T.LatheGeometry(profil, 32), std({ color: lin('#fdfdfb'), roughness: 0.3 })); k.rotation.x = Math.PI / 2; g.add(k);
        const band = new T.Mesh(new T.CylinderGeometry(r * 0.5, r * 0.53, 0.008 * s, 32), std({ color: tint, roughness: 0.3 }));
        band.rotation.x = Math.PI / 2; band.position.z = 0.08 * s; g.add(band);
      } else if (d.art === 'wuerfel_gross') {
        const k = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), std({ color: tint, roughness: 1 })); k.position.z = m.hoehe / 2; g.add(k);
      } else if (d.art === 'bauklotz') {
        const zeichen = 'MOMO'[Math.abs([...d.id].reduce((a, c) => a + c.charCodeAt(0), 0)) % 4];
        const k = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), std({ map: TEX.klotz(d.farbe, zeichen), roughness: 0.5 })); k.position.z = m.hoehe / 2; g.add(k);
      } else if (d.art === 'kissen') {
        const geo = new T.SphereGeometry(0.5, 32, 16); geo.scale(m.laenge, m.breite, m.hoehe);
        const k = new T.Mesh(geo, std({ map: TEX.stoff(d.farbe), roughness: 0.95 })); k.position.z = m.hoehe / 2; g.add(k);
      } else if (d.art === 'stuhl' || d.art === 'tisch') {
        const holz = std({ map: TEX.holz(d.farbe), roughness: 0.55 }), bein = 0.03, l = m.laenge / 2, w = m.breite / 2, h = m.hoehe, pl = d.art === 'tisch' ? 0.03 : 0.025;
        [-1, 1].forEach(sx => [-1, 1].forEach(sy => { const b = new T.Mesh(new T.BoxGeometry(bein, bein, h - pl), holz); b.position.set(sx * (l - bein / 2), sy * (w - bein / 2), (h - pl) / 2); g.add(b); }));
        const platte = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, pl), holz); platte.position.z = h - pl / 2; g.add(platte);
        if (d.art === 'stuhl') {
          const lehne = new T.Mesh(new T.BoxGeometry(0.025, m.breite, 0.4), holz); lehne.position.set(-l + 0.0125, 0, h + 0.2); g.add(lehne);
          const polster = new T.Mesh(new T.BoxGeometry(m.laenge * 0.9, m.breite * 0.9, 0.02), std({ map: TEX.stoff('#6b6f78'), roughness: 1 })); polster.position.z = h + 0.01; g.add(polster);
        }
      } else if (d.art === 'schrank') {
        const k = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), [std({ map: TEX.schrank(d.farbe), roughness: 0.6 }), std({ color: tint, roughness: 0.7 }), std({ color: tint, roughness: 0.7 }), std({ color: tint, roughness: 0.7 }), std({ color: tint, roughness: 0.7 }), std({ color: tint, roughness: 0.7 })]);
        k.material[0].map.rotation = Math.PI / 2; k.material[0].map.center.set(0.5, 0.5);
        k.position.z = m.hoehe / 2; g.add(k);
      } else if (d.art === 'wand') {
        const tex = TEX.wand(d.farbe); tex.wrapS = T.RepeatWrapping; tex.repeat.set(Math.max(1, m.breite / 2), 1);
        const tx = tex.clone(); tx.needsUpdate = true; tx.rotation = Math.PI / 2; tx.center.set(0.5, 0.5);
        const k = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), [std({ map: tx, roughness: 0.95 }), std({ map: tx, roughness: 0.95 }), std({ color: tint, roughness: 0.95 }), std({ color: tint, roughness: 0.95 }), std({ color: tint, roughness: 0.95 }), std({ color: tint, roughness: 0.95 })]);
        k.position.z = m.hoehe / 2; g.add(k);
      } else if (d.art === 'rasen' || d.art === 'weg' || d.art === 'absatz') {
        const tex = d.art === 'rasen' ? TEX.wiese() : TEX.beton(); tex.wrapS = tex.wrapT = T.RepeatWrapping; tex.repeat.set(m.laenge * 1.5, m.breite * 1.5);
        const k = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), std({ map: tex, color: d.art === 'rasen' ? new T.Color(1, 1, 1) : tint.clone().lerp(new T.Color(1, 1, 1), 0.4), roughness: d.art === 'rasen' ? 1 : 0.85 }));
        k.position.z = m.hoehe / 2; k.receiveShadow = true; g.add(k);
        if (d.art === 'rasen') {                                       // ein paar Halme am Rand, damit es nicht wie ein Teppich aussieht
          const z = zufall(m.laenge * 100 | 0), halm = std({ color: lin('#4f7d2f'), roughness: 1 }), geo = new T.ConeGeometry(0.004, 0.035, 3); geo.rotateX(Math.PI / 2); geo.translate(0, 0, 0.0175);
          const n = Math.min(400, (m.laenge * m.breite * 120) | 0), im = new T.InstancedMesh(geo, halm, n), M = new T.Matrix4();
          for (let i = 0; i < n; i++) { M.makeRotationZ(z() * 6.28).setPosition((z() - 0.5) * m.laenge, (z() - 0.5) * m.breite, m.hoehe); im.setMatrixAt(i, M); }
          g.add(im);
        }
      } else if ((d.art === 'huegel' || d.art === 'kies') && d.feld) {   // Höhenfeld wie die Physik (welt.py hoehen_feld)
        const [nx, ny] = d.feld.n, geo = new T.PlaneGeometry(m.laenge, m.breite, nx - 1, ny - 1), p = geo.attributes.position;
        for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {         // PlaneGeometry: Zeile 0 oben (+y), Feld: Zeile 0 bei −y
          p.setZ((ny - 1 - j) * nx + i, d.feld.z[j * nx + i] + 0.0015);
        }
        geo.computeVertexNormals();
        const lader = this._tex = this._tex || new T.TextureLoader(), wdh = d.art === 'kies' ? 1.2 : 0.25;    // Fototexturen wie der Boden draußen
        const foto = k_ => { const x = lader.load('/studio/raum/tex/' + (d.art === 'kies' ? 'gravel_floor' : 'aerial_grass_rock') + '_' + k_ + '_1k.jpg'); x.wrapS = x.wrapT = T.RepeatWrapping; x.repeat.set(m.laenge * wdh, m.breite * wdh); x.anisotropy = 8; return x; };
        const karte = foto('diff'); karte.encoding = T.sRGBEncoding;
        const k = new T.Mesh(geo, std({ map: karte, normalMap: foto('nor_gl'), roughnessMap: foto('rough'), roughness: 1 }));
        k.receiveShadow = true; g.add(k);
        if (d.art === 'kies' && false) {                               // (Steinchen zeigt die Fototextur)
          const z = zufall(m.laenge * 1000 | 0), n = Math.min(600, (m.laenge * m.breite * 500) | 0);
          const im = new T.InstancedMesh(new T.IcosahedronGeometry(0.006, 0), std({ color: tint, roughness: 0.9, flatShading: true }), n), M = new T.Matrix4(), farbe = new T.Color();
          for (let q = 0; q < n; q++) {
            const u = z(), v = z(), i = Math.min(nx - 1, Math.round(u * (nx - 1))), j = Math.min(ny - 1, Math.round(v * (ny - 1)));
            M.makeRotationZ(z() * 6.28).scale(new T.Vector3(1 + z(), 1 + z(), 0.7)).setPosition((u - 0.5) * m.laenge, (v - 0.5) * m.breite, d.feld.z[j * nx + i] + 0.002);
            im.setMatrixAt(q, M); im.setColorAt(q, farbe.copy(tint).multiplyScalar(0.75 + z() * 0.5));
          }
          g.add(im);
        }
      } else if (d.art === 'pfuetze') {                                // Wasser spiegelt: Momo sieht sich darin
        const geo = new T.CircleGeometry(0.5, 40); geo.scale(m.laenge, m.breite, 1);
        const w = new Spiegel(geo, 0.55, 0x9fb4c0); w.position.z = m.hoehe + 0.0005; g.add(w);
        const rand = new T.Mesh(new T.RingGeometry(0.47, 0.5, 40), std({ color: lin('#4b4237'), roughness: 1, transparent: true, opacity: 0.5 })); rand.geometry.scale(m.laenge, m.breite, 1); rand.position.z = m.hoehe + 0.0003; g.add(rand);
      } else if (d.art === 'bank') {
        const holz = std({ map: TEX.holz('#b08a5e'), roughness: 0.6 }), metall = std({ color: lin('#2b2d31'), roughness: 0.45, metalness: 0.6 }), b = 0.06, l = m.laenge / 2, w = m.breite / 2, h = m.hoehe, pl = 0.04;
        [-1, 1].forEach(sx => [-1, 1].forEach(sy => { const k = new T.Mesh(new T.BoxGeometry(b, b, h - pl), metall); k.position.set(sx * (l - b / 2), sy * (w - b / 2), (h - pl) / 2); k.castShadow = true; g.add(k); }));
        for (let i = 0; i < 4; i++) { const latte = new T.Mesh(new T.BoxGeometry(m.laenge / 4 - 0.008, m.breite, pl), holz); latte.position.set(-l + (i + 0.5) * m.laenge / 4, 0, h - pl / 2); latte.castShadow = true; g.add(latte); }
        for (let i = 0; i < 3; i++) { const latte = new T.Mesh(new T.BoxGeometry(0.04, m.breite, 0.11), holz); latte.position.set(-l + 0.02, 0, h + 0.06 + i * 0.13); latte.castShadow = true; g.add(latte); }
      } else if (d.art === 'baum') {
        const r = m.durchmesser / 2, h = m.hoehe, stamm = new T.Mesh(new T.CylinderGeometry(r * 0.8, r, h, 16), std({ map: TEX.holz('#6b4f36'), roughness: 1 }));
        stamm.rotation.x = Math.PI / 2; stamm.position.z = h / 2; stamm.castShadow = true; g.add(stamm);
        const z = zufall(7), laub = [lin('#3f8a45'), lin('#4f9d50'), lin('#357a3d')];
        for (let k = 0; k < 4; k++) { const kr = new T.Mesh(new T.IcosahedronGeometry(0.5 + z() * 0.35, 1), std({ color: laub[k % 3], roughness: 1, flatShading: true })); kr.position.set(z() * 0.5 - 0.25, z() * 0.5 - 0.25, h + 0.1 + k * 0.28); kr.castShadow = true; g.add(kr); }
      } else if (d.art === 'spiegel' || d.art === 'glas') {
        const glas = d.art === 'glas', rahmenB = glas ? 0.04 : 0.025, rahmen = std({ color: glas ? lin('#9aa0a6') : lin('#3a3d44'), roughness: 0.4, metalness: glas ? 0.6 : 0.1 });
        const fl = new Spiegel(new T.PlaneGeometry(m.breite - 2 * rahmenB, m.hoehe - 2 * rahmenB), glas ? 0.18 : 1.0, glas ? 0xd8eef5 : 0xe8ecef);
        fl.rotation.set(Math.PI / 2, Math.PI / 2, 0); fl.position.set(m.laenge / 2 + 0.001, 0, m.hoehe / 2); g.add(fl);    // Fläche schaut in +x (lokal)
        if (glas) { const hinten = new Spiegel(new T.PlaneGeometry(m.breite - 2 * rahmenB, m.hoehe - 2 * rahmenB), 0.18, 0xd8eef5); hinten.rotation.set(Math.PI / 2, -Math.PI / 2, 0); hinten.position.set(-m.laenge / 2 - 0.001, 0, m.hoehe / 2); g.add(hinten); }
        else { const rueck = new T.Mesh(new T.BoxGeometry(m.laenge, m.breite, m.hoehe), std({ color: lin('#3a3d44'), roughness: 0.7 })); rueck.position.set(-0.0015, 0, m.hoehe / 2); rueck.scale.x = 0.9; g.add(rueck); }
        [[0, m.breite / 2 - rahmenB / 2, m.hoehe / 2, m.hoehe], [0, -m.breite / 2 + rahmenB / 2, m.hoehe / 2, m.hoehe]].forEach(([x, y, z, hh]) => { const r = new T.Mesh(new T.BoxGeometry(m.laenge + 0.004, rahmenB, hh), rahmen); r.position.set(x, y, z); g.add(r); });
        [rahmenB / 2, m.hoehe - rahmenB / 2].forEach(z => { const r = new T.Mesh(new T.BoxGeometry(m.laenge + 0.004, m.breite, rahmenB), rahmen); r.position.set(0, 0, z); g.add(r); });
        if (glas) { const griff = new T.Mesh(new T.CylinderGeometry(0.01, 0.01, 0.3, 12), rahmen); griff.position.set(m.laenge / 2 + 0.03, m.breite / 2 - 0.12, 1.0); g.add(griff); }
      }
      g.position.set(d.pos[0], d.pos[1], 0);
      g.rotation.z = d.drehung * Math.PI / 180;
      g.userData.radius = Math.max(m.laenge || m.durchmesser || 0.1, m.breite || m.durchmesser || 0.1) * 0.62 + 0.04;
      g.traverse(o => { o.castShadow = !o.userData.spiegel && d.art !== 'glas'; o.receiveShadow = !o.userData.spiegel; o.userData.ding = d.id; });
      return g;
    }

    weltZeigen(dinge) {
      const gewaehlt = this.gewaehlt, bekannt = new Set(Object.keys(this.dinge));
      this.tc.detach();
      this.dingeGruppe.clear();
      this.dinge = {};
      for (const d of dinge) {
        const g = this._ding(d);
        this.dingeGruppe.add(g);
        this.dinge[d.id] = g;
        if (!bekannt.has(d.id) && bekannt.size + dinge.length > 0 && this._weltGezeigt && window.gsap && !ruhig()) {      // neuer Gegenstand fällt herein
          gsap.from(g.position, { z: 0.35, duration: 0.55, ease: 'bounce.out' }); gsap.from(g.scale, { x: 0.6, y: 0.6, z: 0.6, duration: 0.35, ease: 'back.out(2)' });
        }
      }
      this._weltGezeigt = true;
      if (gewaehlt && this.dinge[gewaehlt]) this.waehlen(gewaehlt); else this.waehlen(null);
    }

    waehlen(id, modus) {
      this.gewaehlt = id && this.dinge[id] ? id : null;
      this.ring.visible = !!this.gewaehlt;
      if (this.gewaehlt) {
        const g = this.dinge[id];
        this.tc.attach(g); if (modus) this.werkzeug(modus);
        g.add(this.ring); this.ring.scale.setScalar(g.userData.radius);
      } else { this.tc.detach(); this.sz.add(this.ring); }
    }

    werkzeug(modus) {                                                // 'translate' (waagerecht) oder 'rotate' (um z)
      this.tc.setMode(modus);
      this.tc.showX = this.tc.showY = modus === 'translate';
      this.tc.showZ = modus === 'rotate';
    }

    _klick(e) {
      const b = this.r.domElement.getBoundingClientRect();
      this.ray.setFromCamera({ x: (e.clientX - b.left) / b.width * 2 - 1, y: -(e.clientY - b.top) / b.height * 2 + 1 }, this.cam);
      const t = this.ray.intersectObjects(this.dingeGruppe.children, true).find(x => x.object.userData.ding);
      if (this.beimWaehlen) this.beimWaehlen(t ? t.object.userData.ding : null);
    }

    heim() {                                                           // Kamera zurück zu Momo (Standardblick)
      const k = this.koerper[this.rumpf], p = k ? k.position : { x: 0, y: 0 };
      let w = 0; if (k) { const v = new T.Vector3(1, 0, 0).applyQuaternion(k.quaternion); w = Math.atan2(v.y, v.x); }   // Blickrichtung von Momo
      // schräg hinter und über Momo, Blick in Laufrichtung; steht dort ein Möbel, eine andere Seite nehmen (sonst Kamera im Sofa)
      const ziel = { x: p.x + Math.cos(w) * 0.3, y: p.y + Math.sin(w) * 0.3, z: 0.22 }, abst = 1.3, hoch = 0.85;
      const von = new T.Vector3(p.x, p.y, 0.3), ray = new T.Raycaster(), hind = this.raumGruppe.children.filter(o => !o.isMesh || !(o.geometry && o.geometry.type === 'SphereGeometry'));
      let cam = null, best = null;
      for (const d of [0.32, -0.32, 0.9, -0.9, 1.5, -1.5, 2.2, -2.2, Math.PI]) {
        const a = w + Math.PI + d, c = new T.Vector3(p.x + Math.cos(a) * abst, p.y + Math.sin(a) * abst, hoch), dir = c.clone().sub(von), len = dir.length();
        ray.set(von, dir.normalize()); ray.far = len + 0.15;
        const h = ray.intersectObjects(hind, true).filter(x => x.object.visible && x.object.name !== 'boden')[0];
        if (!h) { cam = c; break; }
        if (!best || h.distance > best.d) best = { d: h.distance, a };
      }
      if (!cam) { const r = Math.max(0.45, best.d - 0.15) / abst; cam = new T.Vector3(p.x + Math.cos(best.a) * abst * r, p.y + Math.sin(best.a) * abst * r, 0.3 + (hoch - 0.3) * r); }
      cam = { x: cam.x, y: cam.y, z: cam.z };
      if (window.gsap && !ruhig()) { gsap.to(this.orbit.target, Object.assign({ duration: 0.6, ease: 'power2.inOut' }, ziel)); gsap.to(this.cam.position, Object.assign({ duration: 0.6, ease: 'power2.inOut' }, cam)); }
      else { this.orbit.target.set(ziel.x, ziel.y, ziel.z); this.cam.position.set(cam.x, cam.y, cam.z); }
    }

    ansicht(art) {
      const t = this.orbit.target, d = this.cam.position.distanceTo(t);
      const v = { vorn: [1, 0, 0.18], seite: [0, -1, 0.18], oben: [0.001, 0, 1], schraeg: [0.78, -0.42, 0.24], gesicht: [1, -0.12, 0.1] }[art] || [0.78, -0.42, 0.24];
      const n = new T.Vector3(...v).normalize().multiplyScalar(art === 'gesicht' ? 0.62 : d);
      const z = art === 'gesicht' ? 0.38 : t.z;
      if (window.gsap && !ruhig()) {
        gsap.to(this.cam.position, { x: t.x + n.x, y: t.y + n.y, z: z + n.z, duration: 0.7, ease: 'power2.inOut' });
        gsap.to(t, { z, duration: 0.7, ease: 'power2.inOut' });
      } else { t.z = z; this.cam.position.set(t.x + n.x, t.y + n.y, z + n.z); }
    }
  }

  window.Szene3D = Szene3D;
  window.MomoAusdruecke = ['neutral', 'froh', 'traurig', 'wuetend', 'staunen', 'verliebt', 'zwinkern', 'muede', 'schlaf', 'denken', 'angst', 'verlegen', 'ernst'];
})();
