/* momo.js – gemeinsamer Rahmen aller Seiten der Live-Ansicht (Aussehen: momo.css, Kopf: kopf.js, Icons: icons.js).
   Baut links Momos Leiste: sein Kopf in 3D (zeigt live seinen Zustand), darunter die Seiten mit Icon, unten hell/dunkel und
   Abmelden. Im Kopf jeder Seite stehen ihr Name, ein Satz, was man dort sieht, und die Lage: Momos Uhrzeit und sein WLAN.
   Zustand, Ereignisse, Uhr und WLAN kommen alle 2 s aus /puls.json (eine kleine Antwort, keine Dauerverbindung).
   Alles ist Zugabe: ohne diese Datei bleiben die Seiten lesbar (dann ohne Leiste). */
(function () {
  const ruhig = matchMedia('(prefers-reduced-motion: reduce)').matches, ic = window.momoIcon || (() => '');
  const SEITEN = [['/', 'Live', 'scan-eye', 'Was Momo gerade sieht, hört und denkt.'],
    ['/kommunikation', 'Gespräche', 'messages-square', 'Was er hört, was er sagt und was er im Internet nachschlägt.'],
    ['/vital', 'Körper', 'heart-pulse', 'Wie es Momo geht: Strom, Speicher, Wärme und Netz.'],
    ['/statistik', 'Statistik', 'chart-column', 'Wie viel Momo tut, was seine Modelle verbrauchen und wie gut sein Netz ist.'],
    ['/wiki', 'Gedächtnis', 'brain', 'Was Momo gelernt hat und wie es zusammenhängt.'],
    ['/controller', 'Controller', 'gamepad-2', 'Xbox-Controller koppeln und sehen, was welche Taste tut.'],
    ['/gelenke', 'Gelenke', 'bot', 'Servos anlernen: welches Gelenk welches ist, Nullstellung und wie weit es gehen darf.'],
    ['/bewegung', 'Bewegung', 'activity', 'Wie Momo läuft: Tempo, Sicherheit, Akku und wie gleichmäßig das Rückenmark rechnet.'],
    ['/lage', 'Lagesensor', 'gauge', 'Wie Momo liegt: Neigung live, Sensor kalibrieren, Einbaulage und Fußschalter prüfen.'],
    ['/gesten', 'Gesten', 'sparkles', 'Momo nicken, winken, Hallo sagen oder die Hand geben lassen.'],
    ['/einstellungen', 'Einstellungen', 'sliders-horizontal', 'Konto, Sprachmodelle, Verhalten, Netz und Sicherung.']];
  const hier = SEITEN.find(s => s[0] === location.pathname);
  const el = (t, k, h) => { const d = document.createElement(t); if (k) d.className = k; if (h != null) d.innerHTML = h; return d; };
  const wurzel = document.documentElement;

  /* ---- Leiste ---- */
  const seite = el('aside'); seite.id = 'momo-seite'; seite.setAttribute('aria-label', 'Momo');
  const kopfHalter = el('div'); kopfHalter.id = 'momo-kopf'; seite.appendChild(kopfHalter);
  const wer = el('div', 'ms-wer', '<b>Momo</b><span id="momo-zustand" aria-live="polite">&nbsp;</span>'); seite.appendChild(wer);
  const nav = el('nav', 'ms-nav'); nav.setAttribute('aria-label', 'Seiten');
  SEITEN.forEach(([ziel, name, icon]) => { const a = el('a', '', ic(icon, 20) + '<span>' + name + '</span>'); a.href = ziel; a.setAttribute('aria-label', name); if (hier && hier[0] === ziel) a.setAttribute('aria-current', 'page'); nav.appendChild(a); });
  seite.appendChild(nav);
  /* Aus / An: sicherer Weg ohne Stimme. Schickt denselben Satz, den man ihm auch sagen kann. */
  const schalter = el('button', 'ms-schalter'); schalter.type = 'button'; schalter.dataset.aus = '0';
  const schalterZeigen = aus => { schalter.dataset.aus = aus ? '1' : '0'; schalter.innerHTML = ic('power', 18) + '<span>' + (aus ? 'Momo einschalten' : 'Momo ausschalten') + '</span>'; schalter.setAttribute('aria-label', aus ? 'Momo einschalten' : 'Momo ausschalten'); };
  schalterZeigen(false);
  schalter.addEventListener('click', () => { const aus = schalter.dataset.aus === '1'; schalter.disabled = true;
    fetch('/frage', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: aus ? 'Hallo Momo' : 'Momo, schalt dich aus', art: 'sagen' }) })
      .then(() => setTimeout(() => { schalter.disabled = false; frag(); }, 900)).catch(() => { schalter.disabled = false; }); });
  seite.appendChild(schalter);
  const unten = el('div', 'ms-unten'), thema = el('button'); thema.type = 'button'; thema.id = 'momo-thema';
  const aus = el('a', '', ic('log-out', 18) + '<span>Abmelden</span>'); aus.href = '/abmelden'; aus.setAttribute('aria-label', 'Abmelden');
  unten.appendChild(thema); unten.appendChild(aus); seite.appendChild(unten);
  document.body.insertBefore(seite, document.body.firstChild); wurzel.classList.add('momo');

  /* hell / dunkel: gleiche Merkstelle wie bisher (localStorage momo_design), Seiten zeichnen ihre Bilder beim Wechsel neu */
  const dunkel = () => wurzel.dataset.design ? wurzel.dataset.design === 'dunkel' : matchMedia('(prefers-color-scheme: dark)').matches;
  const themaZeigen = () => { wurzel.dataset.ist = dunkel() ? 'dunkel' : 'hell'; thema.innerHTML = ic(dunkel() ? 'sun' : 'moon', 18) + '<span>' + (dunkel() ? 'Hell' : 'Dunkel') + '</span>'; thema.setAttribute('aria-label', dunkel() ? 'Helle Ansicht' : 'Dunkle Ansicht'); };
  thema.addEventListener('click', () => { const n = dunkel() ? 'hell' : 'dunkel'; wurzel.dataset.design = n; try { localStorage.setItem('momo_design', n); } catch (e) {} themaZeigen(); window.dispatchEvent(new Event('momo-design')); });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', themaZeigen); themaZeigen();

  /* ---- Kopf der Seite ---- */
  const kopf = document.querySelector('body > header');
  let lage = null;
  if (kopf) {
    kopf.querySelectorAll('a.chip, nav, #design, .design').forEach(a => { if (!a.closest('.filter')) a.remove(); });
    kopf.querySelectorAll('a').forEach(a => { if (/Live-Ansicht/.test(a.textContent)) a.remove(); });
    const h = kopf.querySelector('h1');
    if (h && hier) { h.textContent = hier[1]; document.title = 'Momo – ' + hier[1]; const p = el('p', 'ms-satz'); p.textContent = hier[3]; h.after(p); }
    const rest = [...kopf.children].filter(c => c !== h && !c.classList.contains('ms-satz'));          /* Zahlen und Schalter der Seite: eigene Zeile */
    lage = el('div', 'ms-lage', '<span id="momo-uhr"></span><span id="momo-wlan"></span><span id="momo-tunnel"></span><span id="momo-gehirn"></span>'); kopf.appendChild(lage);
    if (rest.length) { const z = el('div', 'ms-zahlen'); rest.forEach(c => z.appendChild(c)); kopf.appendChild(z); }
  }

  /* ---- Icons vor die Überschriften der Felder ---- */
  const BILD = [[/^akku/i, 'battery-charging'], [/^tempo/i, 'gauge'], [/hinstellen/i, 'power'], [/momo steuern/i, 'gamepad-2'], [/so steht momo/i, 'bot'], [/geradeaus/i, 'arrow-right'], [/fortgeschrittene/i, 'sliders-horizontal'], [/mail|kalender/i, 'mail'], [/recherche/i, 'search'], [/merkzettel/i, 'list-checks'], [/wissensnetz/i, 'waypoints'], [/kamera|sieht/i, 'camera'], [/gespr[aä]ch|h[oö]rt und/i, 'messages-square'], [/gedanken|alles, was/i, 'sparkles'], [/antwort|wer macht/i, 'waypoints'], [/internet/i, 'globe'], [/protokoll/i, 'scroll-text'],
    [/konto|sicherheit/i, 'shield-check'], [/gehirn|sprachmodell|modell/i, 'brain'], [/verhalten/i, 'sliders-horizontal'], [/bluetooth|controller/i, 'gamepad-2'], [/netz|wlan/i, 'wifi'], [/token/i, 'coins'], [/aktivit/i, 'activity'], [/eingabe und ausgabe/i, 'arrow-right'], [/aufrufe/i, 'brain'], [/tagesverlauf/i, 'layers'], [/schnittstellen/i, 'network'], [/dienste/i, 'server'], [/sichere adresse/i, 'lock'], [/r[uü]ckenmark/i, 'cpu'],
    [/wissensnetz/i, 'waypoints'], [/gelernt/i, 'brain'], [/prozess|l[aä]uft/i, 'list-tree'], [/strom|leistung|schiene/i, 'zap'], [/speicher/i, 'hard-drive'], [/geht es|k[oö]rper|vital/i, 'heart-pulse'], [/3d|raum/i, 'layers'], [/sprach/i, 'mic']];
  /* Icon und Titel stecken zusammen in .tt: so bleibt das Icon beim Umbrechen neben dem Titel, und Filter, Suchfeld oder
     Zusatztext der Überschrift rutschen als Ganzes darunter (vorher stand das Icon allein über einem langen Titel). */
  const bebildern = () => document.querySelectorAll('main h2').forEach(h => { if (h.dataset.ic) return; h.dataset.ic = '1'; const t = BILD.find(b => b[0].test(h.textContent));
    const tt = el('span', 'tt'); let k = h.firstChild; while (k && k.nodeType === 3) { const n = k.nextSibling; tt.appendChild(k); k = n; }
    tt.textContent = tt.textContent.trim(); if (!tt.textContent) return; if (t) tt.insertAdjacentHTML('afterbegin', ic(t[1], 20)); h.insertBefore(tt, h.firstChild); });
  /* Beobachter bleibt an: Karten, die später kommen (Einstellungen der Seite Bewegung nach der Antwort des Rückenmarks), bekamen
     nach dem früheren Abschalten nach 4 s kein Icon mehr. Höchstens einmal je Bild. */
  let bildGeplant = false;
  bebildern(); new MutationObserver(() => { if (bildGeplant) return; bildGeplant = true; requestAnimationFrame(() => { bildGeplant = false; bebildern(); }); }).observe(document.body, { childList: true, subtree: true });

  /* ---- Momos Kopf und der Puls ---- */
  const k = window.momoKopf ? window.momoKopf(kopfHalter) : null;
  window.momoKopfLive = k;
  const zst = document.getElementById('momo-zustand');
  let ab = 0, zustand = null, musik = false, start = null;
  const tippt = () => { const e = document.activeElement; return !!e && (e.tagName === 'TEXTAREA' || e.isContentEditable || (e.tagName === 'INPUT' && !/^(checkbox|radio|range|button)$/.test(e.type))); };
  const frag = () => fetch('/puls.json?ab=' + ab).then(r => { if (r.status === 401) { location.href = '/anmelden'; return null; } return r.ok ? r.json() : null; }).then(d => { if (!d) return;
    if (d.start) { if (start && d.start !== start && !tippt()) { location.reload(); return; } start = start || d.start; }   // Momo neu gestartet, vielleicht mit neuem Stand: Seite neu laden, aber nicht beim Tippen
    if (window.momoVerdecken) window.momoVerdecken(d.vorfuehr);
    (d.neu || []).forEach(a => { if (a === 'musik') musik = true; if (k && (a === 'antwort' || a === 'sagt' || a === 'suche' || a === 'musik')) k.schlag(); });
    if ((d.aus ? '1' : '0') !== schalter.dataset.aus) schalterZeigen(!!d.aus);
    const z = d.aus ? 'ausgeschaltet' : (d.zustand || ''); if (z !== zustand) { zustand = z; zst.textContent = z || ' '; if (k) k.zustand(d.aus ? 'schläft' : z + (d.musik ? ' tanzt' : '')); }
    if (lage) { if (d.zeit) document.getElementById('momo-uhr').innerHTML = ic('clock', 16) + '<b></b>', document.querySelector('#momo-uhr b').textContent = d.zeit;
      const w = document.getElementById('momo-wlan'); if (d.wlan && d.wlan.ssid) { w.innerHTML = ic('wifi', 16) + '<b></b>'; w.lastChild.textContent = d.wlan.ssid + (d.wlan.signal_dbm != null ? ' · ' + d.wlan.signal_dbm + ' dBm' : ''); } else if (d.wlan) { w.innerHTML = ic('wifi', 16) + 'kein WLAN'; } }
    verbindung(d.verbindung, d.stumm, d.scharf);
    ab = d.bis; }).catch(() => {});
  /* Verbindung (verbindung.py): Tunnel und großes Gehirn neben Uhr und WLAN; fehlt etwas, steht es als eine Zeile über dem
     Inhalt jeder Seite, bis es wieder da ist (die Ausfälle des
     Tages standen nirgends). Dieselbe Zeile zeigt den Stumm-Modus. */
  let warnzeile = null;
  const verbindung = (v, stumm, scharf) => {
    const t = document.getElementById('momo-tunnel'), g = document.getElementById('momo-gehirn');
    if (v && v.geprueft && t && g) {
      t.innerHTML = v.tunnel == null ? '' : ic('network', 16) + '<b></b>'; if (v.tunnel != null) { t.lastChild.textContent = v.tunnel ? 'Tunnel' : 'kein Tunnel'; t.classList.toggle('fehlt', !v.tunnel); }
      g.innerHTML = v.gehirn == null ? '' : ic('server', 16) + '<b></b>';
      if (v.gehirn != null) { g.lastChild.textContent = v.gehirn ? 'großes Gehirn' + (v.gehirn_ms != null ? ' · ' + (v.gehirn_ms / 1000).toFixed(1).replace('.', ',') + ' s' : '') : 'nur Jetson'; g.classList.toggle('fehlt', !v.gehirn);
        g.title = v.gehirn ? 'erreichbar über ' + (v.gehirn_weg === 'Tunnel' ? 'den Tailscale-Tunnel' : 'die öffentliche Adresse') + ' (' + (v.gehirn_name || '') + ')' : 'Das große Gehirn antwortet nicht: Momo denkt allein.'; } }
    const teile = [];
    if (scharf) teile.push('Achtung, Momo ist scharf: Mit dem linken Knüppel läuft er los');
    if (v && v.fehlt) v.fehlt.forEach(f => teile.push(f.was + ' fehlt seit ' + f.seit + ' Uhr'));
    if (stumm) teile.push('Stumm-Modus: Momo antwortet nur als Text');
    const haupt = document.querySelector('main'); if (!haupt) return;
    if (!teile.length) { if (warnzeile) { warnzeile.remove(); warnzeile = null; } return; }
    if (!warnzeile) { warnzeile = el('div', 'ms-warn'); warnzeile.setAttribute('role', 'status'); haupt.parentNode.insertBefore(warnzeile, haupt); }
    const text = teile.join(' · '); if (warnzeile.dataset.t !== text) { warnzeile.dataset.t = text; warnzeile.innerHTML = ic('circle-alert', 18) + '<span></span>'; warnzeile.lastChild.textContent = text; warnzeile.classList.toggle('nur-hinweis', !scharf && !(v && v.fehlt && v.fehlt.length)); }
  };
  frag(); setInterval(() => { if (!document.hidden) frag(); }, 2000);

  /* ---- ein Auftritt beim Laden, danach Ruhe ---- */
  if (window.gsap && !ruhig) gsap.from('.ms-nav a', { x: -16, opacity: 0, duration: .45, stagger: .05, delay: .2, ease: 'power2.out', clearProps: 'all' });
})();
