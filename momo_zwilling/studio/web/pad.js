/* pad.js – Eingabe für das Momo-Studio: Xbox-Controller (Bluetooth oder USB), Tastatur und die Knüppel auf dem Bildschirm.
   Browser-Gamepad-API, „standard mapping“. Der Controller wird einmal in den macOS-Einstellungen unter Bluetooth gekoppelt;
   der Browser meldet ihn erst, nachdem auf dem Controller eine Taste gedrückt wurde (Schutz der Privatsphäre).

   Belegung ohne Umschalten:
     linker Knüppel   laufen (vor, zurück, seitwärts)
     rechter Knüppel links/rechts: Momo dreht sich, stufenlos; hoch/runter: Kopf nicken
                      rechten Knüppel gedrückt halten (RS): links/rechts schaut nur der Kopf, der Körper dreht nicht
                      ohne Laufprogramm (Posen-Modus) dreht rechter Stick links/rechts bzw. Pfeil links/rechts den Kopf
     LT / RT          linken / rechten Arm heben, stufenlos
     LB / RB          gehalten: linke / rechte Hand öffnen (loslassen greift); kurz angetippt: winken
     Steuerkreuz      links/rechts Kopf neigen, hoch/runter Antennen hoch/anlegen
     A B X Y          vier Lieblingsgesten (im Studio belegbar)    Menü-Taste: Pause
   Tastatur, wenn kein Eingabefeld aktiv ist: W A S D laufen, Pfeile links/rechts drehen (mit Umschalt: nur Kopf), hoch/runter nicken, Q/E Kopf neigen, R/F Antennen, G/H Arm links/rechts
   heben, V/N Hand links/rechts (halten öffnet, antippen winkt), 1 2 3 4 = A B X Y, Leertaste Pause, T (halten) werfen.
   Am Gerät gilt bis zur Freigabe die alte Belegung (controller.py, Y = Musik aus). */
