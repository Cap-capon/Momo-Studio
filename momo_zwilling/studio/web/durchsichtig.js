/* Momo-Studio eingebettet in die Unreal-App (?durchsichtig=1).
   Die Seite liegt über dem ganzen App-Fenster und sieht aus wie das Browser-Studio. Wo sonst das 3D-Bild ist (.ansicht), ist sie
   durchsichtig: Unreal zeichnet dahinter. Dieses Skript schneidet das Loch in den Seitenhintergrund (CSS-Variable --loch) und meldet
   die Lage der Ansicht in CSS-Pixeln an GET /api/app/ansicht?x=&y=&b=&h=&fb=&fh=&dpr= (b=h=0: keine Ansicht auf dieser Seite).
   Der Dienst reicht sie über den Unreal-Strom als {"ansicht": {...}} weiter, Unreal richtet die Kamera danach aus.
   Ziehen und Mausrad auf der freien Fläche der Ansicht gehen als {"maus": …} ebenso an Unreal: auf einem Gegenstand verschiebt
   Unreal ihn (und meldet es über window.momoDing zurück), sonst dreht es die Kamera. */
(function () {
  'use strict';
  if (!window.MOMO_DURCHSICHTIG) return;
  const de = document.documentElement;
  let gemeldet = '', geplant = false;

  function rundRechteck(x, y, b, h, r) {
    r = Math.max(0, Math.min(r, b / 2, h / 2));
    return `M${x + r} ${y}H${x + b - r}A${r} ${r} 0 0 1 ${x + b} ${y + r}V${y + h - r}A${r} ${r} 0 0 1 ${x + b - r} ${y + h}` +
           `H${x + r}A${r} ${r} 0 0 1 ${x} ${y + h - r}V${y + r}A${r} ${r} 0 0 1 ${x + r} ${y}Z`;
  }

  function melden(x, y, b, h, W, H) {
    const s = [x, y, b, h, W, H].join(',');
    if (s === gemeldet) return;
    gemeldet = s;
    const q = new URLSearchParams({ x, y, b, h, fb: W, fh: H, dpr: window.devicePixelRatio || 1 });
    fetch('/api/app/ansicht?' + q, { cache: 'no-store' }).catch(() => { gemeldet = ''; });
  }

  function messen() {
    geplant = false;
    const W = window.innerWidth, H = window.innerHeight;
    const a = document.querySelector('.ansicht');
    const r = a && a.getBoundingClientRect();
    if (!r || r.width < 2 || r.height < 2) {                       // Seite ohne 3D-Ansicht: Hintergrund ganz zu
      de.style.setProperty('--loch', 'none');
      return melden(0, 0, 0, 0, W, H);
    }
    const x = Math.round(r.left), y = Math.round(r.top), b = Math.round(r.width), h = Math.round(r.height);
    const rad = parseFloat(getComputedStyle(a).borderTopLeftRadius) || 0;
    de.style.setProperty('--loch', `path(evenodd, "M0 0H${W}V${H}H0Z${rundRechteck(x, y, b, h, rad)}")`);
    melden(x, y, b, h, W, H);
  }

  // Maus in der Ansicht: die Seite liegt über Unreal und fängt sie ab. Ziehen und Rad auf der freien Fläche (nicht auf Knöpfen)
  // gehen darum an /api/app/maus, Unreal dreht und zoomt damit die Kamera. Gesammelt je Bild, damit es flüssig bleibt.
  let zug = null, sammel = { dx: 0, dy: 0 }, rad = 0, sendePlan = false;
  // nacheinander senden: der Dienst beantwortet Anfragen parallel, sonst überholt ein „ziehen“ das „druck“ und dreht die
  // Kamera, statt den Gegenstand zu nehmen
  let kette = Promise.resolve();
  const senden = q => { kette = kette.then(() => fetch('/api/app/maus?' + new URLSearchParams(q), { cache: 'no-store' })).catch(() => {}); };
  function abschicken() {
    sendePlan = false;
    if (zug && (sammel.dx || sammel.dy)) { senden({ art: 'ziehen', dx: sammel.dx, dy: sammel.dy, x: zug.x, y: zug.y, knopf: zug.knopf }); sammel = { dx: 0, dy: 0 }; }
    if (rad) { senden({ art: 'rad', d: rad }); rad = 0; }
  }
  const spaeter = () => { if (!sendePlan) { sendePlan = true; requestAnimationFrame(abschicken); } };
  const freieFlaeche = e => { const a = document.querySelector('.ansicht'); return a && e.target === a ? a : null; };
  document.addEventListener('pointerdown', e => {
    const a = freieFlaeche(e); if (!a) return;
    zug = { knopf: e.button, id: e.pointerId, x: e.clientX, y: e.clientY };
    senden({ art: 'druck', x: e.clientX, y: e.clientY, knopf: e.button });   // Unreal prüft, ob ein Gegenstand getroffen ist
    a.setPointerCapture(e.pointerId); e.preventDefault();
  });
  document.addEventListener('pointermove', e => {
    if (!zug || e.pointerId !== zug.id) return;
    sammel.dx += e.clientX - zug.x; sammel.dy += e.clientY - zug.y; zug.x = e.clientX; zug.y = e.clientY; spaeter();
  });
  const loslassen = e => { if (zug && e.pointerId === zug.id) { abschicken(); senden({ art: 'los', knopf: zug.knopf }); zug = null; } };
  document.addEventListener('pointerup', loslassen);
  document.addEventListener('pointercancel', loslassen);
  document.addEventListener('wheel', e => { if (freieFlaeche(e)) { rad += e.deltaY; spaeter(); e.preventDefault(); } }, { passive: false });
  document.addEventListener('contextmenu', e => { if (freieFlaeche(e)) e.preventDefault(); });
  // Doppelklick auf die freie Fläche: Kamera zurück vor Momo und wieder mitlaufen
  document.addEventListener('dblclick', e => { if (freieFlaeche(e)) { senden({ art: 'heim' }); if (window.momoFolgen) window.momoFolgen(true); } });

  const planen = () => { if (!geplant) { geplant = true; requestAnimationFrame(messen); } };
  window.addEventListener('resize', planen);
  window.addEventListener('scroll', planen, true);
  new ResizeObserver(planen).observe(document.body);
  new MutationObserver(planen).observe(document.body, { childList: true, subtree: true });
  setInterval(planen, 1000);                                       // Sicherheitsnetz (Schriften geladen, Übergänge)
  planen();
})();