(function () {
  const TOT = 0.06;                                     // Totzone der Knüppel
  const TIPP_MS = 300;                                  // LB/RB kürzer gedrückt: winken
  const ANTENNE_UNTEN = -0.22;                          // wie sim.py
  const zustand = { verbunden: false, name: '', tasten: {}, lt: 0, rt: 0, vx: 0, vy: 0, wz: 0, quelle: 'keine', letzte: null,
                    kn: [0, 0, 0, 0], kopf: [0, 0, 0], arme: [0, 0], haende: [false, false], antennen: 0, dreht: false };
  const virtuell = { lx: 0, ly: 0, rx: 0, ry: 0 };      // Knüppel auf dem Bildschirm (−1 … 1, y nach unten positiv wie am Controller)
  let zuletzt = '', zuletztZeit = 0, vorher = [];
  const handSeit = [0, 0];
  const tasten = new Set();
  const post = (url, k) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(k) }).catch(() => {});
  const tot = v => Math.abs(v) < TOT ? 0 : (v - Math.sign(v) * TOT) / (1 - TOT);
  const r2 = v => Math.round(v * 100) / 100;
  const RUHE = JSON.stringify({ vx: 0, vy: 0, wz: 0, lt: 0, rt: 0 });

  function taste(teil) {
    zustand.letzte = { teil, t: performance.now() };
    post('/api/taste', { teil });
  }

  function schicken(e) {
    const jetzt = performance.now(), text = JSON.stringify(e);
    const ruhe = text === RUHE;
    if (text !== zuletzt || (!ruhe && jetzt - zuletztZeit > 250)) {
      if (jetzt - zuletztZeit < 45 && !ruhe) return;                  // höchstens ~20 je Sekunde
      zuletzt = text; zuletztZeit = jetzt;
      post('/api/eingabe', e);
    }
  }

  /* Hand: gedrückt seit (ms) merken; beim Loslassen nach kurzem Druck winken, nach langem greifen (Hand schließt) */
  function hand(i, an, jetzt) {
    if (an && !handSeit[i]) handSeit[i] = jetzt;
    if (!an && handSeit[i]) {
      if (jetzt - handSeit[i] < TIPP_MS) taste(i === 0 ? 'WL' : 'WR');
      handSeit[i] = 0;
    }
    return an && jetzt - handSeit[i] >= TIPP_MS;                    // offen erst nach dem Antipp-Fenster
  }

  function schleife() {
    requestAnimationFrame(schleife);
    const jetzt = performance.now();
    const pads = navigator.getGamepads ? [...navigator.getGamepads()].filter(Boolean) : [];
    const p = pads.find(x => x.mapping === 'standard') || pads[0];
    zustand.verbunden = !!p;
    zustand.name = p ? p.id.replace(/\(.*?\)/g, '').trim() : '';
    const t = c => tasten.has(c) ? 1 : 0;
    let k = [t('KeyD') - t('KeyA'), t('KeyS') - t('KeyW'), t('ArrowRight') - t('ArrowLeft'), t('ArrowDown') - t('ArrowUp')];
    let armL = t('KeyG'), armR = t('KeyH'), neigen = t('KeyQ') - t('KeyE'), ant = t('KeyR') ? 1 : t('KeyF') ? ANTENNE_UNTEN : 0;
    let handL = t('KeyV') > 0, handR = t('KeyN') > 0, nurKopf = t('ShiftLeft') || t('ShiftRight');
    let quelle = k.some(v => v) || armL || armR || neigen || ant || handL || handR ? 'tastatur' : 'keine';
    if (quelle === 'keine' && (virtuell.lx || virtuell.ly || virtuell.rx || virtuell.ry)) { k = [virtuell.lx, virtuell.ly, virtuell.rx, virtuell.ry]; quelle = 'bildschirm'; }
    if (p) {
      const a = p.axes.map(tot);
      const b = p.buttons.map(x => (typeof x === 'object' ? x.value || (x.pressed ? 1 : 0) : x));
      zustand.lt = b[6] || 0; zustand.rt = b[7] || 0;
      if (quelle === 'keine') {
        k = [a[0] || 0, a[1] || 0, a[2] || 0, a[3] || 0];
        armL = zustand.lt; armR = zustand.rt;
        handL = b[4] > 0.5; handR = b[5] > 0.5; nurKopf = b[11] > 0.5;
        neigen = (b[14] > 0.5 ? 1 : 0) - (b[15] > 0.5 ? 1 : 0);
        ant = b[12] > 0.5 ? 1 : b[13] > 0.5 ? ANTENNE_UNTEN : 0;
        quelle = 'controller';
      }
      b.forEach((v, i) => {
        const an = v > 0.5, war = vorher[i] > 0.5;
        zustand.tasten[i] = an;
        if (i === 10 && an !== war) werfen(an, jetzt);                 // linker Stick gedrückt: Spielzeug zuwerfen
        if (!an || war) return;
        if (i <= 3) taste(['A', 'B', 'X', 'Y'][i]);
        else if (i === 9) taste('MN');
      });
      vorher = b;
    }
    k = k.map(v => Math.max(-1, Math.min(1, v)));
    // Rechter Knüppel links/rechts dreht Momo direkt und stufenlos (die Fahrkurve in sim.py macht Totzone und Expo);
    // mit gedrücktem RS (Tastatur: Umschalt) schaut stattdessen nur der Kopf zur Seite.
    const wz = nurKopf ? 0 : -k[2];
    zustand.dreht = wz !== 0;
    const offenL = hand(0, handL, jetzt), offenR = hand(1, handR, jetzt);
    zustand.quelle = quelle; zustand.kn = k;
    zustand.kopf = [nurKopf ? r2(-k[2]) : 0, r2(-k[3]), neigen];
    zustand.arme = [r2(armL), r2(armR)]; zustand.haende = [offenL, offenR]; zustand.antennen = ant;
    const e = { vx: r2(-k[1]), vy: r2(-k[0]), wz: r2(wz), lt: ant, rt: ant };
    if (zustand.kopf.some(v => v)) e.kopf = zustand.kopf;
    if (armL || armR || offenL || offenR) e.arme = { l: { hoch: r2(armL), greifer: offenL ? 1 : 0 }, r: { hoch: r2(armR), greifer: offenR ? 1 : 0 } };
    zustand.vx = e.vx; zustand.vy = e.vy; zustand.wz = e.wz;
    schicken(e);
  }

  // Unreals Browser setzt unter Windows nur windows_key_code, nicht den Scancode: dort ist ev.code leer. Darum aus keyCode ableiten.
  const VK = { 16: 'ShiftLeft', 32: 'Space', 37: 'ArrowLeft', 38: 'ArrowUp', 39: 'ArrowRight', 40: 'ArrowDown' };
  const code = ev => ev.code || VK[ev.keyCode] || (ev.keyCode >= 65 && ev.keyCode <= 90 ? 'Key' + String.fromCharCode(ev.keyCode)
    : ev.keyCode >= 48 && ev.keyCode <= 57 ? 'Digit' + (ev.keyCode - 48) : '');
  const TASTEN = ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE', 'KeyR', 'KeyF', 'KeyG', 'KeyH', 'KeyV', 'KeyN', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'ShiftLeft', 'ShiftRight'];
  addEventListener('keydown', ev => {
    if (/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || '') || ev.metaKey || ev.ctrlKey) return;
    if (!location.hash.startsWith('#steuern') && !location.hash.startsWith('#training') && location.hash) return;
    if (TASTEN.includes(code(ev))) { tasten.add(code(ev)); ev.preventDefault(); }
    else if (code(ev) === 'Space' && !ev.repeat) { taste('MN'); ev.preventDefault(); }
    else if (['Digit1', 'Digit2', 'Digit3', 'Digit4'].includes(code(ev)) && !ev.repeat) taste(['A', 'B', 'X', 'Y'][+code(ev).slice(5) - 1]);
  });
  const tippt = ev => /INPUT|TEXTAREA|SELECT/.test((ev.target || {}).tagName || '');
  addEventListener('keyup', ev => { if (code(ev) === 'KeyT' && !tippt(ev)) werfen(false, performance.now()); tasten.delete(code(ev)); });
  addEventListener('keydown', ev => { if (code(ev) === 'KeyT' && !ev.repeat && !tippt(ev)) werfen(true, performance.now()); });
  addEventListener('blur', () => tasten.clear());

  // Einstellungen → Controller → Testen: kurzes Rütteln, falls der Controller es kann (Gamepad-API „dual-rumble“)
  function ruetteln() {
    const p = navigator.getGamepads ? [...navigator.getGamepads()].find(Boolean) : null;
    const v = p && p.vibrationActuator;
    if (!v || !v.playEffect) return Promise.resolve(false);
    return v.playEffect('dual-rumble', { duration: 400, strongMagnitude: 0.8, weakMagnitude: 0.6 }).then(() => true, () => false);
  }
  // Werfen: linken Stick drücken (Tastatur T) und halten,
  // beim Loslassen fliegt das gewählte oder nächste Spielzeug zu Momo; je länger gehalten (bis 1,2 s), desto kräftiger
  let wurfSeit = 0;
  function werfen(an, jetzt) {
    if (an) { wurfSeit = jetzt; return; }
    if (!wurfSeit) return;
    const staerke = Math.min(1, (jetzt - wurfSeit) / 1200);
    wurfSeit = 0;
    const gew = window.S_gewaehlt ? window.S_gewaehlt() : null;
    post('/api/ding/werfen', gew ? { staerke, id: gew } : { staerke });
  }

  window.MomoPad = { zustand, virtuell, taste, ruetteln, zuordnen() {}, start() { requestAnimationFrame(schleife); } };
})();
