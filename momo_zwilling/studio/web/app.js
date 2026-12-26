/* app.js – Momo-Studio (Vue 3, ohne Build-Schritt). Drei kleine Apps (Leiste, Kopf, Inhalt) teilen einen Zustand S.
   Seiten: Modell · Gesten · Steuern & Welt · Training · Prüfen & Daten · Servo-Einrichtung. */
(function () {
  const { createApp, reactive, computed, watch, nextTick, onUnmounted } = Vue;
  /* Symbole, die icons.js des Dashboards nicht hat (lucide-static, ISC) */
  Object.assign(window.MOMO_ICONS || (window.MOMO_ICONS = {}), {
    'settings': '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
    'circle-help': '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    'chevron-left': '<path d="m15 18-6-6 6-6"/>', 'chevron-right': '<path d="m9 18 6-6-6-6"/>', 'chevron-down': '<path d="m6 9 6 6 6-6"/>',
    'gift': '<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M12 8v13"/><path d="M19 12v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7"/><path d="M7.5 8a2.5 2.5 0 0 1 0-5A4.8 8 0 0 1 12 8a4.8 8 0 0 1 4.5-5 2.5 2.5 0 0 1 0 5"/>',
    'hindernis': '<path d="M3 20h18M5 20v-6h4v6M11 20V10h4v10M17 20V6h4v14"/>',
    'sofa': '<path d="M20 9V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v3"/><path d="M2 16a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-5a2 2 0 0 0-4 0v1.5a.5.5 0 0 1-.5.5h-11a.5.5 0 0 1-.5-.5V11a2 2 0 0 0-4 0z"/><path d="M4 18v2M20 18v2"/>',
    'lightbulb': '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6M10 22h4"/>',
    'copy': '<rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    'momo': '<path d="M9 7 8 3M15 7l1-4"/><rect x="3" y="7" width="18" height="15" rx="4"/><rect x="5.5" y="9.5" width="13" height="10" rx="2.5"/><path d="M9.5 13v2M14.5 13v2"/>',
  });
  const ic = (n, g) => (window.momoIcon ? window.momoIcon(n, g || 20) : '');
  const ruhig = matchMedia('(prefers-reduced-motion: reduce)').matches;

  const SEITEN = [
    { id: 'steuern', name: 'Momo', icon: 'momo', satz: 'Momo laufen lassen, Kopf und Arme bewegen, Gesten zeigen und ihm etwas in den Weg stellen.' },
    { id: 'gesten', name: 'Gesten', icon: 'sparkles', satz: 'Gesten ansehen, ändern und neu anlegen. Eigene Gesten speichert das Studio getrennt von Momos Bibliothek.' },
    { id: 'training', name: 'Training', icon: 'activity', satz: 'Hier startest du das Training, schaust zu und holst das Ergebnis.' },
    { id: 'modell', name: 'Gelenke', icon: 'sliders-horizontal', werkstatt: true, satz: 'Jedes Gelenk einzeln von Hand stellen, Physik einschalten, Stehtest. Zum Prüfen des Modells, nicht zum Spielen.' },
    { id: 'pruefen', name: 'Prüfen', lang: 'Prüfen & Daten', icon: 'list-checks', werkstatt: true, satz: 'Stimmt der Zwilling mit dem echten Momo überein? Erst wenn alles grün ist, wird trainiert.' },
    { id: 'servo', name: 'Servos', lang: 'Servo-Einrichtung', icon: 'plug', werkstatt: true, satz: 'Momo lernt, wie weit sich jedes Gelenk drehen darf. Eingerichtet wird im Dashboard auf Momo, das Studio zeigt mit.' },
    { id: 'hilfe', name: 'Hilfe', lang: 'Hilfe und Anleitung', icon: 'circle-help', unten: true, satz: 'Alles Schritt für Schritt, auch ohne Vorwissen.' },
    { id: 'einstellungen', name: 'Einstellungen', icon: 'settings', unten: true, satz: 'Sprache, Grafik, Controller, Training und die Verbindung zu deinem Momo.' },
  ];

  const S = reactive({
    seite: 'steuern', szene: null, bild: {}, kennzahlen: {}, gesten: [], gInfo: null, welt: null, raumLaedt: false, dinge: [], arten: {},
    teile: [], tArten: {}, policies: [], policyStandard: '', policyKatalog: [], server: [], srv: '', test: null, status: null, auftrag: null,
    pad: { verbunden: false, name: '', tasten: {}, vx: 0, vy: 0, wz: 0, lt: 0, rt: 0, quelle: 'keine', kn: [0, 0, 0, 0], dreht: false }, studioGesten: {}, uhr: Date.now() / 1000,
    meldung: null, laden: true, gewaehlt: null, folgen: true,
  });
  window.S = S;

  /* ---- Schnittstelle ---- */
  async function holen(url) {
    const r = await fetch(url);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.fehler || r.statusText);
    return d;
  }
  async function senden(url, k) {
    const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(k || {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.fehler || r.statusText);
    return d;
  }
  let meldeUhr = null;
  function melde(text, art) {
    S.meldung = { text, art: art || 'gut' };
    clearTimeout(meldeUhr);
    meldeUhr = setTimeout(() => (S.meldung = null), art === 'krit' ? 9000 : 4500);
  }
  /* Rückfrage im Studio statt window.confirm: das Browserfenster in der Unreal-App zeigt keine Systemdialoge */
  const FRAGE = reactive({ text: '', ja: 'Ja', antwort: null });
  function frage(text, ja) {
    return new Promise(r => { FRAGE.text = text; FRAGE.ja = ja || 'Ja'; FRAGE.antwort = v => { FRAGE.text = ''; r(v); }; });
  }
  const versuch = fn => async (...a) => { try { return await fn(...a); } catch (e) { melde(e.message, 'krit'); } };
  const zahl = (x, n) => (x == null || isNaN(x) ? '–' : Number(x).toLocaleString('de-DE', { maximumFractionDigits: n == null ? 1 : n, minimumFractionDigits: n == null ? 0 : n }));
  // Zeitstempel der Kette: im Docker-Container (Ordner /zwilling/…) ohne Zeitzone, also UTC; mit Angabe (+0100) wie angegeben
  const uhrzeit = (t, ordner) => {
    const m = /^(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d)(?::(\d\d))?\s*([+-]\d\d):?(\d\d)?$/.exec(t || '') ||
              /^(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d)(?::(\d\d))?$/.exec(t || '');
    if (!m) return (t || '').slice(11, 16);
    const utc = m[7] ? Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5]) - (Math.sign(+m[7] || 1) * (Math.abs(+m[7]) * 60 + (+m[8] || 0))) * 60000
              : String(ordner || '').startsWith('/zwilling/') ? Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5]) : null;
    return utc == null ? t.slice(11, 16) : new Date(utc).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  };
  const mio = x => (x == null ? '–' : x >= 1e9 ? zahl(x / 1e9, 2) + ' Mrd.' : x >= 1e6 ? zahl(x / 1e6, x >= 1e8 ? 0 : 1) + ' Mio.' : zahl(x, 0));
  function policyName(p) {
    const teile = (p || '').split(/[\\/]/), lauf = teile[1] || '', datei = teile[teile.length - 1] || '';
    const m = lauf.match(/^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})/), s = datei.match(/_(\d+)\.onnx$/);
    const k = (p || '').match(/training_kette[\\/]stufe([\d.]+)[\\/]/);
    if (k) return 'Lernplan Stufe ' + k[1] + (s ? ' · ' + mio(+s[1]) + ' Schritte' : '');
    if (!m) return datei.replace(/\.onnx$/, '');
    const wo = teile[0].startsWith('training_') ? ' (' + teile[0].slice(9) + ')' : '';
    return (lauf.includes('probe') ? 'Probelauf ' : 'Training ') + m[3] + '.' + m[2] + '. ' + m[4] + ':' + m[5] + (s ? ' · ' + mio(+s[1]) + ' Schritte' : '') + wo;
  }
  const entprellt = (fn, ms) => { let u; return (...a) => { clearTimeout(u); u = setTimeout(() => fn(...a), ms); }; };

  /* ---- 3D und Strom ---- */
  const D3 = new Szene3D();
  window.D3 = D3;
  D3.beimWaehlen = id => { S.gewaehlt = id; D3.waehlen(id, 'translate'); };
  D3.beimVerschieben = (id, pos, drehung) => {
    const d = S.welt.dinge.find(x => x.id === id);
    if (!d) return;
    d.pos = pos.map(v => Math.round(v * 1000) / 1000);
    d.drehung = Math.round(drehung);
    weltSpeichern();
  };
  async function szeneLaden() {
    S.laden = true;
    const sz = await holen('/api/szene');
    S.szene = sz; S.welt = sz.welt; S.dinge = sz.dinge; S.arten = sz.arten; S.policyStandard = sz.policy_standard || ''; S.policyKatalog = sz.policy_katalog || []; S.policies = sz.policies;
    await D3.laden(sz);
    S.laden = false;
  }
  // Filmansicht: Zustand führt der Dienst (POST /api/app/film, z. B. aus dem Aufnahme-Werkzeug), Taste K („Kino“) schaltet um.
  // H wäre naheliegend, ist aber der rechte Arm (pad.js: G links, H rechts)
  let filmZuletzt = null;
  function filmSetzen(an) { filmZuletzt = !!an; document.documentElement.classList.toggle('film', !!an); }
  let mausWeg = 0;
  document.addEventListener('mousemove', () => {
    if (!filmZuletzt) return;
    document.documentElement.classList.add('maus-da');
    clearTimeout(mausWeg);
    mausWeg = setTimeout(() => document.documentElement.classList.remove('maus-da'), 3000);
  });
  document.getElementById('film-aus')?.addEventListener('click', () => { filmSetzen(false); senden('/api/app/film', { an: false }).catch(() => {}); });
  document.addEventListener('keydown', e => {
    if (e.code !== 'KeyK' || e.repeat) return;
    if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test((e.target && e.target.tagName) || '') || (e.target && e.target.isContentEditable)) return;
    const an = !document.documentElement.classList.contains('film');
    filmSetzen(an);
    senden('/api/app/film', { an }).catch(() => {});
  });
  function stromStarten() {
    const es = new EventSource('/api/strom');
    es.onmessage = e => {
      const b = JSON.parse(e.data);
      if (typeof b.film === 'boolean' && b.film !== filmZuletzt) filmSetzen(b.film);
      if (S.szene && b.version !== S.szene.version) szeneLaden();
      D3.lage(b.pos, b.quat);
      S.bild = { modus: b.modus, meldung: b.meldung, hoehe: b.hoehe, pausiert: b.pausiert, kommando: b.kommando, ereignis: b.ereignis, policy: b.policy, version: b.version, auto: b.auto, geste: b.geste, ziel: b.ziel, hinweis: b.hinweis, haltung: b.haltung, ballmodus: b.ballmodus, selbst_aufstehen: b.selbst_aufstehen, kann_haltung: b.kann_haltung };
      gesichtFuehren(b);
    };
    es.onerror = () => { S.bild = Object.assign({}, S.bild, { meldung: 'Verbindung zum Studio unterbrochen – neu verbinden …' }); };
  }
  /* Momos Gesicht folgt dem, was er tut: Geste → Ausdruck, Satz → Mund bewegt sich, Pause → schläft, Sturz → erschrickt */
  let gZuletzt = { geste: null, t: 0 };
  function gesichtFuehren(b) {
    const G = D3.gesicht, jetzt = performance.now();
    if (b.geste && b.geste !== gZuletzt.geste) G.zeigen(G.fuerGeste(b.geste), 3.2);
    gZuletzt.geste = b.geste || null;
    if (b.ereignis && b.ereignis.t !== gZuletzt.t) {
      gZuletzt.t = b.ereignis.t;
      if (Date.now() / 1000 - b.ereignis.t < 2) {
        if (b.ereignis.art === 'satz') G.spricht = jetzt + 2600;
        if (b.ereignis.art === 'fehler') G.zeigen('angst', 2.5);
        if (b.ereignis.art === 'musik') G.zeigen('froh', 2.5);
      }
    }
    if (b.pausiert) G.zeigen('schlaf', 0.5); else if (b.modus === 'laedt') G.zeigen('muede', 0.5);
    const k = b.kommando || [0, 0, 0];
    G.ziel = [Math.max(-1, Math.min(1, -k[2] - k[1] * 4)), 0];                 // schaut dorthin, wohin er dreht
  }
  setInterval(() => { S.uhr = Date.now() / 1000; }, 1000);
  const weltSpeichernLeise = entprellt(() => senden('/api/welt', { welt: S.welt, nurBild: true }).catch(() => {}), 300);
  const weltSpeichern = entprellt(versuch(async () => {
    const r = await senden('/api/welt', { welt: S.welt });
    S.welt = r.welt; S.dinge = r.dinge;
    D3.weltZeigen(r.dinge);
  }), 350);
  window.S_gewaehlt = () => S.gewaehlt;                             // pad.js: Werfen nimmt den gewählten Gegenstand
  // In der Unreal-App führt Unreal die Kamera: Knöpfe gehen als Maus-Art an /api/app/maus, Doppelklick (durchsichtig.js) meldet hier
  const kameraApp = art => fetch('/api/app/maus?art=' + art, { cache: 'no-store' }).catch(() => {});
  window.momoFolgen = an => { S.folgen = an; };
  // In der Unreal-App wählt und zieht Unreal die Gegenstände (durchsichtig.js schickt die Maus hin) und meldet sich hier
  window.momoDing = {
    waehlen(id) { S.gewaehlt = id && S.welt && S.welt.dinge.some(d => d.id === id) ? id : null; },
    // verschieben oder werfen (v in m/s aus der Mausbewegung beim Loslassen); der Dienst baut die Szene dafür nicht neu
    verschoben(id, dx, dy, vx = 0, vy = 0, vz = 0) {
      const d = S.welt && S.welt.dinge.find(x => x.id === id);
      if (!d) return;
      S.gewaehlt = id;
      senden('/api/ding', { id, dx, dy, vx, vy, vz }).then(r => { S.welt = r.welt; S.dinge = r.dinge; D3.weltZeigen(r.dinge); }).catch(() => {});
    },
  };
  document.addEventListener('keydown', e => {                      // F11: Vollbild ein/aus (in der App, gemerkt in den Einstellungen)
    if (e.key !== 'F11' || !window.MOMO_DURCHSICHTIG) return;
    e.preventDefault();
    holen('/api/app/einstellungen').then(d => senden('/api/app/einstellungen', { fenster: { vollbild: !(d.fenster || {}).vollbild } })).catch(() => {});
  });
  document.addEventListener('keydown', e => {                      // Entf oder Rücktaste löscht den gewählten Gegenstand
    if (!S.gewaehlt || !S.welt || !['Delete', 'Backspace'].includes(e.key) || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    S.welt.dinge = S.welt.dinge.filter(d => d.id !== S.gewaehlt);
    S.gewaehlt = null;
    weltSpeichern();
    e.preventDefault();
  });

  /* ---- Bausteine ---- */
  const Ansicht = {
    props: { oben: Boolean },
    template: `<div class="ansicht" ref="h"><div v-if="S.laden" class="lade">Momo wird geladen …</div><slot></slot></div>`,
    setup() { return { S }; },
    mounted() { D3.einhaengen(this.$refs.h); this.$refs.h.prepend(D3.el); },
  };

  const Regler = {
    props: { name: String, label: String, min: Number, max: Number, modelValue: Number, schritt: { type: Number, default: 0.5 } },
    emits: ['update:modelValue'],
    template: `<div class="regler"><span class="name">{{ label || name }} <i>{{ min }} … {{ max }}°</i></span>
      <input type="number" :min="min" :max="max" :step="schritt" :value="wert" @change="setzen($event.target.value)" :aria-label="(label || name) + ' in Grad'">
      <input type="range" :min="min" :max="max" :step="schritt" :value="wert" @input="setzen($event.target.value)" :aria-label="label || name"></div>`,
    computed: { wert() { return Math.round((this.modelValue ?? 0) * 10) / 10; } },
    methods: { setzen(v) { v = Math.min(this.max, Math.max(this.min, parseFloat(v))); if (!isNaN(v)) this.$emit('update:modelValue', v); } },
  };

  const AuftragLog = {
    template: `<div v-if="S.auftrag" class="spalte" style="gap:8px">
      <div class="knopfreihe"><span class="pille glas" :class="S.auftrag.laeuft ? 'warn' : (S.auftrag.rc === 0 ? 'gut' : 'krit')">
        <span class="punkt" :class="{ an: !S.auftrag.laeuft && S.auftrag.rc === 0 }"></span>
        {{ S.auftrag.name }}: {{ S.auftrag.laeuft ? 'läuft seit ' + S.auftrag.dauer + ' s' : (S.auftrag.rc === 0 ? 'fertig' : 'Fehler ' + S.auftrag.rc) }}</span></div>
      <pre class="log" ref="log">{{ (S.auftrag.zeilen || []).slice(-60).join('\\n') }}</pre></div>`,
    setup() { return { S }; },
    updated() { const l = this.$refs.log; if (l) l.scrollTop = l.scrollHeight; },
  };
  let auftragUhr = null;
  async function auftragVerfolgen(start) {
    S.auftrag = Object.assign({ zeilen: [] }, start);
    clearInterval(auftragUhr);
    auftragUhr = setInterval(async () => {
      const a = await holen('/api/auftrag').catch(() => null);
      if (!a || !a.name) return;
      S.auftrag = a;
      if (!a.laeuft) {
        clearInterval(auftragUhr);
        melde(a.name + (a.rc === 0 ? ': fertig' : ': Fehler – Protokoll ansehen'), a.rc === 0 ? 'gut' : 'krit');
        kennzahlenLaden();
      }
    }, 1000);
  }

  /* ---- Seite Modell ---- */
  const Modell = {
    components: { Ansicht, Regler },
    template: `<div class="zeile">
      <div class="spalte breit klebt">
        <div class="knopfreihe">
          <div class="umschalter" role="group" aria-label="Modus">
            <button v-for="m in modi" :aria-pressed="S.bild.modus === m[0]" @click="modus(m[0])">{{ m[1] }}</button></div>
          <span class="platz" style="flex:1"></span>
          <div class="knopfreihe" role="group" aria-label="Blickrichtung">
            <button v-for="a in ansichten" class="klein" @click="D3.ansicht(a[0])">{{ a[1] }}</button></div>
        </div>
        <Ansicht>
          <div class="oben"><div class="glas"><b class="leise" style="font-family:var(--lese);font-weight:600;color:var(--akzent)">{{ modusText }}</b><div class="leise">{{ S.bild.meldung }}</div></div></div>
          <div class="unten">
            <span class="glas pille">Masse <b>{{ zahl(S.kennzahlen.masse_kg, 3) }} kg</b></span>
            <span class="glas pille">Schwerpunkt <b>{{ S.kennzahlen.schwerpunkt_mm != null ? (S.kennzahlen.schwerpunkt_mm > 0 ? '+' : '') + zahl(S.kennzahlen.schwerpunkt_mm) + ' mm' : '–' }}</b> vor Fußmitte</span>
            <span class="glas pille">Rumpf <b>{{ zahl((S.bild.hoehe || 0) * 1000, 0) }} mm</b></span>
            <span class="platz"></span><span class="glas pille leise">Maus: drehen · Rad: zoomen · rechts: verschieben</span></div>
        </Ansicht>
      </div>
      <div class="spalte schmal">
        <div class="karte"><h2>Gelenke <small>{{ echt.vorhanden ? 'Grenzen von Momo' : 'Grenzen aus gesten.py' }}</small></h2>
          <details v-for="(liste, gruppe) in gruppen" class="gruppe" :open="gruppe === 'Hals und Kopf' || gruppe === 'Antennen'">
            <summary>{{ gruppe }} <span>{{ liste.length }} Gelenke</span></summary>
            <Regler v-for="g in liste" :key="g.name" :name="g.name" :label="g.label" :min="g.min" :max="g.max" v-model="werte[g.name]" @update:modelValue="v => setzen(g.name, v)"/>
          </details>
          <div class="knopfreihe" style="margin-top:14px">
            <button @click="grundhaltung">${ic('refresh-cw', 18)} Grundhaltung</button>
            <button class="momo" @click="stehtest" :disabled="test">{{ test ? 'Stehtest läuft …' : 'Stehtest 3 s' }}</button></div>
          <p v-if="testErgebnis" class="hinweis" style="margin-top:10px" :class="testErgebnis.ok ? 'gut' : 'krit'">{{ testErgebnis.text }}</p>
        </div>
        <div class="karte"><h2>Echter Momo <small>{{ echt.vorhanden ? 'Grenzen vom Roboter' : 'noch nicht geholt' }}</small></h2>
          <p class="leise" v-if="echt.vorhanden">{{ echt.fertig }} von {{ echt.gelenke }} Gelenken eingerichtet{{ echt.stand ? ', Stand ' + echt.stand.slice(0, 16).replace('T', ' ') : '' }}. Der Zwilling bewegt sich nur so weit wie Momo selbst.</p>
          <p class="leise" v-else>Nach dem Einrichten im Dashboard die Gelenke hier holen. Dann bewegt sich der Zwilling nur so weit wie Momo selbst.</p>
          <div class="knopfreihe" style="margin-top:10px">
            <button @click="echtHolen" :disabled="echt.laedt">${ic('refresh-cw', 18)} {{ echt.laedt ? 'Holt …' : 'Vom Momo holen' }}</button>
            <button class="momo" v-if="!echt.spiegel.an" @click="einrichten(true)">${ic('sliders-horizontal', 18)} Gelenke einrichten</button>
            <button v-else @click="einrichten(false)">Mitzeigen beenden</button></div>
          <p class="hinweis" style="margin-top:10px" v-if="echt.text" :class="echt.ok === false ? 'krit' : ''">{{ echt.text }}</p>
          <p class="hinweis" style="margin-top:10px" v-if="echt.spiegel.an || echt.spiegel.meldung">Mitzeigen: {{ echt.spiegel.meldung }}</p>
        </div>
      </div></div>`,
    setup() {
      const werte = reactive({});
      const modi = [['pose', 'Pose'], ['physik', 'Physik']];
      const ansichten = [['vorn', 'Vorn'], ['seite', 'Seite'], ['oben', 'Oben'], ['schraeg', 'Schräg']];
      const gruppen = computed(() => {
        const g = {};
        (S.szene ? S.szene.gelenke : []).forEach(j => { (g[j.gruppe] = g[j.gruppe] || []).push(j); if (werte[j.name] == null) werte[j.name] = j.wert; });
        return Object.fromEntries(['Hals und Kopf', 'Antennen', 'Arme', 'Beine'].filter(k => g[k]).map(k => [k, g[k]]));
      });
      const schicken = entprellt(versuch(() => senden('/api/gelenke', { werte: Object.assign({}, werte) })), 40);
      const state = reactive({ test: false, testErgebnis: null });
      const echt = reactive({ vorhanden: false, spiegel: { an: false, meldung: '' }, text: '', ok: null, laedt: false });
      const echtLaden = () => holen('/api/momo/gelenke').then(d => Object.assign(echt, d)).catch(() => {});
      echtLaden();
      const uhr = setInterval(() => { if (echt.spiegel.an || echt.spiegel.meldung === 'verbindet …') echtLaden(); }, 1500);
      onUnmounted(() => clearInterval(uhr));
      return {
        S, D3, zahl, werte, modi, ansichten, gruppen, echt,
        echtHolen: versuch(async () => {
          echt.laedt = true;
          try { Object.assign(echt, await senden('/api/momo/gelenke_holen')); } finally { echt.laedt = false; }
        }),
        einrichten: versuch(async an => {                        // Dashboard-Seite öffnen, Zwilling zeigt Momos Gelenke mit
          if (an && echt.dashboard) window.open(echt.dashboard, '_blank', 'noopener');
          Object.assign(echt, await senden('/api/momo/spiegel', { an }), { text: '' });
        }),
        test: computed(() => state.test), testErgebnis: computed(() => state.testErgebnis),
        modusText: computed(() => ({ pose: 'Pose · Gelenke direkt, ohne Physik', physik: 'Physik · Regler sind Servo-Sollwerte', geste: 'Geste', policy: 'Policy läuft', laedt: 'Policy wird geladen' })[S.bild.modus] || ''),
        modus: versuch(m => senden('/api/modus', { modus: m })),
        abspielen: versuch(n => senden('/api/gesten/abspielen', { name: n })),
        setzen(n, v) { werte[n] = v; if (S.bild.modus !== 'pose' && S.bild.modus !== 'physik') senden('/api/modus', { modus: 'pose' }); schicken(); },
        grundhaltung: versuch(async () => {
          (S.szene.gelenke || []).forEach(j => { werte[j.name] = j.wert; });
          await senden('/api/reset');
        }),
        stehtest: versuch(async () => {
          state.test = true; state.testErgebnis = null;
          await senden('/api/modus', { modus: 'physik' });
          const h0 = 0.167;
          await new Promise(r => setTimeout(r, 3000));
          const h = S.bild.hoehe;
          state.test = false;
          state.testErgebnis = h > 0.12 ? { ok: true, text: 'Steht: Rumpf nach 3 s bei ' + zahl(h * 1000, 0) + ' mm (Start ' + zahl(h0 * 1000, 0) + ' mm).' }
            : { ok: false, text: 'Umgefallen: Rumpf bei ' + zahl(h * 1000, 0) + ' mm. Schwerpunkt prüfen (Seite Prüfen & Daten).' };
        }),
      };
    },
  };

  /* ---- Seite Gesten (Editor) ---- */
  function stellung(g, t) {                                     // wie bewegungen.stellung: weich zwischen den Keyframes
    const k = g.keyframes;
    if (!k.length) return {};
    let a = k[0], b = k[k.length - 1];
    if (t <= k[0][0]) b = a;
    for (let i = 0; i < k.length - 1; i++) if (k[i][0] <= t && t <= k[i + 1][0]) { a = k[i]; b = k[i + 1]; break; }
    let w = b[0] === a[0] ? 0 : Math.min(1, Math.max(0, (t - a[0]) / (b[0] - a[0])));
    w = w * w * (3 - 2 * w);
    const aus = {};
    new Set([...Object.keys(a[1]), ...Object.keys(b[1])]).forEach(n => {
      const va = a[1][n] ?? b[1][n] ?? 0, vb = b[1][n] ?? a[1][n] ?? 0;
      aus[n] = va * (1 - w) + vb * w;
    });
    return aus;
  }

  const Gesten = {
    components: { Ansicht, Regler },
    template: `<div class="gestenraster" :class="{ ohne: !e }">
      <div class="spalte">
        <div class="karte"><h2>Gesten <small>{{ S.gesten.length }}</small></h2>
          <input type="text" v-model="suche" placeholder="Suchen" aria-label="Gesten suchen" style="width:100%;box-sizing:border-box;margin-bottom:8px">
          <div class="liste">
            <button v-for="g in gefiltert" :aria-current="aktiv === g.name" @click="oeffnen(g)">
              <span>{{ g.name }}</span><small>{{ g.quelle === 'eigen' ? 'eigene' : g.gruppe }}</small></button></div>
          <div class="knopfreihe" style="margin-top:12px"><button class="momo" @click="neu">${ic('plus', 18)} Neue Geste</button></div>
        </div></div>
      <div class="spalte klebt">
        <Ansicht class="flach">
          <div class="oben"><div class="glas" v-if="e"><b style="font-family:var(--lese);font-weight:600;color:var(--akzent)">{{ e.name || 'Neue Geste' }}</b>
            <div class="leise">{{ e.keyframes.length }} Keyframes · {{ zahl(e.dauer, 2) }} s{{ geaendert ? ' · nicht gespeichert' : '' }}</div></div></div>
        </Ansicht>
        <div class="karte" v-if="e">
          <h2>Zeitleiste <small>Punkt = Keyframe. Antippen wählt, ziehen verschiebt. Leere Stelle antippen setzt den Abspielkopf.</small></h2>
          <div class="zeitleiste" ref="zl" @pointerdown="leisteKlick">
            <div class="spur"></div>
            <div class="kopf" :style="{ left: x(t) }"></div>
            <button v-for="(k, i) in e.keyframes" class="kf" :style="{ left: x(k[0]) }" :aria-pressed="i === kfi" :aria-label="'Keyframe bei ' + zahl(k[0], 2) + ' s'"
              @pointerdown.stop="kfZiehen($event, i)"></button>
          </div>
          <div class="zeitachse"><span>0 s</span><span>{{ zahl(t, 2) }} s</span><span>{{ zahl(e.dauer, 2) }} s</span></div>
          <div class="knopfreihe" style="margin-top:12px">
            <button class="momo" @click="vorschau(false)">${ic('play', 18)} Abspielen</button>
            <button @click="vorschau(true)">Schleife</button>
            <button @click="kfNeu">${ic('plus', 18)} Keyframe bei {{ zahl(t, 2) }} s</button>
            <button @click="kfLoeschen" :disabled="kfi < 0 || e.keyframes.length <= 2">${ic('trash-2', 18)} Keyframe löschen</button>
            <label class="feld" style="flex-direction:row;align-items:center;margin-left:auto">Dauer
              <input type="number" min="0.2" max="30" step="0.1" v-model.number="e.dauer" style="width:84px" @change="geaendert = true"> s</label>
          </div>
        </div>
        <div class="karte" v-if="e"><h2>Angaben</h2>
          <div class="zeile" style="gap:12px">
            <label class="feld" style="flex:2 1 200px">Name<input type="text" v-model="e.name" @input="geaendert = true" maxlength="40"></label>
            <label class="feld" style="flex:1 1 140px">Gruppe<input type="text" v-model="e.gruppe" @input="geaendert = true" maxlength="30"></label>
            <label class="feld" style="flex:3 1 260px">Beschreibung<input type="text" v-model="e.text" @input="geaendert = true" maxlength="200"></label>
          </div>
          <p class="hinweis" style="margin-top:10px" v-if="e.quelle === 'bibliothek'">Aus Momos Bibliothek (gesten.py). Speichern legt eine eigene Fassung an; die Bibliothek bleibt unverändert.</p>
          <div class="knopfreihe" style="margin-top:12px">
            <button class="momo" @click="speichern">${ic('check', 18)} Speichern</button>
            <button @click="verwerfen" :disabled="!geaendert">Verwerfen</button>
            <button class="rot" v-if="e.quelle === 'eigen'" @click="loeschen">${ic('trash-2', 18)} Geste löschen</button></div>
        </div>
        <div class="karte" v-else><p class="hinweis" style="padding-top:var(--pk)">Links eine Geste wählen oder eine neue anlegen.</p></div>
      </div>
      <div class="spalte" v-if="e">
        <div class="karte"><h2>{{ kfi >= 0 ? 'Keyframe bei ' + zahl(e.keyframes[kfi][0], 2) + ' s' : 'Stellung bei ' + zahl(t, 2) + ' s' }}
          <small>{{ kfi >= 0 ? 'Regler ändern diesen Keyframe' : 'erst einen Keyframe wählen oder anlegen' }}</small></h2>
          <details v-for="gr in S.gInfo.gruppen" class="gruppe" :open="gr[0] !== 'Beine'">
            <summary>{{ gr[0] }} <span>{{ gr[1].length }}</span></summary>
            <Regler v-for="n in gr[1]" :key="n" :name="n" :label="S.gInfo.namen[n]" :min="S.gInfo.grenzen[n][0]" :max="S.gInfo.grenzen[n][1]"
              :modelValue="wert(n)" @update:modelValue="v => setzen(n, v)"/>
          </details>
        </div></div>
    </div>`,
    setup() {
      const z = reactive({ suche: '', aktiv: null, e: null, original: null, kfi: -1, t: 0, geaendert: false });
      const zeigen = entprellt(werte => senden('/api/stellung', { werte }).catch(() => {}), 30);
      const pose = () => { if (z.e) zeigen(stellung(z.e, z.t)); };
      const kopie = g => JSON.parse(JSON.stringify(g));
      const ref = {};
      const self = {
        S, zahl,
        get suche() { return z.suche; }, set suche(v) { z.suche = v; },
        get aktiv() { return z.aktiv; }, get e() { return z.e; }, get kfi() { return z.kfi; }, get t() { return z.t; },
        get geaendert() { return z.geaendert; }, set geaendert(v) { z.geaendert = v; },
        gefiltert: computed(() => S.gesten.filter(g => !z.suche || (g.name + ' ' + g.gruppe).toLowerCase().includes(z.suche.toLowerCase()))),
        x: t => (z.e && z.e.dauer ? 'calc(14px + (100% - 28px) * ' + Math.min(1, t / z.e.dauer) + ')' : '14px'),
        async oeffnen(g) {
          if (z.geaendert && !await frage('Änderungen an „' + (z.e.name || 'Neue Geste') + '“ verwerfen?')) return;
          z.aktiv = g.name; z.e = kopie(g); z.e.alter = g.quelle === 'eigen' ? g.name : null; z.original = kopie(z.e);
          z.kfi = 0; z.t = 0; z.geaendert = false; pose();
        },
        async neu() {
          if (z.geaendert && !await frage('Änderungen verwerfen?')) return;
          const r = Object.assign({}, S.gInfo.ruhe);
          z.aktiv = null;
          z.e = { name: '', gruppe: 'Eigene', text: '', dauer: 2, quelle: 'neu', keyframes: [[0, Object.assign({}, r)], [1, Object.assign({}, r)], [2, Object.assign({}, r)]] };
          z.original = kopie(z.e); z.kfi = 1; z.t = 1; z.geaendert = true; pose();
        },
        wert(n) { const q = z.kfi >= 0 ? z.e.keyframes[z.kfi][1] : stellung(z.e, z.t); return q[n] ?? S.gInfo.ruhe[n] ?? 0; },
        setzen(n, v) {
          if (z.kfi < 0) { melde('Erst einen Keyframe wählen oder anlegen.', 'warn'); return; }
          z.e.keyframes[z.kfi][1][n] = v; z.geaendert = true; z.t = z.e.keyframes[z.kfi][0]; pose();
        },
        leisteKlick(ev) {
          const b = ev.currentTarget.getBoundingClientRect();
          z.t = Math.round(Math.min(1, Math.max(0, (ev.clientX - b.left - 14) / (b.width - 28))) * z.e.dauer * 20) / 20;
          z.kfi = z.e.keyframes.findIndex(k => Math.abs(k[0] - z.t) < 0.03);
          pose();
        },
        kfZiehen(ev, i) {
          z.kfi = i; z.t = z.e.keyframes[i][0]; pose();
          const leiste = ev.currentTarget.parentNode, b = leiste.getBoundingClientRect();
          const zug = e2 => {
            let t = Math.round(Math.min(1, Math.max(0, (e2.clientX - b.left - 14) / (b.width - 28))) * z.e.dauer * 20) / 20;
            const k = z.e.keyframes;
            const lo = i > 0 ? k[i - 1][0] + 0.05 : 0, hi = i < k.length - 1 ? k[i + 1][0] - 0.05 : z.e.dauer;
            t = Math.min(hi, Math.max(lo, t));
            if (t !== k[i][0]) { k[i][0] = t; z.t = t; z.geaendert = true; }
          };
          const los = () => { removeEventListener('pointermove', zug); removeEventListener('pointerup', los); pose(); };
          addEventListener('pointermove', zug); addEventListener('pointerup', los);
        },
        kfNeu() {
          const k = z.e.keyframes;
          if (k.some(x => Math.abs(x[0] - z.t) < 0.03)) { z.kfi = k.findIndex(x => Math.abs(x[0] - z.t) < 0.03); return; }
          const q = stellung(z.e, z.t);
          Object.keys(q).forEach(n => (q[n] = Math.round(q[n] * 10) / 10));
          k.push([z.t, q]); k.sort((a, b) => a[0] - b[0]);
          z.kfi = k.findIndex(x => x[0] === z.t); z.geaendert = true;
        },
        kfLoeschen() { z.e.keyframes.splice(z.kfi, 1); z.kfi = -1; z.geaendert = true; pose(); },
        vorschau: versuch(async schleife => {
          await senden('/api/gesten/vorschau', { name: z.e.name || 'Vorschau', geste: z.e, schleife });
        }),
        speichern: versuch(async () => {
          if (!z.e.name) { melde('Bitte einen Namen eingeben.', 'warn'); return; }
          z.e.dauer = Math.max(z.e.dauer, z.e.keyframes[z.e.keyframes.length - 1][0]);
          const r = await senden('/api/gesten/speichern', { name: z.e.name, alter_name: z.e.alter, geste: z.e });
          S.gesten = r.gesten;
          const g = S.gesten.find(x => x.name === r.name);
          z.geaendert = false; z.aktiv = r.name; z.e = kopie(g); z.e.alter = r.name; z.original = kopie(z.e);
          melde('Geste „' + r.name + '“ gespeichert. Sie liegt auch auf den Controller-Tasten zur Auswahl.');
        }),
        verwerfen() { z.e = kopie(z.original); z.geaendert = false; z.kfi = 0; z.t = 0; pose(); },
        loeschen: versuch(async () => {
          if (!await frage('Geste „' + z.e.name + '“ löschen? Das lässt sich nicht rückgängig machen.')) return;
          const r = await senden('/api/gesten/loeschen', { name: z.e.name });
          S.gesten = r.gesten; z.e = null; z.aktiv = null; z.geaendert = false;
          melde('Geste gelöscht.');
        }),
      };
      return self;
    },
  };

  /* ---- Controller-Bild ---- */
  const PadBild = {
    template: `<svg viewBox="0 0 360 230" role="img" :aria-label="'Xbox-Controller' + (S.pad.verbunden ? ', verbunden' : ', nicht verbunden')">
      <rect x="54" y="10" width="80" height="20" rx="10" class="teil" :class="{ an: S.pad.lt > .1 }"/><text x="94" y="20" class="schrift">LT</text>
      <rect x="226" y="10" width="80" height="20" rx="10" class="teil" :class="{ an: S.pad.rt > .1 }"/><text x="266" y="20" class="schrift">RT</text>
      <rect x="62" y="34" width="72" height="14" rx="7" class="teil" :class="{ an: t(4) }"/><text x="98" y="41" class="schrift">LB</text>
      <rect x="226" y="34" width="72" height="14" rx="7" class="teil" :class="{ an: t(5) }"/><text x="262" y="41" class="schrift">RB</text>
      <path d="M92 52 H268 C310 52 334 82 346 132 C356 178 346 216 316 218 C292 220 276 200 262 178 H98 C84 200 68 220 44 218 C14 216 4 178 14 132 C26 82 50 52 92 52 Z" class="teil" style="fill:var(--karte)"/>
      <circle cx="96" cy="106" r="25" class="teil" :class="{ an: t(10) }"/><circle :cx="96 + 12 * S.pad.kn[0]" :cy="106 + 12 * S.pad.kn[1]" r="12" class="knauf"/>
      <circle cx="222" cy="152" r="23" class="teil" :class="{ an: t(11) }"/><circle :cx="222 + 11 * S.pad.kn[2]" :cy="152 + 11 * S.pad.kn[3]" r="11" class="knauf"/>
      <rect x="128" y="138" width="16" height="44" rx="3" class="teil"/><rect x="114" y="152" width="44" height="16" rx="3" class="teil"/>
      <rect x="130" y="140" width="12" height="12" class="teil" :class="{ an: t(12) }" style="stroke:none"/><rect x="130" y="168" width="12" height="12" class="teil" :class="{ an: t(13) }" style="stroke:none"/>
      <rect x="116" y="154" width="12" height="12" class="teil" :class="{ an: t(14) }" style="stroke:none"/><rect x="144" y="154" width="12" height="12" class="teil" :class="{ an: t(15) }" style="stroke:none"/>
      <g v-for="b in knoepfe"><circle :cx="b[1]" :cy="b[2]" r="12" class="teil" :class="{ an: t(b[3]) }"/><text :x="b[1]" :y="b[2]" class="schrift">{{ b[0] }}</text></g>
      <circle cx="180" cy="82" r="10" class="teil" :class="{ an: t(16) }"/>
      <rect x="150" y="104" width="16" height="10" rx="5" class="teil" :class="{ an: t(8) }"/><rect x="194" y="104" width="16" height="10" rx="5" class="teil" :class="{ an: t(9) }"/>
    </svg>`,
    setup() { return { S, knoepfe: [['Y', 270, 82, 3], ['X', 246, 106, 2], ['B', 294, 106, 1], ['A', 270, 130, 0]], t: i => !!S.pad.tasten[i] }; },
  };

  /* ---- Bild-Zeichen für Gegenstände und Modi (eigene SVG, damit sie überall gleich aussehen) ---- */
  const ZEICHEN = {
    kiste: '<path d="M6 13 20 6l14 7v14l-14 7-14-7z" fill="#c69a5e"/><path d="m6 13 14 7 14-7M20 20v14" fill="none" stroke="#7a5527" stroke-width="2" stroke-linejoin="round"/><path d="m11 16.2 4.5 2.2M29 16.2l-4.5 2.2" stroke="#7a5527" stroke-width="2" stroke-linecap="round"/>',
    stufe: '<path d="M4 30h32v-9H4z" fill="#9aa2ae"/><path d="M4 21h32l-5-6H9z" fill="#c3c9d2"/><path d="M4 30h4.5l5-9H9zM13.5 30H18l5-9h-4.5zM23 30h4.5l5-9H28z" fill="#f2b544"/>',
    rampe: '<path d="M3 31h34L37 13z" fill="#7f8794"/><path d="M3 31 37 13v-3L3 28z" fill="#aab1bc"/><path d="m12 26 3-1.6M19 22.3l3-1.6M26 18.6l3-1.6" stroke="#22252a" stroke-width="2.4" stroke-linecap="round"/>',
    ball: '<circle cx="20" cy="20" r="14" fill="#fdfdfb"/><path d="M20 6a14 14 0 0 1 12 7c-5 1-9 3-12 7z" fill="#f2715c"/><path d="M34 20a14 14 0 0 1-7 12c-2-4-4-8-7-12z" fill="#5fe3df"/><path d="M13 32a14 14 0 0 1-7-12h14z" fill="#f2b544"/><circle cx="20" cy="20" r="14" fill="none" stroke="#22252a" stroke-opacity=".25" stroke-width="1.5"/>',
    stange: '<rect x="3" y="16" width="34" height="8" rx="4" fill="#fdfdfb"/><path d="M9 16h6v8H9zM21 16h6v8h-6zM33 16a4 4 0 0 1 0 8z" fill="#e5483a"/><path d="M7 16a4 4 0 0 0 0 8z" fill="#e5483a"/>',
    schwelle: '<path d="M3 30h34v-4H3z" fill="#b98d5c"/><path d="M3 26h34l-3-3H6z" fill="#d4ab78"/><path d="M8 26V10h24v16" fill="none" stroke="#9aa2ae" stroke-width="2.4"/>',
    teppich: '<path d="M4 28 12 12h24l-8 16z" fill="#8c3b3b"/><path d="M10 25l5-10h15l-5 10z" fill="none" stroke="#e9d8b4" stroke-width="2"/><ellipse cx="20" cy="20" rx="4" ry="2.5" fill="#26324f"/>',
    kabel: '<path d="M3 26c6-8 10 4 16-4s10 4 14-2" fill="none" stroke="#22252a" stroke-width="3" stroke-linecap="round"/><rect x="31" y="15" width="7" height="6" rx="1" fill="#fdfdfb" stroke="#22252a" stroke-width="1.5"/>',
    spielzeug: '<path d="M5 26v-7l6-1 4-6h10l5 6 5 1v7z" fill="#e5483a"/><path d="M16 13h8l3 5H13z" fill="#bfe3f2"/><circle cx="12" cy="27" r="4" fill="#22252a"/><circle cx="29" cy="27" r="4" fill="#22252a"/>',
    bauklotz: '<path d="M8 14 20 8l12 6v14l-12 6-12-6z" fill="#f2b544"/><path d="m8 14 12 6 12-6M20 20v14" fill="none" stroke="#b07f1f" stroke-width="2"/><text x="13" y="29" font-size="9" font-weight="800" fill="#22252a" font-family="sans-serif">M</text>',
    kissen: '<path d="M6 12c5-3 23-3 28 0 3 5 3 11 0 16-5 3-23 3-28 0-3-5-3-11 0-16z" fill="#5b7db1"/><path d="M8 20h24M20 11v18" stroke="rgba(0,0,0,.25)" stroke-width="1.5"/>',
    stuhl: '<path d="M12 5v19M12 22h17M13 22v13M28 22v13M12 16v19" fill="none" stroke="#a0784f" stroke-width="3" stroke-linecap="round"/><path d="M11 20h19v4H11z" fill="#6b6f78"/>',
    tisch: '<path d="M4 13h32v4H4z" fill="#c9a46b"/><path d="M7 17v17M33 17v17M12 17v13M28 17v13" stroke="#a0784f" stroke-width="3" stroke-linecap="round"/>',
    schrank: '<rect x="9" y="4" width="22" height="32" rx="1.5" fill="#e8e2d6" stroke="#9aa0a6" stroke-width="1.5"/><path d="M20 5v19M10 24h20M10 30h20" stroke="#9aa0a6" stroke-width="1.5"/><path d="M17 12v5M23 12v5" stroke="#6d6f73" stroke-width="2"/>',
    wand: '<path d="M4 6h32v28H4z" fill="#efe6d8"/><path d="M4 30h32v4H4z" fill="#fbf8f2"/><path d="M4 6h32v28H4z" fill="none" stroke="#c3c9d2" stroke-width="1.5"/>',
    spiegel: '<rect x="11" y="3" width="18" height="34" rx="2" fill="#3a3d44"/><rect x="13.5" y="5.5" width="13" height="29" rx="1" fill="#dde3ea"/><path d="M16 12l6-5M16 18l9-8" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/>',
    glas: '<rect x="9" y="3" width="22" height="34" rx="1.5" fill="#cfe6f0" fill-opacity=".45" stroke="#9aa0a6" stroke-width="2.5"/><path d="M14 12l6-5M14 18l10-9" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/><path d="M27 18v6" stroke="#6d6f73" stroke-width="2.4" stroke-linecap="round"/>',
    rasen: '<path d="M4 30 10 16h24l2 14z" fill="#5e8c3a"/><path d="M9 30l1-6M14 30l1-8M19 30l-1-6M24 30l1-7M29 30l1-5M33 30l-1-6" stroke="#8fbf5a" stroke-width="2" stroke-linecap="round"/>',
    weg: '<path d="M14 36 18 4h4l4 32z" fill="#b7afa3"/><path d="M20 8v4M20 17v5M20 27v5" stroke="#fdfdfb" stroke-width="2" stroke-linecap="round"/>',
    pfuetze: '<ellipse cx="20" cy="24" rx="15" ry="7" fill="#6f8796"/><ellipse cx="17" cy="22" rx="6" ry="2" fill="#bcd0dc"/><path d="M27 8c2 3 3 5 3 6a3 3 0 0 1-6 0c0-1 1-3 3-6z" fill="#6fa8d0"/>',
    absatz: '<path d="M3 31h34v-5H3z" fill="#8e877c"/><path d="M3 26h34l-4-4H7z" fill="#c4bdb2"/>',
    bank: '<path d="M6 18h28v3H6zM6 23h28v3H6zM6 10h28v3H6z" fill="#9c7a55"/><path d="M9 13v20M31 13v20" stroke="#3d4248" stroke-width="2.6" stroke-linecap="round"/>',
    baum: '<path d="M18 24h4v12h-4z" fill="#6b4f36"/><circle cx="20" cy="15" r="10" fill="#4f8a3c"/><circle cx="14" cy="19" r="6" fill="#5e9c46"/><circle cx="26" cy="19" r="6" fill="#447a33"/>',
    huegel: '<path d="M3 31c6-12 12-17 17-17s11 5 17 17z" fill="#6e9a45"/><path d="M9 27c4-6 7-9 11-9" fill="none" stroke="#9cc46a" stroke-width="2" stroke-linecap="round"/>',
    kies: '<path d="M4 30 9 20h22l5 10z" fill="#a39b8c"/><circle cx="12" cy="25" r="2" fill="#7e776a"/><circle cx="19" cy="23" r="1.6" fill="#cfc7b8"/><circle cx="25" cy="27" r="2.2" fill="#8d8577"/><circle cx="29" cy="23" r="1.4" fill="#6f695e"/><circle cx="16" cy="28" r="1.5" fill="#d8d1c3"/>',
    kuscheltier: '<circle cx="20" cy="26" r="9" fill="#c89b6d"/><circle cx="20" cy="13" r="7" fill="#c89b6d"/><circle cx="14" cy="8" r="2.6" fill="#c89b6d"/><circle cx="26" cy="8" r="2.6" fill="#c89b6d"/><circle cx="20" cy="15" r="2.6" fill="#e6cfb4"/><circle cx="17.5" cy="12" r="1" fill="#1d1d1f"/><circle cx="22.5" cy="12" r="1" fill="#1d1d1f"/>',
    becher: '<path d="M11 10h16l-1.5 22h-13z" fill="#5fa8d3"/><path d="M27 14c5 0 5 10 0 10" fill="none" stroke="#5fa8d3" stroke-width="2.6"/><ellipse cx="19" cy="10" rx="8" ry="2" fill="#3e86b0"/>',
    stift: '<path d="M6 28 28 9l4 4-22 19-6 1z" fill="#e5483a"/><path d="M6 28l4 4-6 1z" fill="#e8c99a"/>',
    schaumwuerfel: '<path d="M8 14 20 8l12 6v14l-12 6-12-6z" fill="#f2b544"/><path d="m8 14 12 6 12-6M20 20v14" fill="none" stroke="#c48a1c" stroke-width="1.6"/>',
    ring: '<ellipse cx="20" cy="22" rx="14" ry="8" fill="none" stroke="#4fb286" stroke-width="5"/><path d="M8 19a14 8 0 0 1 24 0" fill="none" stroke="#7fd1ac" stroke-width="2" stroke-linecap="round"/>',
    kegel: '<path d="M17 5h6c1 4-1 7-1 10 4 4 7 9 7 13 0 4-3 7-9 7s-9-3-9-7c0-4 3-9 7-13 0-3-2-6-1-10z" fill="#fdfdfb" stroke="#9aa0a6" stroke-width="1.4"/><path d="M15.5 12h9" stroke="#f2715c" stroke-width="2.4"/>',
    wuerfel_gross: '<path d="M5 13 20 5l15 8v17l-15 8-15-8z" fill="#5b9bd5"/><path d="m5 13 15 8 15-8M20 21v17" fill="none" stroke="#3a74a8" stroke-width="1.6"/>',
    laufen: '<path d="M14 7.5a2.5 2.5 0 1 1 5 0 2.5 2.5 0 0 1-5 0M11 22l3-9 5 1 3 4h4M14 13l-4 2-1 5M17 20l-1 6-4 6M18 25l5 3 1 6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>',
    kopf: '<rect x="7" y="11" width="26" height="20" rx="6" fill="none" stroke="currentColor" stroke-width="2.4"/><rect x="13" y="17" width="5" height="7" rx="2" fill="currentColor"/><rect x="22" y="17" width="5" height="7" rx="2" fill="currentColor"/><path d="M14 11 12 5M26 11l2-6" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>',
    arme: '<path d="M15 14h10v14H15zM15 17 8 13l-2-7M25 17l7 4 3 7" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><circle cx="6" cy="5" r="2.2" fill="currentColor"/><circle cx="35.5" cy="29.5" r="2.2" fill="currentColor"/>',
  };
  const zeichen = (n, g) => `<svg viewBox="0 0 40 40" width="${g || 40}" height="${g || 40}" aria-hidden="true">${ZEICHEN[n] || ''}</svg>`;
  /* Belegung ohne Umschalten, gleich wie pad.js */
  const BELEGUNG = [
    ['Linker Knüppel', 'laufen', 'W A S D'],
    ['Rechter Knüppel', 'links/rechts drehen (stufenlos), hoch/runter nicken; gedrückt halten (RS): nur der Kopf schaut zur Seite', 'Pfeile (Umschalt: nur Kopf)'],
    ['LT / RT', 'linken / rechten Arm heben, stufenlos', 'G / H'],
    ['LB / RB', 'Hand öffnen (halten), greifen (loslassen), kurz antippen: winken', 'V / N'],
    ['Linker Stick drücken', 'Spielzeug zu Momo werfen: halten = kräftiger, loslassen = werfen', 'T'],
    ['Steuerkreuz ← →', 'Kopf neigen', 'Q / E'],
    ['Steuerkreuz ↑ ↓', 'Antennen hoch / anlegen', 'R / F'],
    ['Menü', 'Pause und weiter', 'Leertaste'],
  ];

  /* ---- Knüppel auf dem Bildschirm: mit Maus oder Finger ziehen; zeigt auch Controller und Tastatur an ---- */
  const Knueppel = {
    props: { seite: String, text: String },
    template: `<div class="knueppel" :class="{ aktiv: zieht || Math.abs(x) + Math.abs(y) > .05 }" ref="f" @pointerdown="an" @pointermove="zug" @pointerup="aus" @pointercancel="aus"
        role="application" :aria-label="'Knüppel ' + (seite === 'l' ? 'links' : 'rechts') + ': ' + text">
      <i :style="{ transform: 'translate(' + x * 30 + 'px,' + y * 30 + 'px)' }"></i><span>{{ text }}</span></div>`,
    setup(props) {
      const z = reactive({ zieht: false });
      const i = props.seite === 'l' ? 0 : 2, V = MomoPad.virtuell, ax = props.seite === 'l' ? ['lx', 'ly'] : ['rx', 'ry'];
      const setzen = e => {
        const b = e.currentTarget.getBoundingClientRect(), r = b.width / 2;
        let dx = (e.clientX - b.left - r) / (r * 0.62), dy = (e.clientY - b.top - r) / (r * 0.62);
        const l = Math.hypot(dx, dy); if (l > 1) { dx /= l; dy /= l; }
        V[ax[0]] = dx; V[ax[1]] = dy;
      };
      return {
        get zieht() { return z.zieht; },
        x: computed(() => (S.pad.kn || [])[i] || 0), y: computed(() => (S.pad.kn || [])[i + 1] || 0),
        an(e) { z.zieht = true; e.currentTarget.setPointerCapture(e.pointerId); setzen(e); },
        zug(e) { if (z.zieht) setzen(e); },
        aus() { z.zieht = false; V[ax[0]] = 0; V[ax[1]] = 0; },
      };
    },
    unmounted() { MomoPad.virtuell.lx = MomoPad.virtuell.ly = MomoPad.virtuell.rx = MomoPad.virtuell.ry = 0; },
  };

  /* ---- Eigene Auswahlliste: dunkel und gleich in Browser und App (das Systemmenü von <select> war in der App weiß auf weiß) ---- */
  const Auswahl = {
    props: { modelValue: [String, Number], optionen: Array, label: String, praefix: String, links: Boolean },
    emits: ['update:modelValue'],
    template: `<div class="auswahl" ref="w">
      <button type="button" :aria-expanded="offen" aria-haspopup="listbox" :aria-label="label" @click="offen = !offen">
        <span>{{ praefix }}{{ aktuell ? aktuell.name : '–' }}</span>${ic('chevron-down', 16)}</button>
      <div v-if="offen" class="auswahl-liste" :class="{ links }" role="listbox" :aria-label="label">
        <button v-for="o in optionen" :key="o.wert" type="button" role="option" :aria-selected="o.wert === modelValue" @click="waehlen(o.wert)">
          <span>{{ o.name }}</span><small v-if="o.info">{{ o.info }}</small></button></div></div>`,
    data() { return { offen: false }; },
    computed: { aktuell() { return (this.optionen || []).find(o => o.wert === this.modelValue); } },
    methods: {
      waehlen(w) { this.offen = false; this.$emit('update:modelValue', w); },
      draussen(e) { if (this.offen && !this.$refs.w.contains(e.target)) this.offen = false; },
      taste(e) { if (this.offen && e.key === 'Escape') { this.offen = false; e.stopPropagation(); } },
    },
    mounted() { document.addEventListener('pointerdown', this.draussen); document.addEventListener('keydown', this.taste, true); },
    unmounted() { document.removeEventListener('pointerdown', this.draussen); document.removeEventListener('keydown', this.taste, true); },
  };
  const RAUM_INFO = { leer: 'frei, ohne Möbel', zimmer: 'Kinderzimmer', trainingsraum: 'Parcours, Böden, Schränke', draussen: 'Garten am Modern House', modernhaus: '2 Etagen, jedes Zimmer', park: 'See, Spielplatz, Café …', galerie: 'Ausstellung' };
  const RaumWahl = {
    components: { Auswahl },
    template: `<Auswahl label="Welt" :praefix="S.raumLaedt ? 'Welt lädt … ' : 'Welt: '" :optionen="optionen" :model-value="S.welt ? S.welt.raum : 'zimmer'" @update:model-value="setzen"/>`,
    setup() {
      const optionen = computed(() => {
        const r = (S.szene && S.szene.raeume) || {}, nurApp = (S.szene && S.szene.raeume_nur_app) || [];
        return Object.keys(r).filter(k => window.MOMO_OHNE_3D || !nurApp.includes(k)).map(k => ({ wert: k, name: r[k], info: RAUM_INFO[k] || '' }));
      });
      return { S, optionen, setzen(r) { if (!S.welt) return; if (window.MOMO_DURCHSICHTIG && r !== S.welt.raum) raumWechsel(); S.welt.raum = r; D3.raum(r); weltSpeichernLeise(); } };
    },
  };
  // Startpunkt in der Welt: eigene Liste neben der Welt, nur wenn die Welt mehrere Startpunkte hat; Momo steht danach dort neu
  const StartWahl = {
    components: { Auswahl },
    template: `<Auswahl v-if="optionen.length > 1" label="Startpunkt" praefix="Start: " :optionen="optionen" :model-value="wert" @update:model-value="setzen"/>`,
    setup() {
      const optionen = computed(() => (((S.szene && S.szene.starts) || {})[S.welt && S.welt.raum] || []).map(x => ({ wert: x.name, name: x.titel, info: '' })));
      const wert = computed(() => (S.welt && S.welt.start) || (optionen.value[0] || {}).wert);
      return { optionen, wert, setzen(n) { if (!S.welt || n === wert.value) return; S.welt.start = n; if (window.MOMO_DURCHSICHTIG) raumWechsel(4000); senden('/api/welt', { welt: S.welt, nurBild: true }).catch(() => {}); } };
    },
  };
  // Weltwechsel in der App: „lädt …“ ab dem Klick, bis Unreal die neue
  // Karte stehen hat. Unreal meldet momoRaumLaedt('park') beim Start des Ladens und momoRaumLaedt('') danach. Meldet es nach
  // 20 s noch nichts (gleiche Karte, z. B. Leerer Raum und Halle), oder steht nach 90 s noch nichts, verschwindet der Hinweis.
  let raumUhr = null, raumGesehen = false;
  const raumFertig = () => { clearTimeout(raumUhr); S.raumLaedt = false; };
  // Startwechsel in derselben Welt lädt keine Karte: ohne Meldung aus Unreal nach 4 s weg
  function raumWechsel(warten = 20000) {
    clearTimeout(raumUhr); raumGesehen = false; S.raumLaedt = true;
    raumUhr = setTimeout(() => { if (!raumGesehen) raumFertig(); }, warten);
  }
  window.momoRaumLaedt = name => {
    if (name) { raumGesehen = true; S.raumLaedt = true; clearTimeout(raumUhr); raumUhr = setTimeout(raumFertig, 90000); }
    else if (raumGesehen) raumFertig();
  };

  /* ---- Geschenke: Spielzeug, Hindernisse, Möbel und Böden kommen mit dem Lernen dazu (
     die er nicht benutzen kann“). AB_STUFE = Stufe des Lernplans, in der Momo damit umgehen lernt (daten/training_stufen.yaml). ---- */
  const DING_GRUPPEN = [
    { titel: 'Spielzeug', icon: 'gift', arten: ['ball', 'bauklotz', 'schaumwuerfel', 'ring', 'kegel', 'wuerfel_gross', 'kuscheltier', 'spielzeug', 'becher', 'stift'],
      text: 'Spielzeug ist Momos Belohnung fürs Lernen. Mit jeder geschafften Stufe kommt etwas dazu, das er dann auch wirklich benutzen kann.' },
    { titel: 'Hindernisse', icon: 'hindernis', arten: ['schwelle', 'stufe', 'rampe', 'kiste', 'kabel', 'absatz', 'huegel', 'kies', 'stange'],
      text: 'Hindernisse gibt es erst, wenn Momo sie schaffen kann. Höhen entsprechen echten Zentimetern.' },
    { titel: 'Möbel', icon: 'sofa', arten: ['wand', 'kissen', 'stuhl', 'tisch', 'schrank', 'spiegel', 'glas', 'baum', 'bank'],
      text: 'Möbel versperren den Weg. Momo lernt, außen herum zu laufen.' },
    // Kiste, Korb und Regal sind raus, abgelegt wird in die Möbel des Raums
    { titel: 'Boden', icon: 'layers', arten: ['teppich', 'rasen', 'weg', 'pfuetze'],
      text: 'Jeder Boden fühlt sich für Momo anders an, wie im Training.' },
  ];
  const AB_STUFE = { ablagekiste: 0, korb: 0, regal: 0, wand: 2, teppich: 4, schwelle: 5, stufe: 5, bauklotz: 5, rampe: 6, ball: 6.4, kiste: 6.4, ring: 6.4, kegel: 6.4, schaumwuerfel: 6.4,
    wuerfel_gross: 6.4, kuscheltier: 6.6, spielzeug: 6.6, kabel: 6.6, kissen: 6.6, stuhl: 6.6, tisch: 6.6, schrank: 6.6, spiegel: 6.6, glas: 6.6,
    absatz: 6.7, huegel: 6.7, kies: 6.7, rasen: 6.7, weg: 6.7, pfuetze: 6.7, baum: 6.7, bank: 6.9, stange: 15, becher: 22.2, stift: 22.2 };
  const GESCHENK = reactive({ plan: [], frei: {}, haupt: null, quelle: '', geladen: false, gesehen: {}, offen: [], stufenOk: [] });
  try { GESCHENK.gesehen = JSON.parse(localStorage.getItem('momo_geschenke') || '{}'); } catch (e) {}
  const stufeAusPolicy = p => { const m = (p || '').match(/training_kette[\\/]stufe([\d.]+)[\\/]/); return m ? parseFloat(m[1]) : 0; };
  let geschenkeLaeuft = false;
  async function geschenkeLaden() {
    if (geschenkeLaeuft) return;
    geschenkeLaeuft = true;
    let k = null;
    try { k = await holen('/api/kette' + (S.srv ? '?name=' + encodeURIComponent(S.srv) : '')); } catch (e) {}
    if (!S.arten || !Object.keys(S.arten).length) { geschenkeLaeuft = false; return; }
    GESCHENK.plan = (k && k.plan) || [];
    // Frei ist ein Ding: wie bisher bis zur höchsten bestandenen alten Stufe (ohne das Haupttraining 30,
    // sonst brächte Stufe 30 auch Becher und Stift), dazu jede Stufe, die selbst bestanden ist (als Stufe oder als Prüfung im
    // Bericht von 30), und alles, was schon frei war. Gemerkt wird in localStorage; der Dienst hat bei jedem Start einen anderen
    // Port, das Studiofenster damit eine neue, leere Ablage. Deshalb trägt die alte Regel den Stand, die Ablage nur die Sitzung.
    const hauptNr = (GESCHENK.plan.find(s => s.haupt) || {}).nr;
    const bestanden = new Set(), alteStufen = [];
    const merke = (nr, alt) => { const n = parseFloat(nr); bestanden.add(n); if (alt && n !== hauptNr) alteStufen.push(n); };
    if (k) {
      for (const [nr, st] of Object.entries(k.hier || {})) if (st && st.zustand === 'bestanden') merke(nr, true);
      if (k.fern && k.fern.ok) for (const [nr, st] of Object.entries(k.fern.stufen || {})) if (st && st.zustand === 'bestanden') merke(nr, true);
      const b = k.fern && k.fern.ok && k.fern.pruefbericht && k.fern.pruefbericht.stufen;
      if (b) for (const [nr, e] of Object.entries(b)) if (e && e.bestanden) merke(nr, false);
    }
    // Stufen, deren eigene Prüfung bestanden ist (das Haupttraining nur, wenn es selbst bestanden hat): daraus wählt „Los!“ den Stand
    GESCHENK.stufenOk = [...new Set(alteStufen.concat(k && k.fern && k.fern.ok && ((k.fern.stufen || {})[String(hauptNr)] || {}).zustand === 'bestanden' ? [hauptNr] : []))];
    const ausPolicies = Math.max(0, ...(S.policies || []).map(stufeAusPolicy).filter(n => n !== hauptNr));
    const hoechste = alteStufen.length ? Math.max(...alteStufen) : ausPolicies;
    GESCHENK.quelle = bestanden.size ? 'pruefung' : ausPolicies ? 'policy' : '';
    const frei = {};
    for (const a of Object.keys(AB_STUFE)) frei[a] = AB_STUFE[a] <= Math.max(2, hoechste) || bestanden.has(AB_STUFE[a]) || !!GESCHENK.gesehen[a];
    GESCHENK.frei = frei;
    const h = GESCHENK.plan.find(s => s.haupt), hs = h && k && k.fern && k.fern.ok ? (k.fern.stufen || {})[String(h.nr)] || {} : {};
    const hg = h && k && k.fern && k.fern.ok ? (k.fern.gelernt || {})[String(h.nr)] || 0 : 0;
    GESCHENK.haupt = h ? { name: h.name.replace(/\s*\([^)]*\)\s*$/, ''), uebt: hs.zustand === 'laeuft',
      anteil: hs.zustand === 'bestanden' ? 100 : Math.min(100, Math.round(100 * hg / (hs.schritte || h.schritte || 1)))} : null;
    GESCHENK.geladen = true;
    const neu = Object.keys(AB_STUFE).filter(a => frei[a] && !GESCHENK.gesehen[a] && S.arten[a] && AB_STUFE[a] > 2);
    // Leere Ablage (erster Start oder neuer Port nach Neustart): alles, was jetzt frei ist, gilt als ausgepackt. Das Geschenk-
    // Fenster kommt nur für Dinge, die während der Sitzung neu frei werden, nicht bei jedem Start für das Neueste.
    if (k && !localStorage.getItem('momo_geschenke')) {
      neu.forEach(a => { GESCHENK.gesehen[a] = true; });
      try { localStorage.setItem('momo_geschenke', JSON.stringify(GESCHENK.gesehen)); } catch (e) {}
    }
    GESCHENK.offen = neu.filter(a => !GESCHENK.gesehen[a]).sort((x, y) => AB_STUFE[y] - AB_STUFE[x]).slice(0, 3);
    geschenkeLaeuft = false;
  }
  function geschenkGesehen(art) {
    GESCHENK.gesehen[art] = true; GESCHENK.offen = GESCHENK.offen.filter(a => a !== art);
    try { localStorage.setItem('momo_geschenke', JSON.stringify(GESCHENK.gesehen)); } catch (e) {}
  }
  const stufenName = nr => { const s = GESCHENK.plan.find(x => Math.abs(x.nr - nr) < 1e-6); return s ? s.name : ''; };

  const TIPPS = ['Mit gedrückter Maustaste ziehen dreht die Kamera um Momo, das Mausrad holt ihn näher heran.',
    'Mit einem Controller steuerst du Momo wie in einem Spiel: linker Stick laufen, rechter Stick drehen. Einstellen kannst du ihn unter Einstellungen.',
    'Die Leisten links und rechts klappst du mit den Griffen am Rand ein. Dann hast du die ganze Welt im Blick.'];

  /* ---- Seite Steuern & Welt ---- */
  const Steuern = {
    components: { Ansicht, Knueppel, RaumWahl, StartWahl },
    template: `<div class="steuern buehnenseite" :class="{ 'werkzeug-zu': z.panelZu }">
      <Ansicht class="buehne">
        <div class="oben">
          <div class="glas status" :class="S.bild.modus"><span class="punkt" :class="{ an: laeuft }"></span><b>{{ titel }}</b>
            <small v-if="laeuft">{{ zahl(k(0), 2) }} m/s · {{ zahl(k(2), 1) }} rad/s</small></div>
          <span class="platz"></span>
          <RaumWahl/>
          <StartWahl/>
          <button class="rund glas" :aria-pressed="S.folgen" @click="folgen" :title="S.folgen ? 'Kamera folgt Momo (Klick: Kamera bleibt stehen)' : 'Kamera steht (Klick: Momo folgen)'" aria-label="Kamera folgt Momo">${ic('scan-eye', 20)}</button>
          <button class="rund glas" @click="kameraHeim" title="Kamera zurück zu Momo (auch Doppelklick in die Ansicht)" aria-label="Kamera zurück zu Momo">${ic('maximize', 20)}</button>
          <button class="rund glas" @click="kameraGesicht" title="Momo ins Gesicht schauen" aria-label="Momo ins Gesicht schauen">${ic('zoom-in', 20)}</button>
          <button v-if="ohne3d" class="rund glas" :aria-pressed="z.kollisionen" @click="z.kollisionen = !z.kollisionen; kollisionenSenden()" title="Kollisionen zeigen: was in der Physik im Weg steht" aria-label="Kollisionen zeigen">${ic('layers', 20)}</button>
          <button v-if="!ohne3d" class="rund glas" :aria-pressed="augen" @click="augenUm" title="Momos Augen: Bild seiner Kopfkamera" aria-label="Momos Augen: Bild seiner Kopfkamera">${ic('eye', 20)}</button>
          <button v-if="augen" class="rund glas" @click="augenFoto" title="Kamerabild speichern" aria-label="Kamerabild speichern">${ic('camera', 20)}</button>
        </div>
        <div v-if="z.tipp >= 0" class="tipp" role="note">
          <div class="tipp-kopf">TIPP {{ z.tipp + 1 }}/{{ TIPPS.length }}<button type="button" @click="tippWeg" aria-label="Tipps schließen">×</button></div>
          <p>{{ TIPPS[z.tipp] }}</p>
          <div class="tipp-fuss"><button type="button" @click="z.tipp = (z.tipp + 1) % TIPPS.length">Nächster Tipp</button><a href="#hilfe">Anleitung öffnen</a></div>
        </div>
        <transition name="toast"><div v-if="ereignis" class="glas ereignis" :class="ereignis.art" role="status"><b>{{ ereignisTitel }}</b> {{ ereignis.text }}</div></transition>
        <div v-if="S.bild.hinweis" class="glas ereignis" role="status">${ic('info', 16)} {{ S.bild.hinweis }}</div>
        <div v-if="laeuft && S.pad.verbunden && !z.bedienung" class="dock frei">
          <button class="glas klein" @click="z.bedienung = true" title="Knöpfe einblenden">${ic('gamepad-2', 18)} Controller aktiv · Menü = Pause · Knöpfe zeigen</button>
        </div>
        <div v-else class="dock">
          <Knueppel seite="l" text="laufen"/>
          <div class="mitte">
            <button v-if="!laeuft" class="haupt gross" @click="laufen" :disabled="!policy || S.bild.modus === 'laedt'">${ic('play', 22)} {{ S.bild.modus === 'laedt' ? 'Momo wacht auf …' : 'Los!' }}</button>
            <div v-else class="knopfreihe mittig">
              <button class="gross" @click="anhalten">${ic('square', 20)} Stopp</button>
              <button class="glas klein" :aria-expanded="z.mehr" @click="z.mehr = !z.mehr">${ic('sliders-horizontal', 18)} {{ z.mehr ? 'Weniger' : 'Mehr' }}</button>
              <button v-if="S.pad.verbunden" class="glas klein" @click="z.bedienung = false" title="Knöpfe ausblenden, freie Sicht">${ic('eye-off', 18)} Ausblenden</button></div>
            <div v-if="laeuft && z.mehr" class="knopfreihe mittig">
              <button class="gross" @click="zurueck" title="Momo wieder hinstellen">${ic('refresh-cw', 20)} Aufstellen</button>
              <button class="gross" :aria-pressed="S.bild.auto" @click="auto" title="Momo läuft von selbst eine Runde">${ic('waypoints', 20)} Vorführen</button></div>
            <div v-if="laeuft && z.mehr" class="knopfreihe mittig haltung">
              <div class="umschalter" role="group" aria-label="Haltung">
                <button v-for="h in ['stehen', 'sitzen', 'liegen']" :key="h" :aria-pressed="(S.bild.haltung || 'stehen') === h" :disabled="!S.bild.kann_haltung" @click="haltung(h)">{{ h[0].toUpperCase() + h.slice(1) }}</button></div>
              <button :aria-pressed="!!S.bild.ballmodus" :disabled="!S.bild.kann_haltung || !ballDa" @click="ballmodus" :title="ballDa ? 'Momo schiebt den Ball' : 'Erst einen Ball in die Welt stellen'">Ball schieben</button>
              <button :aria-pressed="!!S.bild.selbst_aufstehen" :disabled="!S.bild.kann_haltung" @click="aufstehen" title="Nach einem Sturz versucht Momo 10 s lang, selbst aufzustehen">Selbst aufstehen</button></div>
            <p v-if="laeuft && z.mehr && !S.bild.kann_haltung" class="hilfe">Sitzen, Liegen, Ball und Aufstehen brauchen einen Trainingsstand ab Stufe 21.</p>
            <p v-if="!policy" class="hilfe">Momo hat noch nichts gelernt. Unter Training startest du sein erstes Training.</p>
            <p v-if="S.pad.dreht" class="hilfe">Momo dreht sich.</p>
          </div>
          <Knueppel seite="r" text="drehen"/>
        </div>
        <div v-if="geschenk" class="geschenk-fenster" role="dialog" aria-label="Neues Geschenk für Momo">
          <div class="ueber">GESCHENK FÜR MOMO</div>
          <div class="buehnchen"><div class="strahlen"></div><span class="hops" v-html="zeichen(geschenk, 104)"></span></div>
          <h3>{{ S.arten[geschenk] ? S.arten[geschenk].name : geschenk }}</h3>
          <p>Momo hat {{ stufenName(AB_STUFE[geschenk]) ? '„' + stufenName(AB_STUFE[geschenk]) + '“' : 'Stufe ' + AB_STUFE[geschenk] }} geschafft und kann jetzt damit umgehen. Ab sofort liegt es in der Leiste bereit.</p>
          <div class="knopfreihe"><button class="gold" @click="geschenkHinlegen">In die Welt legen</button><button @click="geschenkSpaeter">Später</button></div>
        </div>
        <button class="griff links" :class="{ zu: leisteZu }" @click="leisteUm" :aria-label="leisteZu ? 'Navigation einblenden' : 'Navigation ausblenden'">${ic('chevron-left', 16)}</button>
        <button class="griff rechts" :class="{ zu: z.panelZu }" @click="panelUm" :aria-label="z.panelZu ? 'Werkzeuge einblenden' : 'Werkzeuge ausblenden'">${ic('chevron-right', 16)}</button>
      </Ansicht>

      <aside class="werkzeug" aria-label="Werkzeuge"><div class="werkzeug-innen">
        <div class="werkzeug-kopf"><h2>Momo</h2><p>Gesten zeigen, Spielzeug hinlegen, Lernstand wählen</p></div>

        <div v-if="ablagen.length" class="karte ablagen"><h2>${ic('gift', 18)} Aufgeräumt</h2>
          <p v-for="a in ablagen" :key="a.id" class="leise" style="margin:4px 0"><b>{{ a.name }}:</b> {{ a.inhalt.length ? a.inhalt.join(', ') : 'noch leer' }}</p></div>
        <div v-if="ding" class="ding">
          <div class="kopfzeile"><b>{{ S.arten[ding.art] ? S.arten[ding.art].name : ding.art }}</b>
            <span class="knopfreihe">
              <div class="umschalter"><button :aria-pressed="werkzeug === 'translate'" @click="setWerkzeug('translate')">Schieben</button>
                <button :aria-pressed="werkzeug === 'rotate'" @click="setWerkzeug('rotate')">Drehen</button></div>
              <button class="rund rot" @click="entfernen(ding.id)" aria-label="Gegenstand entfernen" title="Entfernen">${ic('trash-2', 18)}</button></span></div>
          <div class="masse">
            <label class="feld" v-for="(v, k) in ding.mass" :key="k">{{ massName(k) }}<input type="number" :step="k === 'neigung' ? 1 : 0.01" v-bind="massGrenzen(k)" v-model.number="ding.mass[k]" @change="weltSpeichern"></label>
            <label class="feld">Drehung °<input type="number" step="5" v-model.number="ding.drehung" @change="weltSpeichern"></label></div>
          <p v-if="dingZuHoch" class="hinweis warnung">${ic('triangle-alert', 16)} Höher als 4 cm: Momo steigt nicht darüber, er läuft dagegen.</p>
          <p v-if="dingGreifbar" class="hinweis">${ic('info', 16)} Wiegt {{ dingGreifbar.masse_g }} g. {{ dingGreifbar.tragbar ? 'Momo kann es tragen, sobald er „Tragen“ gelernt hat.' : 'Zu schwer für Momos Hand.' }}</p>
          <p v-if="dingUntrainiert" class="hinweis warnung">${ic('triangle-alert', 16)} Diesen Gegenstand kennt das Training noch nicht.</p>
          <p v-if="dingHindernis" class="hinweis">Höher als 4 cm: Momo läuft nicht darüber, sondern muss ausweichen.</p>
          <p v-if="ding.art === 'spiegel' || ding.art === 'glas'" class="hinweis">Momo sieht sich darin selbst.</p>
          <p v-if="ding.art === 'rampe'" class="hinweis">Rampen gehen bis {{ neigungMax }}°, steiler stellt das Studio nicht ein.</p>
        </div>

        <section class="gruppe-k" :class="{ offen: offen.Gesten }">
          <button class="gruppe-kopf" :aria-expanded="!!offen.Gesten" @click="klappen('Gesten')">${ic('sparkles', 20)}<span class="titel">Gesten</span><span class="info">{{ gestenKurz.length }}</span><span class="pfeil">${ic('chevron-down', 16)}</span></button>
          <template v-if="offen.Gesten"><p class="gruppe-text">Momo zeigt die Geste sofort, in der Welt und am echten Momo, wenn er verbunden ist.</p>
            <div class="gruppe-inhalt gesten-kacheln"><button v-for="g in gestenKurz.slice(0, z.alleGesten ? 99 : 12)" :key="g.name" @click="geste(g.name)">{{ g.name }}</button>
              <button v-if="gestenKurz.length > 12" class="klein" @click="z.alleGesten = !z.alleGesten">{{ z.alleGesten ? 'Weniger' : 'Alle ' + gestenKurz.length }}</button></div></template>
        </section>

        <section v-for="g in gruppen" :key="g.titel" class="gruppe-k" :class="{ offen: offen[g.titel] }">
          <button class="gruppe-kopf" :aria-expanded="!!offen[g.titel]" @click="klappen(g.titel)"><span v-html="ic(g.icon, 20)" style="display:contents"></span><span class="titel">{{ g.titel }}</span><span class="info">{{ g.info }}</span><span class="pfeil">${ic('chevron-down', 16)}</span></button>
          <template v-if="offen[g.titel]">
            <p class="gruppe-text">{{ g.text }}</p>
            <div class="gruppe-inhalt">
              <div v-if="g.naechstes" class="geschenk-naechstes">${ic('gift', 22)}<div style="flex:1;min-width:0"><b>Nächstes Geschenk: {{ g.naechstes.name }}</b>
                <small>kommt, wenn Momo {{ g.naechstes.stufe ? '„' + g.naechstes.stufe + '“' : 'die nächste Prüfung' }} schafft{{ g.naechstes.haupt && g.naechstes.haupt.uebt ? ' · Momo übt gerade: ' + g.naechstes.haupt.anteil + ' %' : '' }}</small>
                <div class="balken"><i :style="{ width: g.naechstes.anteil + '%' }"></i></div></div></div>
              <div class="kacheln3">
                <button v-for="d in g.dinge" :key="d.art" class="ding-kachel" :class="{ zu: d.zu, neu: d.neu }" :aria-disabled="d.zu" :title="d.titel" @click="!d.zu && hinzu(d.art)">
                  <span v-if="d.zu" class="schloss">${ic('lock', 11)}</span><span v-else-if="d.neu" class="neu-marke">NEU</span>
                  <span v-html="zeichen(d.art, 40)" style="display:contents"></span>{{ d.name }}<small>{{ d.unter }}</small></button>
              </div>
              <template v-if="g.titel === 'Boden' && S.welt">
                <label class="feld" style="margin-top:12px">Reibung: {{ S.welt.reibung < .3 ? 'glatt' : S.welt.reibung > 1 ? 'griffig' : 'normal' }} ({{ zahl(S.welt.reibung, 2) }})
                  <input type="range" min="0.1" max="2" step="0.05" v-model.number="S.welt.reibung" @change="weltSpeichern" aria-label="Reibung des Bodens"></label>
                <p v-if="reibRot" class="hinweis krit">${ic('triangle-alert', 16)} So glatt kommt Momo diese Rampe nicht hoch.</p>
                <p v-else-if="reibGelb" class="hinweis warnung">${ic('triangle-alert', 16)} Glatter Boden mit Schräge oder Kante ist noch nicht trainiert.</p>
                <button class="rot klein" style="margin-top:10px" @click="leeren" :disabled="!S.welt.dinge.length">${ic('trash-2', 16)} Alles wegräumen</button>
              </template>
            </div>
          </template>
        </section>

        <section class="gruppe-k" :class="{ offen: offen.Lernstand }">
          <button class="gruppe-kopf" :aria-expanded="!!offen.Lernstand" @click="klappen('Lernstand')">${ic('activity', 20)}<span class="titel">Lernstand</span><span class="info">{{ policy ? stufeText : 'noch keiner' }}</span><span class="pfeil">${ic('chevron-down', 16)}</span></button>
          <template v-if="offen.Lernstand"><p class="gruppe-text">Welchen Trainingsstand Momo in der Welt benutzt. Neuere Stufen können mehr.</p>
            <div class="gruppe-inhalt">
              <div class="lern-liste katalog" v-if="S.policyKatalog.length">
                <button v-for="p in S.policyKatalog" :key="p.pfad" :aria-pressed="policy === p.pfad" :disabled="!!p.fehler" @click="policy = p.pfad">
                  <span class="kopf"><b>{{ p.name }}</b><span v-if="p.status || p.fehler" class="status" :class="p.fehler ? 'krit' : ''">{{ p.fehler || p.status }}</span><span v-if="p.pfad === S.policyStandard" class="status">Standard</span></span>
                  <small>{{ p.beschreibung }}</small></button>
                <button class="alle" @click="alleStaende = !alleStaende" :aria-expanded="alleStaende">{{ alleStaende ? 'Weitere Stände ausblenden' : 'Alle Trainingsstände zeigen (' + S.policies.length + ')' }}</button></div>
              <div class="lern-liste" v-if="S.policies.length && (!S.policyKatalog.length || alleStaende)">
                <button v-for="p in policiesKurz" :key="p.pfad" :aria-pressed="policy === p.pfad" :disabled="S.policyKatalog.some(k => k.pfad === p.pfad && k.fehler)" @click="policy = p.pfad"><b>{{ p.stufe }}</b><small>{{ p.text }}</small></button></div>
              <p v-if="!S.policies.length" class="hinweis">Noch kein Trainingsstand auf diesem Rechner. Unter Training startest du das erste Training.</p>
              <p v-if="probe" class="hinweis" style="margin-top:8px">Ein Probelauf zeigt nur, dass die Kette funktioniert: Momo steht, läuft aber noch nicht.</p>
              <a class="knopflink" href="#training">${ic('list-checks', 18)} Zum Lernplan</a></div></template>
        </section>
        <div class="werkzeug-fuss">Momo Studio · Koreva eG</div>
      </div></aside></div>`,
    setup() {
      // Vorgabe für „Los!“: der festgelegte Stand (daten/studio_policy.json), ohne Festlegung der höchste Stand, dessen Stufe ihre Prüfung bestanden hat, sonst der höchste überhaupt. Hat der Nutzer selbst einen
      // Stand gewählt, bleibt der.
      const besterStand = () => {
        if (S.policyStandard && (S.policies || []).includes(S.policyStandard)) return S.policyStandard;
        const alle = [...(S.policies || [])].sort((a, b) => stufeAusPolicy(b) - stufeAusPolicy(a));
        return alle.find(p => GESCHENK.stufenOk.includes(stufeAusPolicy(p))) || alle[0] || '';
      };
      const merk = (k, v) => { try { if (v == null) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) {} return null; };
      const z = reactive({ policy: besterStand(), alleStaende: false, bearbeiten: false, neu: {}, werkzeug: 'translate', augen: false, mehr: false, bedienung: false,
        // Tipps nur beim ersten Start: schon beim Zeigen gemerkt
        tipp: merk('momo_tipps_weg') === '1' ? -1 : (merk('momo_tipps_weg', '1'), 0), panelZu: merk('momo_werkzeug_zu') === '1', alleGesten: false, geschenkWeg: false,
        offen: Object.assign({ Gesten: true, Spielzeug: true }, JSON.parse(merk('momo_gruppen') || '{}')), kollisionen: false });
      // Ansicht „Kollisionen zeigen“: nach einem Raumwechsel die Quader des neuen Raums schicken (der Dienst baut erst um)
      const kollisionenSenden = () => senden('/api/app/kollisionen', { an: z.kollisionen }).catch(() => {});
      // Aufräumen: alle 2 s nachsehen, was in Kiste, Korb und Regal liegt (nur wenn es welche gibt)
      const ablageInhalt = reactive({ d: {} });
      const ablageTakt = setInterval(() => {
        if (!S.welt || !S.welt.dinge.some(d => ['ablagekiste', 'korb', 'regal'].includes(d.art))) return;
        holen('/api/ablage').then(r => { ablageInhalt.d = r.inhalt || {}; }).catch(() => {});
      }, 2000);
      onUnmounted(() => clearInterval(ablageTakt));
      const ablagen = computed(() => !S.welt ? [] : S.welt.dinge.filter(d => ['ablagekiste', 'korb', 'regal'].includes(d.art)).map(a => ({
        id: a.id, name: (S.arten[a.art] || {}).name || a.art,
        inhalt: (ablageInhalt.d[a.id] || []).map(i => { const x = S.welt.dinge.find(d => d.id === i); return x ? ((S.arten[x.art] || {}).name || x.art) : i; }) })));
      watch(() => S.welt && S.welt.raum, () => { if (z.kollisionen) setTimeout(kollisionenSenden, 1500); });
      let selbstGewaehlt = false;
      watch(() => S.policies, () => { if (!z.policy || !S.policies.includes(z.policy)) z.policy = besterStand(); geschenkeLaden(); });
      watch(() => GESCHENK.stufenOk, () => { if (!selbstGewaehlt) z.policy = besterStand(); });
      if (!GESCHENK.geladen) geschenkeLaden();
      const vorne = ['Winken rechts', 'Freuen', 'Begrüßen', 'Arme hoch', 'Zwinkern', 'Verliebt', 'Erschrecken', 'Traurig', 'Nachdenken', 'Gähnen', 'Verbeugen', 'Schulterzucken'];
      const leisteZu = reactive({ an: document.documentElement.classList.contains('leiste-zu') });
      const gruppen = computed(() => DING_GRUPPEN.map(g => {
        const da = g.arten.filter(a => S.arten[a]);
        const istFrei = a => !!GESCHENK.frei[a];
        const offenDa = da.filter(istFrei);
        const naechsteArt = da.filter(a => !istFrei(a)).sort((x, y) => AB_STUFE[x] - AB_STUFE[y])[0];
        const H = GESCHENK.haupt;
        let text = g.text;
        if (g.titel === 'Spielzeug' && !offenDa.length) text = 'Noch keine Geschenke. Sobald Momo die ersten Stufen geschafft hat, bekommt er sein erstes Spielzeug.';
        return {
          titel: g.titel, icon: g.icon, text,
          info: offenDa.length === da.length ? String(da.length) : offenDa.length + ' / ' + da.length,
          // Fortschritt zum nächsten Geschenk = Fortschritt des Haupttrainings, denn dort lernt Momo alles auf einmal
          naechstes: naechsteArt ? { name: S.arten[naechsteArt].name, ab: AB_STUFE[naechsteArt], stufe: stufenName(AB_STUFE[naechsteArt]).replace(/\s*\([^)]*\)\s*$/, ''),
            haupt: H, anteil: H ? Math.max(4, H.anteil) : 4 } : null,
          dinge: da.map(a => {
            const zu = !istFrei(a);
            return { art: a, name: S.arten[a].name, zu, neu: !zu && GESCHENK.offen.includes(a), unter: zu ? 'kommt noch' : '',
              titel: zu ? S.arten[a].name + ': kommt mit Stufe ' + AB_STUFE[a] + (stufenName(AB_STUFE[a]) ? ' („' + stufenName(AB_STUFE[a]) + '“)' : '') : S.arten[a].name + ' vor Momo hinstellen' };
          }),
        };
      }));
      return {
        S, D3, zahl, weltSpeichern, BELEGUNG, zeichen, z, TIPPS, AB_STUFE, stufenName, gruppen, ic, kollisionenSenden, ablagen,
        ohne3d: !!window.MOMO_OHNE_3D,
        offen: computed(() => z.offen),
        get leisteZu() { return leisteZu.an; },
        klappen(t) { z.offen = Object.assign({}, z.offen, { [t]: !z.offen[t] }); merk('momo_gruppen', JSON.stringify(z.offen)); },
        panelUm() { z.panelZu = !z.panelZu; merk('momo_werkzeug_zu', z.panelZu ? '1' : '0'); },
        leisteUm() { leisteZu.an = !leisteZu.an; document.documentElement.classList.toggle('leiste-zu', leisteZu.an); merk('momo_leiste_zu', leisteZu.an ? '1' : '0'); },
        tippWeg() { z.tipp = -1; merk('momo_tipps_weg', '1'); },
        geschenk: computed(() => (!z.geschenkWeg && GESCHENK.offen[0]) || null),
        geschenkHinlegen() { const a = GESCHENK.offen[0]; geschenkGesehen(a); if (S.welt) this.hinzu(a); },
        geschenkSpaeter() { z.geschenkWeg = true; },
        stufeText: computed(() => { const n = stufeAusPolicy(z.policy); return n ? 'Stufe ' + n : 'eigenes Training'; }),
        policiesKurz: computed(() => [...S.policies].sort((a, b) => stufeAusPolicy(b) - stufeAusPolicy(a)).map(p => {
          const n = stufeAusPolicy(p);
          return { pfad: p, stufe: n ? 'Stufe ' + n : 'Eigenes', text: (n && stufenName(n)) || policyName(p) };
        })),
        get augen() { return z.augen; },
        get alleStaende() { return z.alleStaende; }, set alleStaende(v) { z.alleStaende = v; },
        get policy() { return z.policy; }, set policy(v) { z.policy = v; selbstGewaehlt = true; },
        get bearbeiten() { return z.bearbeiten; }, set bearbeiten(v) { z.bearbeiten = v; },
        get neu() { return z.neu; }, get werkzeug() { return z.werkzeug; },
        kurz: policyName,
        laeuft: computed(() => S.bild.modus === 'policy'),
        ding: computed(() => (S.welt ? S.welt.dinge.find(d => d.id === S.gewaehlt) : null)),
        rampe: computed(() => !!(S.welt && S.welt.dinge.some(d => d.art === 'rampe' && (d.mass.neigung || 0) >= 3))),
        gestenKurz: computed(() => { const n = S.gesten.filter(g => !g.name.startsWith('Bereich')); return [...vorne.map(v => n.find(g => g.name === v)).filter(Boolean), ...n.filter(g => !vorne.includes(g.name))]; }),
        probe: computed(() => (S.bild.policy || z.policy || '').includes('_probe')),
        titel: computed(() => S.bild.pausiert ? 'Pause' : ({ policy: S.bild.auto ? 'Momo führt vor' : 'Momo ist wach', laedt: 'Momo wacht auf …', pose: 'Momo wartet', physik: 'Physik ohne Policy', geste: 'Momo zeigt eine Geste' })[S.bild.modus] || ''),
        k: i => (S.bild.kommando ? S.bild.kommando[i] : 0),
        ereignis: computed(() => { const e = S.bild.ereignis; return e && S.uhr - e.t < 5 ? e : null; }),
        ereignisTitel: computed(() => ({ satz: 'Momo würde sagen:', musik: 'Musik:', geste: '', pause: '', fehler: '' })[(S.bild.ereignis || {}).art] || ''),
        geaendert: computed(() => S.teile.some(t => t.geaendert)),
        wirkungY: computed(() => { const t = S.teile.find(x => x.teil === 'Y'); return t ? wirkung(t) : '–'; }),
        wirkung,
        laufen: versuch(() => senden('/api/modus', { modus: 'policy', onnx: z.policy })),
        haltung: versuch(h => senden('/api/haltung', { haltung: h })),
        ballmodus: versuch(() => senden('/api/ballmodus', { an: !S.bild.ballmodus })),
        aufstehen: versuch(() => senden('/api/aufstehen', { an: !S.bild.selbst_aufstehen })),
        ballDa: computed(() => !!(S.welt && S.welt.dinge.some(d => d.art === 'ball'))),
        neigungMax: computed(() => { const r = (S.dinge || []).find(d => d.neigung_max); return r ? r.neigung_max : 10; }),
        massGrenzen(k) {
          if (k === 'neigung') { const r = (S.dinge || []).find(d => d.neigung_max), m = r ? r.neigung_max : 10; return { min: -m, max: m }; }
          const d = S.welt ? S.welt.dinge.find(x => x.id === S.gewaehlt) : null;
          if (k === 'durchmesser' && d && d.art === 'ball') return { min: 0.04, max: 0.2 };
          if (k === 'grad') return { min: 1, max: 6, step: 0.5 };
          if ((k === 'laenge' || k === 'breite') && d && d.art === 'huegel') return { min: 1, max: 3, step: 0.1 };
          if (k === 'hoehe' && d && d.art === 'kies') return { min: 0.002, max: 0.01, step: 0.001 };
          return {};
        },
        dingGreifbar: computed(() => { const d = (S.dinge || []).find(x => x.id === S.gewaehlt); return d && d.greifbar ? d.greifbar : null; }),
        dingUntrainiert: computed(() => !!(S.dinge || []).find(d => d.id === S.gewaehlt && d.untrainiert)),
        dingHindernis: computed(() => { const d = (S.dinge || []).find(x => x.id === S.gewaehlt); return !!(d && d.hindernis && !['kiste', 'stufe'].includes(d.art)); }),
        dingZuHoch: computed(() => { const d = S.welt ? S.welt.dinge.find(x => x.id === S.gewaehlt) : null; return !!(d && (d.art === 'kiste' || d.art === 'stufe') && d.mass.hoehe > 0.04); }),
        reibGelb: computed(() => !!(S.welt && S.welt.reibung < 0.3 && S.welt.dinge.some(d => ['rampe', 'stufe', 'kiste'].includes(d.art)))),
        reibRot: computed(() => !!(S.welt && S.welt.dinge.some(d => d.art === 'rampe' && Math.tan(Math.abs(d.mass.neigung || 0) * Math.PI / 180) > 0.7 * S.welt.reibung))),
        anhalten: versuch(() => senden('/api/modus', { modus: 'pose' })),
        zurueck: versuch(() => senden('/api/reset')),
        auto: versuch(() => senden('/api/auto', { an: !S.bild.auto })),
        folgen() { S.folgen = !S.folgen; D3.folgen = S.folgen; if (window.MOMO_OHNE_3D) kameraApp(S.folgen ? 'folgen' : 'stehen'); },
        kameraHeim() { if (window.MOMO_OHNE_3D) { S.folgen = true; kameraApp('heim'); } else D3.heim(); },
        kameraGesicht() { if (window.MOMO_OHNE_3D) { S.folgen = true; kameraApp('gesicht'); } else D3.ansicht('gesicht'); },
        augenUm() { z.augen = D3.augenUmschalten(); },
        augenFoto: versuch(async () => {
          const url = await D3.augenBild(), a = document.createElement('a');
          a.href = url; a.download = 'momos_augen_' + new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19) + '.png'; a.click();
          melde('Kamerabild gespeichert (Ordner Downloads).');
        }),
        lieblingSetzen: versuch(async (t, name) => {
          const r = await senden('/api/controller', { studio: Object.assign({}, S.studioGesten, { [t]: name }) });
          S.studioGesten = r.studio; melde(t + ': ' + name);
        }),
        geste: versuch(async name => { await senden('/api/geste', { name }); }),
        beginnen() { z.neu = {}; S.teile.forEach(t => { if (t.belegung) z.neu[t.teil] = Object.assign({}, t.belegung); }); z.bearbeiten = true; },
        vorgabe() { S.teile.forEach(t => { if (t.vorgabe) z.neu[t.teil] = Object.assign({}, t.vorgabe); }); },
        belegungSpeichern: versuch(async () => {
          const r = await senden('/api/controller', { belegung: z.neu });
          S.teile = r.teile; MomoPad.zuordnen(r.teile); z.bearbeiten = false; melde('Belegung gespeichert.');
        }),
        hinzu(art) {
          const a = S.arten[art], id = Math.random().toString(16).slice(2, 10);
          const rumpf = D3.koerper[D3.rumpf], vor = 0.7 + 0.25 * (S.welt.dinge.length % 4);       // vor Momo, nicht unter seine Füße
          const q = rumpf ? new THREE.Euler().setFromQuaternion(rumpf.quaternion, 'ZYX').z : 0, p = rumpf ? rumpf.position : { x: 0, y: 0 };
          S.welt.dinge.push({ id, art, mass: Object.assign({}, a.mass), pos: [+(p.x + vor * Math.cos(q)).toFixed(3), +(p.y + vor * Math.sin(q)).toFixed(3)], drehung: Math.round(q * 180 / Math.PI), farbe: a.farbe });
          S.gewaehlt = id;
          weltSpeichern();
        },
        entfernen(id) { S.welt.dinge = S.welt.dinge.filter(d => d.id !== id); if (S.gewaehlt === id) S.gewaehlt = null; weltSpeichern(); },
        async leeren() { if (await frage('Alle Gegenstände entfernen?')) { S.welt.dinge = []; S.gewaehlt = null; weltSpeichern(); } },
        setWerkzeug(w) { z.werkzeug = w; D3.werkzeug(w); },
        massName: k => ({ laenge: 'Länge m', breite: 'Breite m', hoehe: 'Höhe m', durchmesser: 'Durchmesser m', dicke: 'Dicke m', neigung: 'Neigung °', grad: 'Steigung °' })[k] || k,
      };
    },
  };
  function wirkung(t) {
    if (!t.belegung) return t.fest || t.original || '';
    const b = t.belegung;
    if (b.art === 'antenne') return (t.teil === 'LT' ? 'rechte' : 'linke') + ' Antenne, je weiter gedrückt, desto weiter';
    if (b.art === 'geste') return 'Geste „' + b.wert + '“';
    if (b.art === 'satz') return '„' + b.wert + '“';
    if (b.art === 'musik') return { stopp: 'Musik aus', weiter: 'Musik: nächster Titel', zurueck: 'Musik: Titel zurück' }[b.wert] || 'Musik';
    return S.tArten[b.art] || b.art;
  }

  /* ---- Lernkurve ---- */
  const Kurve = {
    props: { punkte: Array, onnx: Array },
    emits: ['waehlen'],
    template: `<svg viewBox="0 0 760 250" role="img" :aria-label="'Lernkurve, ' + punkte.length + ' Auswertungen'">
      <line v-for="g in gitter" class="achse" x1="50" :x2="745" :y1="g.y" :y2="g.y"/>
      <text v-for="g in gitter" class="beschr" x="44" :y="g.y + 4" text-anchor="end">{{ g.t }}</text>
      <text class="beschr" x="50" y="244">0</text><text class="beschr" x="745" y="244" text-anchor="end">{{ mio(xmax) }} Schritte</text>
      <path v-if="band" class="band" :d="band"/><path v-if="linie" class="linie" :d="linie"/>
      <circle v-for="p in pkte" class="pkt" :cx="p.x" :cy="p.y" r="5" @click="$emit('waehlen', p.s)"><title>{{ mio(p.s) }} Schritte · Belohnung {{ zahl(p.r, 1) }}{{ p.hat ? ' – antippen zum Ansehen' : '' }}</title></circle>
    </svg>`,
    setup(props) {
      const xmax = computed(() => Math.max(1, ...props.punkte.map(p => p[0])));
      const ys = computed(() => props.punkte.flatMap(p => [p[1] - (p[2] || 0), p[1] + (p[2] || 0)]).filter(v => isFinite(v)));
      const ymin = computed(() => Math.min(0, ...ys.value)), ymax = computed(() => Math.max(1, ...ys.value));
      const X = s => 50 + s / xmax.value * 695, Y = r => 220 - (r - ymin.value) / (ymax.value - ymin.value || 1) * 205;
      const pkte = computed(() => props.punkte.filter(p => isFinite(p[1])).map(p => ({ x: X(p[0]), y: Y(p[1]), s: p[0], r: p[1], hat: (props.onnx || []).some(o => o.schritt === p[0]) })));
      return {
        mio, zahl, xmax, pkte,
        gitter: computed(() => [0, .25, .5, .75, 1].map(f => { const v = ymin.value + f * (ymax.value - ymin.value); return { y: Y(v), t: zahl(v, 0) }; })),
        linie: computed(() => pkte.value.length ? 'M' + pkte.value.map(p => p.x.toFixed(1) + ' ' + p.y.toFixed(1)).join(' L') : ''),
        band: computed(() => {
          const p = props.punkte.filter(q => isFinite(q[1]) && isFinite(q[2]));
          if (p.length < 2) return '';
          return 'M' + p.map(q => X(q[0]).toFixed(1) + ' ' + Y(q[1] + q[2]).toFixed(1)).join(' L') + ' L' + p.slice().reverse().map(q => X(q[0]).toFixed(1) + ' ' + Y(q[1] - q[2]).toFixed(1)).join(' L') + ' Z';
        }),
      };
    },
  };

  /* ---- Lernplan: oben das Haupttraining „Laufen überall“ (Stufe mit haupt: true),
     darunter die alten Stufen als Prüfungen. Ergebnis aus pruefbericht_stufe30.json, solange es den nicht gibt aus stand.json.
     Starten und Pause laufen über ~/momo_warteschlange/fortsetzen.sh und anhalten.sh (/api/fern/skript). ---- */
  const TEMPO_SCHRITTE_S = 6800;                                          // gemessen auf trainingsrechner (RTX 4090), 01.12.2026
  const Lernplan = {
    template: `<div class="karte lernplan">
      <div v-if="!k" class="hinweis">{{ laedt ? 'Frage den Trainingsrechner …' : 'Noch nichts geladen.' }}</div>
      <template v-else>
        <div class="haupt-training" :class="phase.art">
          <div class="haupt-kopf">${ic('activity', 26)}<div><h2>{{ haupt ? kurz(haupt.name) : 'Training' }}</h2>
            <p>{{ haupt ? haupt.kann : '' }}</p></div>
            <span class="pille glas" :class="phase.farbe"><span class="punkt" :class="{ an: phase.art === 'lernt' || phase.art === 'probe' || phase.art === 'pruefung' }"></span>{{ phase.marke }}</span></div>
          <p class="haupt-satz">{{ phase.satz }}</p>
          <div class="haupt-balken" v-if="phase.balken"><i :style="{ width: phase.anteil + '%' }"></i><b>{{ phase.anteil }} %</b></div>
          <p class="haupt-klein" v-if="phase.klein">{{ phase.klein }}</p>
          <p class="haupt-klein" v-if="alt">Ein altes Training läuft noch zu Ende: „{{ kurz(alt.name) }}“, {{ alt.anteil }} %. {{ k.fern.haupt_sitzung ? 'Danach beginnt Momo von selbst.' : 'Du kannst trotzdem schon starten, Momo wartet dann, bis es fertig ist.' }}</p>
          <div class="knopfreihe">
            <button v-if="knopf" class="haupt gross" @click="skript('fortsetzen')" :disabled="!!z.skript">${ic('play', 20)} {{ z.skript === 'fortsetzen' ? 'Startet …' : knopf }}</button>
            <button v-if="k.fern.haupt_sitzung" class="gross" @click="skript('anhalten')" :disabled="!!z.skript">${ic('square', 20)} {{ z.skript === 'anhalten' ? 'Hält an …' : 'Pause' }}</button>
            <span style="flex:1"></span>
            <button class="klein" @click="holen" :disabled="!k.fern.ok">Gelerntes ins Studio holen</button></div>
          <p v-if="z.skriptText" class="haupt-klein" :class="{ krit: !z.skriptOk }">{{ z.skriptText }}</p>
          <p class="hinweis krit" v-if="!k.fern.ok">{{ k.fern.fehler }}</p>
        </div>

        <details class="klapp pruefungen">
          <summary><span>${ic('list-checks', 20)} Prüfungen <small>{{ geschafft }} von {{ pruefungen.length }} geschafft</small></span>
            <span class="pruef-punkte" aria-hidden="true"><i v-for="p in pruefungen" :key="p.nr" :class="p.lage"></i></span></summary>
          <p class="hinweis">{{ k.fern.pruefbericht ? 'So hat „' + kurz(haupt && haupt.name) + '“ die alten Strecken geschafft (Prüfung vom ' + datum(k.fern.pruefbericht.zeit) + ').' : 'Wenn Momo fertig geübt hat, läuft er alle diese Strecken noch einmal ab. Bis dahin steht hier, was die alten Einzeltrainings geschafft haben.' }}</p>
          <ol class="stufen pruefliste">
            <li v-for="p in pruefungen" :key="p.nr" :class="p.lage">
              <span class="nr" v-html="zeichen(p.lage)"></span>
              <div><b>{{ kurz(p.name) }}</b><p>{{ p.kann }}</p><p v-if="p.werte" class="werte">{{ p.werte }}</p></div>
              <span class="lage" :class="{ gut: p.lage === 'gut', krit: p.lage === 'nein', warn: p.lage === 'uebt' }">{{ p.text }}</span></li></ol>
        </details>
        <details class="klapp protokoll" v-if="(k.fern.haupt_log || []).length || (k.fern.ende || []).length">
          <summary><span>${ic('wrench', 18)} Protokoll <small>für Erwachsene</small></span></summary>
          <pre class="log">{{ [...(k.fern.haupt_log || []), ...(k.fern.ende || []).slice(-4)].join('\\n') }}</pre></details>
      </template></div>`,
    setup() {
      const z = reactive({ k: null, laedt: false, skript: '', skriptText: '', skriptOk: false });
      let uhr = null;
      const laden = versuch(async () => { z.laedt = true; try { z.k = await holen('/api/kette?name=' + encodeURIComponent(S.srv)); } finally { z.laedt = false; } });
      const skript = versuch(async art => {
        if (art === 'anhalten' && !await frage('Pause machen? Momos Stand wird gesichert, später geht es genau hier weiter.', 'Pause')) return;
        z.skript = art; z.skriptText = '';
        try { const r = await senden('/api/fern/skript', { name: S.srv, art }); z.skriptText = r.text; z.skriptOk = r.ok; melde(r.ok ? (art === 'fortsetzen' ? 'Momo trainiert.' : 'Momo macht Pause.') : 'Hat nicht geklappt, siehe Meldung', r.ok ? 'gut' : 'krit'); laden(); }
        finally { z.skript = ''; }
      });
      // „Laufen überall (eine Lauf-Policy, Geländegitter)“ → „Laufen überall“, „Untergründe (6b)“ → „Untergründe“
      const kurz = n => String(n || '').replace(/\s*\([^)]*\)\s*$/, '');
      const datum = t => (t || '').slice(8, 10) + '.' + (t || '').slice(5, 7) + '. ' + uhrzeit(t);
      const plan = computed(() => (z.k ? z.k.plan : []));
      const haupt = computed(() => plan.value.find(s => s.haupt) || null);
      const stand = nr => (z.k && z.k.fern.ok && z.k.fern.stufen[String(nr)]) || (z.k && z.k.hier[String(nr)]) || {};
      const gelernt = nr => (z.k && z.k.fern.ok && (z.k.fern.gelernt || {})[String(nr)]) || 0;
      const alt = computed(() => {
        const s = plan.value.find(x => !x.haupt && stand(x.nr).zustand === 'laeuft');
        if (!s) return null;
        const ziel = stand(s.nr).schritte || s.schritte || 1;
        return { name: s.name, anteil: Math.min(100, Math.round(100 * gelernt(s.nr) / ziel)) };
      });
      const phase = computed(() => {
        const h = haupt.value, f = (z.k && z.k.fern) || {};
        if (!h) return { art: 'leer', marke: '–', satz: 'Im Lernplan ist kein Haupttraining eingetragen.' };
        const st = stand(h.nr), ziel = st.schritte || h.schritte || 1, g = gelernt(h.nr), anteil = Math.min(100, Math.round(100 * g / ziel));
        const log = (f.haupt_log || []).join('\n');
        const rest = Math.max(0, (h.schritte || ziel) - g) / TEMPO_SCHRITTE_S / 3600;
        const restText = rest >= 1 ? 'noch etwa ' + zahl(rest, 0) + ' Stunden' : 'gleich fertig';
        if (st.zustand === 'bestanden' && !f.haupt_sitzung) return { art: 'fertig', farbe: 'gut', marke: 'geschafft', balken: true, anteil: 100, satz: 'Geschafft! Momo kann jetzt überall laufen.' };
        if (f.haupt_sitzung) {
          if (/pruefen_mit/.test(log.split('\n').slice(-2).join('\n'))) return { art: 'pruefung', farbe: 'warn', marke: 'Prüfung', balken: true, anteil: 100, satz: 'Momo hat fertig geübt und läuft jetzt alle alten Strecken noch einmal ab.' };
          if (st.zustand === 'laeuft' && ziel <= 10000000) return { art: 'probe', farbe: 'warn', marke: 'probiert', satz: 'Momo probiert kurz aus, ob alles klappt. Danach geht das große Training los.', klein: 'Das dauert etwa eine halbe Stunde.' };
          if (st.zustand === 'laeuft') return { art: 'lernt', farbe: 'warn', marke: 'übt', balken: true, anteil, satz: 'Momo übt, überall zu laufen: auf Rampen, Treppen, Kanten, Kabeln und glattem Boden.', klein: mio(g) + ' von ' + mio(ziel) + ' Schritten · ' + restText };
          return { art: 'wartet', farbe: '', marke: 'wartet', satz: alt.value ? 'Momo wartet, bis das alte Training fertig ist. Dann fängt er von selbst an.' : 'Momo macht sich bereit. Gleich geht es los.' };
        }
        // Runde fertig, Prüfung nicht bestanden: kein Weiter-Knopf, fortsetzen.sh startet dann nichts. Maß ist das Ziel dieser Runde, nicht der Lernplan: der darf inzwischen mehr Schritte vorsehen.
        if (st.zustand === 'durchgefallen' && g >= ziel) return { art: 'nochnicht', farbe: 'krit', marke: 'fast', balken: true, anteil: 100, satz: 'Momo hat diese Runde fertig geübt, aber noch nicht alle Prüfungen geschafft. Weiter geht es erst mit einem neuen Trainingsplan. Unten steht, was noch fehlt.' };
        if (g > 0 || st.zustand === 'angehalten' || st.zustand === 'fehler') return { art: 'pause', farbe: '', marke: 'Pause', balken: g > 0, anteil, satz: 'Momo macht gerade Pause. Wenn du weitermachst, geht es genau hier weiter.' };
        return { art: 'bereit', farbe: '', marke: 'bereit', satz: 'Momo ist bereit für sein großes Training. Er übt alles auf einmal und braucht dafür etwa ' + zahl((h.schritte || 0) / TEMPO_SCHRITTE_S / 3600, 0) + ' Stunden.' };
      });
      const knopf = computed(() => ({ bereit: 'Momo trainieren', pause: 'Weiter trainieren' })[phase.value.art] || '');
      const pruefungen = computed(() => {
        const b = (z.k && z.k.fern.ok && z.k.fern.pruefbericht && z.k.fern.pruefbericht.stufen) || null;
        return plan.value.filter(s => s.pruefung && !s.haupt && !s.gesperrt).map(s => {
          const e = b && b[String(s.nr)], st = stand(s.nr), soll = ((e && e.soll) || (st.pruefung && st.pruefung.soll) || {}).stuerze;
          const stuerze = e ? e.stuerze : st.pruefung && st.pruefung.stuerze;
          let lage = 'offen', text = 'noch nicht geprüft';
          if (e) { lage = e.bestanden ? 'gut' : 'nein'; text = e.bestanden ? 'geschafft' : 'noch nicht'; }
          else if (st.zustand === 'laeuft') { lage = 'uebt'; text = 'übt gerade'; }
          else if (st.zustand === 'bestanden') { lage = 'gut'; text = 'geschafft'; }
          else if (st.zustand === 'durchgefallen') { lage = 'nein'; text = 'noch nicht'; }
          const werte = stuerze != null ? (stuerze === 0 ? 'Kein Sturz' : stuerze === 1 ? '1 Sturz' : stuerze + ' Stürze') + (soll != null ? ', erlaubt ' + soll : '') + (e ? '' : ' (altes Einzeltraining)') : '';
          return { nr: s.nr, name: s.name, kann: s.kann, lage, text, werte };
        });
      });
      const zeichen = l => ({ gut: ic('check', 18), nein: ic('x', 18), uebt: ic('activity', 18) })[l] || '';
      return {
        z, laden, skript, kurz, datum, haupt, phase, knopf, alt, pruefungen, zeichen,
        geschafft: computed(() => pruefungen.value.filter(p => p.lage === 'gut').length),
        get k() { return z.k; }, get laedt() { return z.laedt; },
        holen: versuch(async () => { auftragVerfolgen(await senden('/api/fern/kette_holen', { name: S.srv })); }),
        _start() { laden(); uhr = setInterval(() => { if (!document.hidden && S.seite === 'training') laden(); }, 30000); },
        _ende() { clearInterval(uhr); },
      };
    },
    mounted() { this._start(); },
    unmounted() { this._ende(); },
  };

  /* ---- Gesamtverlauf über alle Läufe: Kacheln, Verlauf flach und in 3D ---- */
  const FARBEN = ['#4fd1c5', '#7aa2f7', '#f6ad55', '#f687b3', '#68d391', '#b794f4', '#fc8181', '#ecc94b', '#63b3ed', '#a0aec0'];
  const stufeFarbe = nr => FARBEN[Math.max(0, Math.round(nr * 2) - 2) % FARBEN.length];      // 1, 2, 3, 3.5 … je eine Farbe
  const dauerText = s => (s >= 3600 ? zahl(s / 3600, 1) + ' h' : zahl(s / 60, 0) + ' min');
  function gesamtLaeufe(g) {                                        // jeder Lauf bekommt seinen Platz auf der Gesamtachse
    let ab = 0;
    return (g ? g.laeufe : []).filter(l => l.schritte > 0).map(l => { const r = Object.assign({}, l, { ab, farbe: stufeFarbe(l.stufe) }); ab += l.schritte; return r; });
  }

  const GesamtKurve = {
    props: { laeufe: Array },
    template: `<svg viewBox="0 0 760 270" role="img" :aria-label="'Gesamtverlauf über ' + laeufe.length + ' Läufe'">
      <line v-for="g in gitter" class="achse" x1="50" x2="745" :y1="g.y" :y2="g.y"/>
      <text v-for="g in gitter" class="beschr" x="44" :y="g.y + 4" text-anchor="end">{{ g.t }}</text>
      <g v-for="l in teile" :key="l.ordner">
        <rect :x="l.x0" y="15" :width="Math.max(1, l.x1 - l.x0)" height="205" :fill="l.farbe" opacity=".07"><title>{{ l.titel }}</title></rect>
        <rect :x="l.x0" y="222" :width="Math.max(1, l.x1 - l.x0 - 1)" height="8" rx="2" :fill="l.farbe"><title>{{ l.titel }}</title></rect>
        <path v-if="l.d" :d="l.d" fill="none" :stroke="l.farbe" stroke-width="2.5" stroke-linejoin="round"><title>{{ l.titel }}</title></path>
      </g>
      <text class="beschr" x="50" y="248">0</text><text class="beschr" x="745" y="248" text-anchor="end">{{ mio(summe) }} Schritte insgesamt</text>
      <text class="beschr" x="50" y="264">Belohnung je Lauf, Farbe = Stufe · Balken unten = Länge des Laufs</text>
    </svg>`,
    setup(props) {
      const summe = computed(() => Math.max(1, props.laeufe.reduce((a, l) => a + l.schritte, 0)));
      const ys = computed(() => props.laeufe.flatMap(l => l.kurve.map(p => p[1])).filter(v => isFinite(v)));
      const ymin = computed(() => Math.min(0, ...ys.value)), ymax = computed(() => Math.max(1, ...ys.value));
      const X = s => 50 + s / summe.value * 695, Y = r => 215 - (r - ymin.value) / (ymax.value - ymin.value || 1) * 195;
      return {
        mio, summe,
        gitter: computed(() => [0, .25, .5, .75, 1].map(f => { const v = ymin.value + f * (ymax.value - ymin.value); return { y: Y(v), t: zahl(v, 0) }; })),
        teile: computed(() => props.laeufe.map(l => ({
          ordner: l.ordner, farbe: l.farbe, x0: X(l.ab), x1: X(l.ab + l.schritte),
          d: l.kurve.length ? 'M' + l.kurve.filter(p => isFinite(p[1])).map(p => X(l.ab + p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join(' L') : '',
          titel: l.name + (l.einzeln ? ' (einzelner Lauf)' : ' · Stufe ' + zahl(l.stufe, 1)) + ' · ' + mio(l.schritte) + ' Schritte' + (l.beste != null ? ' · beste Belohnung ' + zahl(l.beste, 1) : ' · keine Lernkurve gespeichert'),
        }))),
      };
    },
  };

  /* 3D: jede Stufe eine eigene Bahn nach hinten, nach rechts die Schritte insgesamt, nach oben die Belohnung.
     Mit der Maus drehen und zoomen. Läufe ohne Protokoll liegen als flacher Balken in ihrer Bahn. */
  const Gesamt3D = {
    props: { laeufe: Array },
    template: `<div class="gesamt3d" ref="h"><span class="glas pille leise">Maus: drehen · Rad: zoomen · rechts: verschieben</span></div>`,
    mounted() { this.bauen(); this._ro = new ResizeObserver(() => this.groesse()); this._ro.observe(this.$refs.h); },
    unmounted() { cancelAnimationFrame(this._uhr); this._ro && this._ro.disconnect(); if (this.r) { this.r.dispose(); this.r.forceContextLoss && this.r.forceContextLoss(); } },
    watch: { laeufe() { this.fuellen(); } },
    methods: {
      bauen() {
        const T = THREE, h = this.$refs.h;
        this.r = new T.WebGLRenderer({ antialias: true, alpha: true });
        this.r.setPixelRatio(Math.min(2, devicePixelRatio));
        h.prepend(this.r.domElement);
        this.sz = new T.Scene();
        this.cam = new T.PerspectiveCamera(40, 2, 0.1, 200);
        this.cam.position.set(2.5, 5.5, 11.5);
        this.orbit = new T.OrbitControls(this.cam, this.r.domElement);
        this.orbit.target.set(2.3, 0.9, 0); this.orbit.enableDamping = true;
        this.sz.add(new T.HemisphereLight(0xffffff, 0x445566, 0.9));
        const l = new T.DirectionalLight(0xffffff, 0.7); l.position.set(5, 10, 8); this.sz.add(l);
        this.inhalt = new T.Group(); this.sz.add(this.inhalt);
        this.fuellen(); this.groesse();
        const los = () => { this.orbit.update(); this.r.render(this.sz, this.cam); this._uhr = requestAnimationFrame(los); };
        los();
      },
      groesse() { const h = this.$refs.h; if (!h || !this.r) return; const b = h.clientWidth, ho = h.clientHeight; this.r.setSize(b, ho); this.cam.aspect = b / Math.max(1, ho); this.cam.updateProjectionMatrix(); },
      schild(text, farbe, groesse) {
        const c = document.createElement('canvas'), x = c.getContext('2d'), schrift = '600 40px system-ui, sans-serif';
        x.font = schrift; c.width = Math.ceil(x.measureText(text).width) + 8; c.height = 64;
        x.font = schrift; x.fillStyle = farbe; x.textBaseline = 'middle'; x.fillText(text, 4, 32);
        const t = new THREE.CanvasTexture(c), s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, transparent: true, depthWrite: false }));
        const g = (groesse || 1) * 0.42; s.scale.set(g * c.width / 64, g, 1); s.center.set(0, 0.5); return s;
      },
      fuellen() {
        const T = THREE, G = this.inhalt; if (!G) return;
        G.children.slice().forEach(o => { G.remove(o); o.traverse(k => { k.geometry && k.geometry.dispose(); k.material && (k.material.map && k.material.map.dispose(), k.material.dispose()); }); });
        const L = this.laeufe; if (!L.length) return;
        const summe = L.reduce((a, l) => a + l.schritte, 0) || 1, B = 12, H = 3;
        const ys = L.flatMap(l => l.kurve.map(p => p[1])).filter(v => isFinite(v)), ymax = Math.max(1, ...ys);
        const stufen = [...new Set(L.map(l => l.stufe))].sort((a, b) => a - b), tief = 1.1;
        const X = s => -B / 2 + s / summe * B, Z = nr => (stufen.indexOf(nr) - (stufen.length - 1) / 2) * tief, Yr = r => Math.max(0, r) / ymax * H;
        const d = document.documentElement.dataset.design, hell = d ? d === 'hell' : !matchMedia('(prefers-color-scheme: dark)').matches;
        const textFarbe = hell ? '#333a44' : '#cfd6df';
        const boden = new T.Mesh(new T.PlaneGeometry(B + 1, stufen.length * tief + 0.6), new T.MeshBasicMaterial({ color: hell ? 0xe8ecf0 : 0x1b2129, transparent: true, opacity: 0.8 }));
        boden.rotation.x = -Math.PI / 2; boden.position.y = -0.01; G.add(boden);
        for (let i = 0; i <= 4; i++) {                                        // Höhenlinien hinten
          const y = i / 4 * H, z0 = Z(stufen[0]) - tief / 2 - 0.3;
          G.add(new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(-B / 2, y, z0), new T.Vector3(B / 2, y, z0)]), new T.LineBasicMaterial({ color: hell ? 0xb8c0ca : 0x3a4450 })));
          const s = this.schild(zahl(i / 4 * ymax, 0), textFarbe, 0.9); s.position.set(-B / 2 - 0.2 - 0.42 * 0.9 * s.material.map.image.width / 64, y, z0); G.add(s);
        }
        stufen.forEach(nr => { const l = L.find(x => x.stufe === nr); const s = this.schild((nr === 1 ? '' : nr + ' · ') + l.name, stufeFarbe(nr), 1); s.position.set(B / 2 + 0.3, 0.15, Z(nr)); G.add(s); });
        const e = this.schild(mio(summe) + ' Schritte insgesamt →', textFarbe, 1); e.position.set(B / 2 - 4.6, -0.45, Z(stufen[stufen.length - 1]) + tief / 2 + 0.4); G.add(e);
        L.forEach(l => {
          const farbe = new T.Color(l.farbe), z = Z(l.stufe);
          const bal = new T.Mesh(new T.BoxGeometry(Math.max(0.02, l.schritte / summe * B - 0.03), 0.06, tief * 0.7), new T.MeshLambertMaterial({ color: farbe }));
          bal.position.set(X(l.ab + l.schritte / 2), 0.03, z); G.add(bal);
          const k = l.kurve.filter(p => isFinite(p[1])); if (k.length < 2) return;
          const pos = [], idx = [];                                            // Fläche unter der Lernkurve als Wand in der Bahn
          k.forEach((p, i) => { const x = X(l.ab + p[0]); pos.push(x, 0.06, z, x, Yr(p[1]), z); if (i) { const a = (i - 1) * 2; idx.push(a, a + 2, a + 1, a + 1, a + 2, a + 3); } });
          const geo = new T.BufferGeometry(); geo.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); geo.setIndex(idx); geo.computeVertexNormals();
          G.add(new T.Mesh(geo, new T.MeshLambertMaterial({ color: farbe, transparent: true, opacity: 0.45, side: T.DoubleSide, depthWrite: false })));
          G.add(new T.Line(new T.BufferGeometry().setFromPoints(k.map(p => new T.Vector3(X(l.ab + p[0]), Yr(p[1]), z))), new T.LineBasicMaterial({ color: farbe })));
        });
      },
    },
  };

  const GesamtKarte = {
    components: { GesamtKurve, Gesamt3D },
    template: `<details class="karte klapp gesamt" @toggle="aufklappen($event.target.open)">
      <summary><span>${ic('activity', 20)} Bisheriges Training <small>alle früheren Läufe zusammen, nur zum Nachschauen</small></span></summary>
      <div v-if="auf"><h2 style="margin-top:12px"><small v-if="g">{{ g.laeufe.length }} Läufe · {{ g.quelle === 'Mac' ? 'Trainingsrechner nicht erreichbar, zeige die Kopien in diesem Studio' : 'von ' + g.quelle }}</small>
        <span style="flex:1"></span>
        <span class="umschalter klein"><button :aria-pressed="!drei" @click="drei = false">Flach</button><button :aria-pressed="drei" @click="drei = true">3D</button></span>
        <button class="klein" @click="laden" :disabled="laedt">${ic('refresh-cw', 16)} Aktualisieren</button></h2>
      <p v-if="!g" class="hinweis">{{ laedt ? 'Sammle alle Läufe …' : 'Noch nichts geladen.' }}</p>
      <template v-else>
        <div class="kacheln">
          <div class="kachel"><span>Schritte insgesamt</span><b>{{ mio(g.schritte) }}</b></div>
          <div class="kachel"><span>Beste Belohnung</span><b>{{ zahl(g.beste, 1) }}</b></div>
          <div class="kachel"><span>Trainingszeit</span><b>{{ dauerText(g.dauer_s) }}</b></div>
          <div class="kachel"><span>Läufe</span><b>{{ laeufe.length }}</b></div>
        </div>
        <div class="kurve" style="margin-top:14px" v-if="laeufe.length && !drei"><GesamtKurve :laeufe="laeufe"/></div>
        <Gesamt3D v-if="laeufe.length && drei" :laeufe="laeufe" style="margin-top:14px"/>
        <p class="hinweis" style="margin-top:8px">Die Belohnung ist eine Note je Auswertung (wie gut Momo gerade läuft), keine Summe. Darum zählt hier die beste Note; zusammengezählt werden die Schritte.</p>
      </template></div></details>`,
    setup() {
      const z = reactive({ g: null, laedt: false, drei: false, auf: false });
      let uhr = null;
      const laden = versuch(async () => { z.laedt = true; try { z.g = await holen('/api/fern/gesamt?name=' + encodeURIComponent(S.srv)); } finally { z.laedt = false; } });
      return {
        mio, zahl, dauerText, laden,
        get auf() { return z.auf; },
        aufklappen(a) { z.auf = a; if (a && !z.g) laden(); },               // eingeklappt: erst beim Öffnen laden (eigene ssh-Abfrage)
        get g() { return z.g; }, get laedt() { return z.laedt; },
        get drei() { return z.drei; }, set drei(v) { z.drei = v; },
        laeufe: computed(() => gesamtLaeufe(z.g)),
        _start() { uhr = setInterval(() => { if (!document.hidden && S.seite === 'training' && z.auf) laden(); }, 60000); },
        _ende() { clearInterval(uhr); },
      };
    },
    mounted() { this._start(); },
    unmounted() { this._ende(); },
  };


  /* ---- Baukasten: eigene Trainings. Grenzen kommen vom Trainer und bleiben gesperrt. ---- */
  const VIERTEL_TEXT = { eben: 'Ebener Boden', uneben: 'Holpriger Boden', huegel: 'Kleine Hügel', rampen: 'Lange Hänge', stufen: 'Kleine Stufen', schwellen: 'Türschwellen', treppe: 'Treppe' };
  const VIERTEL_ORT = { nordwest: 'hinten links', nordost: 'hinten rechts', suedwest: 'vorne links', suedost: 'vorne rechts' };
  const MASS_TEXT = { hoehe: ['Höhe', 'cm', 100], grad: ['Steigung', '°', 1], breite: ['Tiefe', 'cm', 100], stufen: ['Anzahl', '', 1] };
  const Baukasten = {
    template: `<div class="karte baukasten"><h2>${ic('layers', 20)} Eigenes Training bauen
        <small>Du stellst zusammen, was Momo üben soll. Die Sicherheitsgrenzen sind fest eingebaut ${ic('lock', 14)}</small></h2>
      <p v-if="!d" class="hinweis">Lade den Baukasten …</p>
      <template v-else>
        <div v-if="d.stufen.length" class="eigene"><h3>Deine Trainings</h3>
          <div class="chips"><button v-for="s in d.stufen" :key="s.nr" :aria-pressed="e && e.nr === s.nr" @click="bearbeiten(s)">{{ s.name }}</button>
            <button class="eigen" @click="neu">${ic('plus', 16)} Neues Training</button></div></div>
        <p v-if="d.start_gesperrt || !d.starts.length" class="hinweis warnung" style="margin:10px 0">${ic('triangle-alert', 16)} {{ d.start_gesperrt || d.start_sperre || 'Es gibt noch keinen fertigen Trainingsstand, auf dem ein eigenes Training aufbauen kann.' }}</p>
        <div v-if="e" class="bk-form">
          <div class="zweiteilig">
            <label class="feld">Name<input type="text" v-model="e.name" maxlength="80" placeholder="z. B. Momo im Kinderzimmer"></label>
            <label class="feld">Momo fängt an mit<select v-model="e.start"><option v-for="s in d.starts" :value="s.start">{{ s.name }}</option></select></label>
          </div>
          <label class="feld" style="margin-top:10px">Was soll Momo danach können?<input type="text" v-model="e.beschreibung" maxlength="300" placeholder="z. B. sicher über den Teppich laufen"></label>

          <h3>1. Boden <small>Der Übungsplatz hat vier Ecken. Wähle für jede, wie der Boden aussieht.</small></h3>
          <div class="viertel">
            <div v-for="v in ['nordwest','nordost','suedwest','suedost']" :key="v" class="viertelkachel">
              <b>{{ ort[v] }}</b>
              <select v-model="e.gelaende.viertel[v].art" @change="artWechsel(v)"><option v-for="(m, a) in g.viertel" :value="a">{{ vtext[a] || a }}</option></select>
              <div v-for="(b, k) in g.viertel[e.gelaende.viertel[v].art]" :key="k" class="regler">
                <span class="name">{{ mass[k][0] }} <i>{{ zeigen(k, e.gelaende.viertel[v][k]) }}</i></span>
                <input type="range" :min="b[0]" :max="b[1]" :step="schritt(k, b)" v-model.number="e.gelaende.viertel[v][k]" :aria-label="mass[k][0]"></div>
            </div>
          </div>

          <h3>2. Dinge im Weg <small>höchstens {{ g.dinge_max }} · {{ e.gelaende.dinge.length }} gewählt</small></h3>
          <div class="palette klein">
            <button v-for="x in d.dinge" :key="x.art" class="kachelknopf" :aria-pressed="e.gelaende.dinge.includes(x.art)" @click="ding(x.art)" :title="x.trainiert ? x.name : x.name + ' (kennt Momo noch nicht, wird jetzt neu geübt)'">
              <span v-html="zeichen(x.art, 36)" style="display:contents"></span>{{ x.name }}<i v-if="!x.trainiert" class="neu">neu</i></button>
          </div>
          <p v-if="draussenKonflikt" class="hinweis warnung">${ic('triangle-alert', 16)} Rasen, Weg, Pfütze, Bank und Baum stehen vorne rechts. Dort muss der Boden eben sein.</p>
          <label class="feld" style="flex-direction:row;align-items:center;gap:8px;margin-top:10px"><input type="checkbox" v-model="e.gelaende.ball"> Mit Ball spielen</label>

          <h3>3. Tempo und Schwierigkeit</h3>
          <div class="zweiteilig">
            <div>
              <div v-for="(b, k) in g.tempo" :key="k" class="regler"><span class="name">{{ ttext[k] }} <i>{{ k === 'drehen' ? zahl(e.tempo[k], 1) + ' rad/s' : zahl(e.tempo[k] * 100, 0) + ' cm/s' }}</i></span>
                <input type="range" :min="b[0]" :max="b[1]" :step="k === 'drehen' ? 0.05 : 0.01" v-model.number="e.tempo[k]"></div>
              <div class="regler"><span class="name">Oft langsam gehen <i>{{ zahl(e.langsam_anteil * 100, 0) }} %</i></span>
                <input type="range" :min="g.langsam[0]" :max="g.langsam[1]" step="0.05" v-model.number="e.langsam_anteil"></div>
              <div class="regler"><span class="name">Still stehen üben <i>{{ zahl(e.stillstand_anteil * 100, 0) }} %</i></span>
                <input type="range" :min="g.stillstand[0]" :max="g.stillstand[1]" step="0.05" v-model.number="e.stillstand_anteil"></div>
            </div>
            <div>
              <span class="hinweis">Schubser von der Seite</span>
              <div class="chips" style="margin:4px 0 10px"><button v-for="s in g.schubser" :key="s" :aria-pressed="e.schubser === s" @click="e.schubser = s">{{ stext[s] }}</button></div>
              <div class="regler"><span class="name">Rutschiger Boden <i>{{ zahl(e.reibung[0], 2) }} bis {{ zahl(e.reibung[1], 2) }}</i></span>
                <input type="range" :min="g.reibung[0]" :max="g.reibung[1]" step="0.05" v-model.number="e.reibung[0]" aria-label="glattester Boden">
                <input type="range" :min="g.reibung[0]" :max="g.reibung[1]" step="0.05" v-model.number="e.reibung[1]" aria-label="griffigster Boden"></div>
              <div class="regler"><span class="name">Weicher Boden <i>{{ zahl(e.weich[0] * 100, 0) }} bis {{ zahl(e.weich[1] * 100, 0) }} %</i></span>
                <input type="range" :min="g.weich[0]" :max="g.weich[1]" step="0.005" v-model.number="e.weich[0]" aria-label="härtester Boden">
                <input type="range" :min="g.weich[0]" :max="g.weich[1]" step="0.005" v-model.number="e.weich[1]" aria-label="weichster Boden"></div>
            </div>
          </div>

          <h3>4. Wie lange üben und wann ist es geschafft?</h3>
          <div class="zweiteilig">
            <div class="regler"><span class="name">Übungszeit <i>{{ mio(e.schritte) }} Schritte · etwa {{ stunden }}</i></span>
              <input type="range" :min="g.schritte[0]" :max="g.schritte[1]" step="5000000" v-model.number="e.schritte"></div>
            <div>
              <div class="regler"><span class="name">Erlaubte Stürze in der Prüfung <i>{{ e.pruefung.stuerze }}</i></span>
                <input type="range" :min="g.pruefung.stuerze[0]" :max="g.pruefung.stuerze[1]" step="1" v-model.number="e.pruefung.stuerze"></div>
              <div class="regler"><span class="name">Mindestens so weit laufen <i>{{ zahl(e.pruefung.weg_m * 100, 0) }} cm</i></span>
                <input type="range" :min="g.pruefung.weg_m[0]" :max="g.pruefung.weg_m[1]" step="0.05" v-model.number="e.pruefung.weg_m"></div>
            </div>
          </div>

          <p v-if="fehler.length" class="hinweis krit" style="margin-top:12px"><b>Das geht so noch nicht:</b><br><span v-for="f in fehler">{{ f }}<br></span></p>
          <div class="knopfreihe" style="margin-top:14px">
            <button class="momo" @click="speichern" :disabled="!e.name || !e.start">${ic('check', 18)} Speichern</button>
            <button @click="starten" :disabled="!gespeichert || !!d.start_gesperrt" :title="d.start_gesperrt || ''">${ic('play', 18)} Training starten</button>
            <button v-if="gespeichert" class="rot" @click="loeschen">${ic('trash-2', 18)} Löschen</button></div>
          <p class="hinweis" style="margin-top:8px">${ic('moon', 14)} Training läuft am besten nachts, tagsüber braucht der Trainingsrechner seine Grafikkarte. Danach prüft Momo die Übung selbst. Erst wenn sie bestanden ist, kann der echte Momo es auch.</p>
        </div>
      </template></div>`,
    setup() {
      const z = reactive({ d: null, e: null, fehler: [] });
      const kopie = o => JSON.parse(JSON.stringify(o));
      const leer = () => {
        const g = z.d.grenzen, nr = Math.max(g.nr_ab - 1, ...z.d.stufen.map(s => s.nr)) + 1;
        const vi = {}; ['nordost', 'nordwest', 'suedwest', 'suedost'].forEach(v => (vi[v] = { art: 'eben' }));
        return { nr, name: '', beschreibung: '', start: (z.d.starts[z.d.starts.length - 1] || {}).start || '', schritte: 50e6,
          gelaende: { viertel: vi, dinge: [], ball: false }, tempo: { vor: 0.3, zurueck: 0.25, seit: 0.2, drehen: 1.0 },
          langsam_anteil: 0.3, stillstand_anteil: 0.15, schubser: 'normal', reibung: [0.4, 1.2], weich: [0.02, 0.04], pruefung: { stuerze: 2, weg_m: 0.5 } };
      };
      const auffuellen = s => {                                          // gespeicherte Stufe: fehlende Teile mit Vorgaben füllen
        const l = leer(), e = Object.assign(l, kopie(s));
        e.gelaende = Object.assign({ viertel: {}, dinge: [], ball: false }, e.gelaende);
        ['nordost', 'nordwest', 'suedwest', 'suedost'].forEach(v => (e.gelaende.viertel[v] = e.gelaende.viertel[v] || { art: 'eben' }));
        e.tempo = Object.assign(leer().tempo, e.tempo); e.pruefung = Object.assign(leer().pruefung, e.pruefung);
        return e;
      };
      const laden = versuch(async () => { z.d = await holen('/api/baukasten'); if (!z.e && z.d.grenzen.viertel) z.e = z.d.stufen.length ? auffuellen(z.d.stufen[0]) : leer(); });
      laden();
      const sauber = () => {                                            // nur Schlüssel, die der Trainer kennt; Zahlen runden
        const e = kopie(z.e), r = x => Math.round(x * 1000) / 1000;
        Object.values(e.gelaende.viertel).forEach(p => Object.keys(p).forEach(k => { if (k !== 'art') p[k] = k === 'stufen' ? Math.round(p[k]) : r(p[k]); }));
        e.reibung = [r(Math.min(...e.reibung)), r(Math.max(...e.reibung))]; e.weich = [r(Math.min(...e.weich)), r(Math.max(...e.weich))];
        e.schritte = Math.round(e.schritte);
        return e;
      };
      return {
        S, zahl, mio, zeichen, ort: VIERTEL_ORT, vtext: VIERTEL_TEXT, mass: MASS_TEXT,
        ttext: { vor: 'Vorwärts höchstens', zurueck: 'Rückwärts höchstens', seit: 'Seitwärts höchstens', drehen: 'Drehen höchstens' },
        stext: { aus: 'keine', leicht: 'leicht', normal: 'normal' },
        get d() { return z.d; }, get e() { return z.e; }, get fehler() { return z.fehler; },
        g: computed(() => (z.d ? z.d.grenzen : {})),
        gespeichert: computed(() => z.e && z.d && z.d.stufen.some(s => s.nr === z.e.nr)),
        draussenKonflikt: computed(() => z.e && z.e.gelaende.viertel.suedost.art !== 'eben' && z.e.gelaende.dinge.some(a => ['rasen', 'weg', 'pfuetze', 'absatz', 'bank', 'baum', 'huegel', 'kies'].includes(a))),
        stunden: computed(() => { const h = z.e ? z.e.schritte / 1e6 / 40 : 0; return h < 1 ? Math.max(5, Math.round(h * 60 / 5) * 5) + ' Minuten' : zahl(h, 1) + ' Stunden'; }),
        zeigen(k, x) { const m = MASS_TEXT[k]; return x == null ? '' : zahl(x * m[2], k === 'stufen' ? 0 : 1) + (m[1] ? ' ' + m[1] : ''); },
        schritt(k, b) { return k === 'stufen' ? 1 : k === 'grad' ? 0.5 : 0.001; },
        artWechsel(v) {
          const p = z.e.gelaende.viertel[v], b = z.d.grenzen.viertel[p.art];
          Object.keys(p).forEach(k => { if (k !== 'art') delete p[k]; });
          Object.entries(b).forEach(([k, w]) => (p[k] = k === 'stufen' ? w[0] : Math.round((w[0] + w[1]) / 2 * 1000) / 1000));
        },
        ding(a) {
          const l = z.e.gelaende.dinge, i = l.indexOf(a);
          if (i >= 0) l.splice(i, 1);
          else if (l.length >= z.d.grenzen.dinge_max) melde('Höchstens ' + z.d.grenzen.dinge_max + ' Dinge auf einmal.', 'warn');
          else l.push(a);
        },
        neu() { z.e = leer(); z.fehler = []; },
        bearbeiten(s) { z.e = auffuellen(s); z.fehler = []; },
        async speichern() {
          z.fehler = [];
          try { const r = await senden('/api/baukasten', { stufe: sauber() }); z.d.stufen = r.stufen; melde('„' + z.e.name + '“ ist gespeichert.'); }
          catch (err) { z.fehler = String(err.message).replace(/^Das geht so noch nicht:\n?/, '').split('\n').filter(Boolean); }
        },
        loeschen: versuch(async () => {
          if (!await frage('„' + z.e.name + '“ wirklich löschen?')) return;
          const r = await senden('/api/baukasten/loeschen', { nr: z.e.nr }); z.d.stufen = r.stufen; z.e = z.d.stufen.length ? auffuellen(z.d.stufen[0]) : leer();
        }),
        starten: versuch(async () => {
          const h = new Date().getHours();
          if (h >= 7 && h < 22 && !await frage('Tagsüber braucht der Trainingsrechner seine Grafikkarte. Trotzdem jetzt starten?')) return;
          await senden('/api/baukasten/start', { name: S.srv, nr: z.e.nr });
          melde('„' + z.e.name + '“ läuft auf ' + S.srv + '. Den Fortschritt siehst du oben im Lernplan.');
        }),
      };
    },
  };

  /* ---- Seite Training ---- */
  const Training = {
    components: { Kurve, AuftragLog, Lernplan, GesamtKarte, Ansicht, Baukasten },
    template: `<div class="training">
        <Lernplan/>
        <div class="karte serverkarte"><h2>${ic('server', 20)} Trainingsrechner</h2>
          <div class="serverwahl"><button v-for="s in S.server" :aria-pressed="S.srv === s.name" @click="S.srv = s.name">
            <span><b style="font-family:var(--lese)">{{ s.name }}</b><br><small class="leise">{{ s.karte }} · {{ s.text || s.ssh }}</small></span>
            <span class="punkt" :class="{ an: S.test && S.test.ok }"></span></button></div>
          <div class="knopfreihe" style="margin-top:12px"><button @click="pruefen" :disabled="laedt">Server prüfen</button></div>
          <p v-if="S.test" class="hinweis" style="margin-top:10px" :class="S.test.ok ? '' : 'krit'">
            <template v-if="S.test.ok"><span v-for="k in S.test.karten">{{ k.name }}, {{ zahl(k.speicher_mb / 1024, 0) }} GB, Last {{ zahl(k.last, 0) }} %<br></span>{{ S.test.docker }}<br>Image: {{ S.test.image ? 'gebaut ' + S.test.image.slice(0, 16).replace('T', ' ') : 'noch nicht gebaut (baut beim ersten Start)' }}</template>
            <template v-else>{{ S.test.fehler }}</template></p>
        </div>
        <Baukasten/>
        <GesamtKarte/>
        <div class="karte vorfuehrung" v-if="vorfuehrung" ref="vor"><h2>${ic('eye', 20)} Momo führt den Stand vor
            <small>{{ vorfuehrung }}</small><span style="flex:1"></span>
            <button class="klein" @click="selbst">Selbst steuern</button>
            <button class="klein" @click="vorfuehrungEnde">Schließen</button></h2>
          <Ansicht class="flach"/></div>
        <div class="karte" v-if="S.auftrag"><h2>Auftrag</h2><AuftragLog/></div>
        <details class="karte klapp" @toggle="offen = $event.target.open"><summary><span>${ic('wrench', 20)} Einzelner Lauf <small>für Fortgeschrittene: ein Training ohne Lernplan, frei in der Länge</small></span></summary>
          <div class="zweiteilig">
        <div class="teil"><h3>Stand auf {{ S.srv }}
          <small v-if="st">{{ st.laeuft ? 'läuft' : (st.log ? 'kein Training aktiv' : 'noch kein Training') }}{{ st.log ? ' · ' + st.log.split('/').pop() : '' }}</small>
          <span style="flex:1"></span><button class="klein" @click="aktualisieren" :disabled="laedt">${ic('refresh-cw', 16)} Aktualisieren</button></h3>
          <p v-if="!st" class="hinweis">{{ laedt ? 'Frage den Server …' : 'Noch keine Verbindung. „Server prüfen“ rechts.' }}</p>
          <p v-else-if="!st.ok" class="hinweis krit">{{ st.fehler }}</p>
          <template v-else>
            <div class="kacheln">
              <div class="kachel"><span>Schritte</span><b>{{ letzte ? mio(letzte[0]) : '–' }}</b></div>
              <div class="kachel"><span>Belohnung</span><b>{{ letzte ? zahl(letzte[1], 1) : '–' }}</b></div>
              <div class="kachel"><span>Grafikkarte</span><b>{{ st.last != null ? zahl(st.last, 0) + ' %' : '–' }}</b></div>
              <div class="kachel"><span>Zwischenstände</span><b>{{ st.onnx.length }}</b></div>
            </div>
            <div class="kurve" style="margin-top:14px" v-if="st.kurve.length"><Kurve :punkte="st.kurve" :onnx="st.onnx" @waehlen="ansehen"/></div>
            <p class="hinweis" v-else style="margin-top:12px">Die Lernkurve erscheint mit der ersten Auswertung (Zeilen „STEP … reward“).</p>
            <div class="knopfreihe" style="margin-top:14px">
              <button class="momo" @click="ansehen(null)" :disabled="!st.onnx.length">${ic('eye', 18)} Neuesten Stand ansehen</button>
              <button @click="holenAlle">Alle Ergebnisse holen</button>
              <button class="rot" @click="stopp" :disabled="!st.laeuft">${ic('square', 18)} Anhalten</button></div>
            <h3 style="margin:16px 0 8px">Protokoll vom Server</h3>
            <pre class="log">{{ st.ende.join('\\n') || '–' }}</pre>
          </template>
        </div>
        <div class="teil"><h3>Neuen Lauf starten</h3>
          <div class="regler"><span class="name">Länge <i>{{ mio(schritte) }} Schritte</i></span>
            <input type="number" min="5" max="1000" step="5" :value="schritte / 1e6" @change="schritte = Math.round($event.target.value) * 1e6" aria-label="Millionen Schritte">
            <input type="range" min="5" max="600" step="5" :value="schritte / 1e6" @input="schritte = $event.target.value * 1e6" aria-label="Millionen Schritte"></div>
          <p class="hinweis" style="margin-top:6px">5 Mio. = Probelauf (prüft die Kette). 150 Mio. = Vorgabe. 300 Mio. und mehr passen in eine Nacht.</p>
          <label class="feld" style="flex-direction:row;align-items:center;gap:8px;margin-top:12px"><input type="checkbox" v-model="fortsetzen"> Ab letztem Zwischenstand weitertrainieren</label>
          <div class="knopfreihe" style="margin-top:14px">
            <button @click="vorbereiten">${ic('send', 18)} Modell zum Server schicken</button>
            <button class="momo" @click="starten" :disabled="!pruefOk">${ic('play', 18)} Training starten</button></div>
          <p class="hinweis" style="margin-top:10px" :class="pruefOk ? '' : 'krit'">{{ pruefOk ? 'Prüfbericht bestanden. Vor dem Start das Modell zum Server schicken, wenn sich etwas geändert hat.' : 'Prüfbericht nicht bestanden: erst auf „Prüfen & Daten“ beheben.' }}</p>
        </div>
          </div></details>
      </div>`,
    setup() {
      const z = reactive({ laedt: false, schritte: 150e6, fortsetzen: false, offen: false, vorfuehrung: '' });
      let uhr = null;
      const aktualisieren = versuch(async () => {
        z.laedt = true;
        try { S.status = await holen('/api/fern/status?name=' + encodeURIComponent(S.srv)); } finally { z.laedt = false; }
      });
      return {
        S, zahl, mio,
        get laedt() { return z.laedt; },
        get vorfuehrung() { return z.vorfuehrung; },
        selbst() { location.hash = '#steuern'; },
        vorfuehrungEnde: versuch(async () => { z.vorfuehrung = ''; await senden('/api/modus', { modus: 'pose' }); }),
        get offen() { return z.offen; }, set offen(v) { z.offen = v; if (v) aktualisieren(); },
        get schritte() { return z.schritte; }, set schritte(v) { z.schritte = +v; },
        get fortsetzen() { return z.fortsetzen; }, set fortsetzen(v) { z.fortsetzen = v; },
        st: computed(() => S.status),
        letzte: computed(() => (S.status && S.status.kurve && S.status.kurve.length ? S.status.kurve[S.status.kurve.length - 1] : null)),
        pruefOk: computed(() => S.kennzahlen.bestanden !== false),
        aktualisieren,
        pruefen: versuch(async () => { z.laedt = true; try { S.test = await senden('/api/server/test', { name: S.srv }); } finally { z.laedt = false; } }),
        vorbereiten: versuch(async () => auftragVerfolgen(await senden('/api/fern/vorbereiten', { name: S.srv }))),
        starten: versuch(async () => {
          const r = await senden('/api/fern/start', { name: S.srv, schritte: z.schritte, fortsetzen: z.fortsetzen });
          melde('Training gestartet (' + mio(z.schritte) + ' Schritte). Erster Start baut auf dem Server das Image, das dauert 10–20 min.');
          setTimeout(aktualisieren, 4000);
          return r;
        }),
        stopp: versuch(async () => {
          if (!await frage('Training auf ' + S.srv + ' anhalten? Zwischenstände bleiben erhalten.')) return;
          await senden('/api/fern/stopp', { name: S.srv }); melde('Training angehalten.'); aktualisieren();
        }),
        holenAlle: versuch(async () => auftragVerfolgen(await senden('/api/fern/holen', { name: S.srv }))),
        ansehen: versuch(async schritt => {
          let pfad = null;
          if (schritt != null) {
            const o = S.status.onnx.find(x => x.schritt === schritt);
            if (!o) { melde('Für diesen Punkt gibt es keinen gespeicherten Zwischenstand.', 'warn'); return; }
            pfad = o.pfad;
          }
          melde('Hole den Zwischenstand vom Server …');
          const r = await senden('/api/fern/zwischenstand', { name: S.srv, pfad });
          const p = await holen('/api/policies'); S.policies = p.policies;
          z.vorfuehrung = policyName(r.onnx);
          await nextTick();
          const k = document.querySelector('.karte.vorfuehrung'); if (k) k.scrollIntoView({ behavior: ruhig ? 'auto' : 'smooth', block: 'center' });
          melde('Momo führt diesen Stand vor. Zum Selbststeuern auf „Selbst steuern“.');
        }),
        _start() { uhr = setInterval(() => { if (!document.hidden && S.seite === 'training' && z.offen) aktualisieren(); }, 30000); },
        _ende() { clearInterval(uhr); },
      };
    },
    mounted() { this._start(); },
    unmounted() { this._ende(); },
  };

  /* ---- Seite Prüfen & Daten ---- */
  const Pruefen = {
    components: { AuftragLog },
    template: `<div class="zeile">
      <div class="spalte" style="flex:1 1 420px">
        <div class="karte ergebnis" v-if="p">
          <div class="kreis" :style="{ background: lage === 'gut' ? 'var(--gut)' : lage === 'krit' ? 'var(--krit)' : 'var(--rand)' }"
            v-html="ic(lage === 'gut' ? 'check' : lage === 'krit' ? 'x' : 'circle-help', 26)"></div>
          <div style="flex:1"><b>{{ lage === 'gut' ? 'Zwilling stimmt mit Momo überein' : lage === 'krit' ? 'Zwilling weicht vom echten Momo ab' : 'Noch nicht geprüft' }}</b>
            <div class="leise" style="font-size:14px" v-if="anzahl">{{ gruen }} von {{ anzahl }} Prüfungen in Ordnung · {{ p.bericht.stand.split(' · ')[0] }}</div>
            <div class="leise" style="font-size:14px" v-else>Ein Klick auf „Jetzt prüfen“ baut das Modell und vergleicht es mit deinen Messungen.</div></div>
          <button class="momo" @click="befehl('bauen_pruefen')">${ic('refresh-cw', 18)} {{ anzahl ? 'Neu prüfen' : 'Jetzt prüfen' }}</button></div>
        <div class="karte"><h2>Worum geht es?</h2>
          <p class="leise">Der Zwilling im Studio soll sich genauso verhalten wie dein echter Momo. Sonst lernt Momo im Training Dinge, die am echten Roboter nicht klappen. Geprüft wird:</p>
          <div class="ampel"><span class="z">1</span><span class="p">Gewicht</span><span class="e">Wiegt der Zwilling so viel wie Momo auf der Waage? Im Modell gerade {{ S.kennzahlen.masse_kg != null ? zahl(S.kennzahlen.masse_kg, 2) + ' kg' : '–' }}.</span></div>
          <div class="ampel"><span class="z">2</span><span class="p">Schwerpunkt</span><span class="e">Liegt sein Gewicht über den Füßen, sodass er sicher steht? Gerade {{ S.kennzahlen.schwerpunkt_mm != null ? zahl(S.kennzahlen.schwerpunkt_mm, 0) + ' mm vor der Fußmitte' : '–' }}.</span></div>
          <div class="ampel"><span class="z">3</span><span class="p">Gelenke</span><span class="e">Drehen sich alle Gelenke nur so weit wie am echten Momo (Seite Servos)?</span></div>
          <div class="ampel"><span class="z">4</span><span class="p">Modell</span><span class="e">Lässt sich der Zwilling aus den Bauteilen bauen, ohne dass Teile fehlen?</span></div>
          <p class="hinweis" style="margin-top:8px">Was du tun kannst: Teile von Momo wiegen und unten unter „Für Fortgeschrittene“ eintragen, dann „Neu prüfen“. Alles andere rechnet das Studio selbst.</p></div>
        <div class="karte" v-if="S.auftrag"><h2>Gerade läuft</h2><AuftragLog/></div>
        <div class="karte" v-if="anzahl"><h2>Ergebnisse</h2>
          <div class="ampel" v-for="z in p.bericht.zeilen"><span class="z" :class="z.ampel">{{ z.ampel === 'gut' ? '✓' : z.ampel === 'warn' ? '!' : '✕' }}</span><span class="p">{{ z.pruefung }}</span><span class="e">{{ kurz(z.ergebnis) }}</span></div></div>
      </div>
      <div class="spalte" style="flex:1 1 460px">
        <div class="karte" v-if="p && p.massen.da"><h2>Gewicht: Waage gegen Zwilling <small>gesamt {{ zahl(p.massen.masse_kg, 3) }} kg</small></h2>
          <table class="tabelle"><thead><tr><th>Nr.</th><th>Was</th><th class="z">Waage</th><th class="z">Rechnung</th><th class="z">Δ</th></tr></thead>
            <tbody><tr v-for="w in p.massen.wiegungen" :title="w.annahme">
              <td>{{ w.nr }}</td><td>{{ w.name }}</td><td class="z">{{ w.waage != null ? zahl(w.waage) + ' g' : '–' }}</td>
              <td class="z">{{ w.rechnung ? zahl(w.rechnung) + ' g' : '–' }}</td>
              <td class="z" :class="w.abweichung == null ? 'stumm' : Math.abs(w.abweichung) <= 5 ? 'gut' : 'warn'">{{ w.abweichung != null ? (w.abweichung > 0 ? '+' : '') + zahl(w.abweichung) + ' %' : '–' }}</td></tr></tbody></table>
          <p class="hinweis" style="margin-top:8px">Über 5 % Abweichung ist gelb. Neue Wiegung: unter „Für Fortgeschrittene“ in daten/wiegen.yaml eintragen, dann „Neu prüfen“.</p></div>
        <details class="karte"><summary><h2 style="display:inline">Für Fortgeschrittene</h2> <small class="leise">Messwerte und Bauteile als Textdateien</small></summary>
          <div class="knopfreihe"><select v-model="datei" @change="dateiLaden" aria-label="Datei"><option v-for="d in dateien" :value="d">{{ d }}</option></select>
            <button class="momo" @click="dateiSpeichern" :disabled="text === original">${ic('check', 18)} Speichern</button>
            <button @click="text = original" :disabled="text === original">Verwerfen</button></div>
          <textarea v-model="text" spellcheck="false" style="margin-top:10px" :aria-label="'Inhalt von ' + datei"></textarea>
          <p class="hinweis">Beim Speichern prüft das Studio, ob die Datei lesbar ist; die vorige Fassung bleibt als .bak daneben.</p></details>
      </div></div>`,
    setup() {
      const z = reactive({ p: null, dateien: [], datei: 'daten/wiegen.yaml', text: '', original: '' });
      const laden = versuch(async () => { z.p = await holen('/api/pruefen'); });
      const dateiLaden = versuch(async () => { const r = await holen('/api/datei?name=' + encodeURIComponent(z.datei)); z.text = r.text; z.original = r.text; });
      holen('/api/dateien').then(r => (z.dateien = r.dateien)).catch(() => {});
      laden(); dateiLaden();
      watch(() => S.auftrag && S.auftrag.laeuft, (jetzt, vorher) => { if (vorher && !jetzt) laden(); });
      return {
        S, zahl, laden, dateiLaden, ic,
        get p() { return z.p; }, get dateien() { return z.dateien; },
        get anzahl() { return z.p ? z.p.bericht.zeilen.length : 0; },
        get gruen() { return z.p ? z.p.bericht.zeilen.filter(x => x.ampel === 'gut').length : 0; },
        get lage() { const n = this.anzahl; return !n ? 'offen' : z.p.bericht.bestanden ? 'gut' : 'krit'; },
        get datei() { return z.datei; }, set datei(v) { z.datei = v; },
        get text() { return z.text; }, set text(v) { z.text = v; }, get original() { return z.original; },
        kurz: t => (t.length > 90 ? t.slice(0, 88) + ' …' : t),
        befehl: versuch(async art => auftragVerfolgen(await senden('/api/befehl', { art }))),
        dateiSpeichern: versuch(async () => { await senden('/api/datei', { name: z.datei, text: z.text }); z.original = z.text; melde(z.datei + ' gespeichert. Jetzt „Bauen und prüfen“.'); }),
      };
    },
  };

  /* ---- Seite Servo-Einrichtung: echte Lage von Momo ----
     Angelernt wird im Dashboard auf Momo (Seite /gelenke), das Studio zeigt mit und übernimmt die Grenzen
    . Diese Seite prüft nur (GET /api/momo/pruefen) und bewegt nichts. */
  const Servo = {
    template: `<div class="zeile">
      <div class="spalte breit"><div class="karte" style="padding-top:var(--pk)">
        <h2 style="font:700 26px/1.15 var(--kopf);padding:6px 0 0">Gelenke einrichten <small>{{ l.momo ? 'mit ' + l.momo : '' }}</small></h2>
        <p class="leise">Momo bewegt sich dabei nicht. Du drehst jedes Gelenk von Hand bis zum Anschlag, Momo merkt sich 5° Abstand. Das geschieht im Dashboard auf Momo, das Studio zeigt die Gelenke live mit und übernimmt danach die Grenzen.</p>
        <div class="stufen" style="margin-top:14px">
          <div v-for="(s, i) in schritte" :key="i" style="display:flex;gap:12px;align-items:flex-start;padding:10px 0;border-top:1px solid var(--linie, rgba(128,128,128,.25))">
            <b :class="s.lage" style="min-width:26px;font-size:18px">{{ s.lage === 'gut' ? '✓' : s.lage === 'krit' ? '✗' : s.lage === 'warn' ? '!' : (i + 1) }}</b>
            <div><b style="font-family:var(--lese)">{{ s.name }}</b><br><span class="leise">{{ s.text }}</span></div></div></div>
        <div class="knopfreihe" style="margin-top:14px">
          <button @click="pruefen" :disabled="l.laedt">${ic('refresh-cw', 18)} {{ l.laedt ? 'Prüft …' : 'Neu prüfen' }}</button>
          <button class="momo" v-if="!l.spiegel.an" @click="einrichten(true)" :disabled="!l.momo_da">${ic('sliders-horizontal', 18)} Im Dashboard einrichten</button>
          <button v-else @click="einrichten(false)">Mitzeigen beenden</button>
          <button @click="holen_" :disabled="!l.datei || l.holt">{{ l.holt ? 'Holt …' : 'Grenzen ins Studio holen' }}</button></div>
        <p class="hinweis" style="margin-top:10px" v-if="l.text" :class="l.ok === false ? 'krit' : ''">{{ l.text }}</p>
        <p class="hinweis" style="margin-top:10px" v-if="l.spiegel.an || l.spiegel.meldung">Mitzeigen: {{ l.spiegel.meldung }}</p>
        <p class="leise" style="margin-top:10px;font-size:13px" v-if="l.geprueft">Zuletzt geprüft {{ l.geprueft }}.</p>
      </div></div></div>`,
    setup() {
      const l = reactive({ momo: '', momo_da: false, rueckenmark: null, datei: null, assistent: null, vorhanden: false,
        spiegel: { an: false, meldung: '' }, text: 'Prüft, ob Momo erreichbar ist …', ok: null, laedt: false, holt: false, geprueft: '', dashboard: null });
      const pruefen = async () => {
        l.laedt = true;
        try { const d = await holen('/api/momo/pruefen'); Object.assign(l, d, { momo_da: !!d.erreichbar, ok: d.erreichbar ? null : false }); }
        catch (e) { l.text = 'Studio-Dienst antwortet nicht.'; l.ok = false; }
        finally { l.laedt = false; }
      };
      pruefen();
      const uhr = setInterval(() => { if (l.spiegel.an || l.spiegel.meldung === 'verbindet …') holen('/api/momo/gelenke').then(d => { l.spiegel = d.spiegel; }).catch(() => {}); }, 1500);
      onUnmounted(() => clearInterval(uhr));
      const schritte = computed(() => [
        { name: 'Momo erreichbar', lage: l.laedt && !l.geprueft ? '' : l.momo_da ? 'gut' : 'krit',
          text: l.momo_da ? 'Das Studio erreicht Momo über SSH.' : 'Momo ist an, im selben Netz und per SSH erreichbar (Name „momo“ oder in den Einstellungen).' },
        { name: 'Rückenmark läuft', lage: !l.momo_da ? '' : l.rueckenmark ? 'gut' : 'krit',
          text: !l.momo_da ? 'Der Raspberry Pi im Rumpf liest die Bein-Servos. Erst prüfbar, wenn Momo erreichbar ist.'
            : l.rueckenmark ? 'Der Raspberry Pi meldet sich im Netz. Im Dashboard steht, ob er auch die Servos liest.'
            : 'Der Raspberry Pi meldet sich nicht. Ohne ihn kann das Dashboard die Beine nicht lesen, also auch nichts einrichten.' },
        { name: 'Gelenke im Dashboard einrichten', lage: !l.momo_da ? '' : l.datei ? (l.vorhanden && l.fertig === l.gelenke ? 'gut' : 'warn') : '',
          text: l.datei ? (l.vorhanden ? `Auf Momo gespeichert. Im Studio: ${l.fertig} von ${l.gelenke} Gelenken fertig geprüft.` : 'Auf Momo liegt eine Gelenk-Datei. Hol sie ins Studio, dann siehst du, wie weit sie ist.')
            : l.assistent ? 'Der Assistent im Dashboard ist gerade offen.' : 'Noch nicht eingerichtet. „Im Dashboard einrichten“ öffnet die Seite auf Momo, der Zwilling hier zeigt mit.' },
        { name: 'Grenzen ins Studio holen', lage: l.vorhanden ? 'gut' : '',
          text: l.vorhanden ? `Der Zwilling nutzt Momos Grenzen${l.stand ? ' vom ' + l.stand.slice(0, 16).replace('T', ' ') : ''}. Training und Simulation bleiben darin.` : 'Danach bewegt sich der Zwilling, auch im Training, nur so weit wie Momo selbst.' },
      ]);
      return {
        l, schritte, pruefen,
        einrichten: versuch(async an => {
          if (an && l.dashboard) window.open(l.dashboard, '_blank', 'noopener');
          const d = await senden('/api/momo/spiegel', { an }); l.spiegel = d.spiegel; l.text = '';
        }),
        holen_: versuch(async () => {
          l.holt = true;
          try { const d = await senden('/api/momo/gelenke_holen'); Object.assign(l, d); l.ok = d.ok; } finally { l.holt = false; }
        }),
      };
    },
  };

  const Einstellungen = {
    components: { PadBild },
    template: `<div class="einst">
      <section class="karte"><h2>Sprache</h2><p class="unter">Die Oberfläche des Studios ist bisher auf Deutsch. Die Auswahl gilt für die Texte in der App, Englisch wird gerade übersetzt.</p>
        <div class="wahlknopfe" role="radiogroup" aria-label="Sprache">
          <button v-for="sp in [['de', 'Deutsch'], ['en', 'English']]" :key="sp[0]" role="radio" :aria-checked="e.sprache === sp[0]" @click="setzen({ sprache: sp[0] })">{{ sp[1] }}</button></div>
        <h2 style="margin-top:26px!important">Grafik</h2><p class="unter">{{ grafikText }}</p>
        <div class="wahlknopfe">
          <button v-for="g in GRAFIK" :key="g[0]" :aria-pressed="(e.grafik || {}).stufe === g[0]" @click="setzen({ grafik: { stufe: g[0] } })">{{ g[1] }}</button></div>
        <h2 style="margin-top:26px!important">Raytracing</h2><p class="unter">Echte Spiegelungen und weicheres Licht, kostet viel Grafikspeicher. Automatisch schaltet es aus, solange auf diesem Rechner ein Training läuft, sonst ruckelt das Studio.</p>
        <div class="wahlknopfe" role="radiogroup" aria-label="Raytracing">
          <button v-for="r in [['auto', 'Automatisch'], ['an', 'An'], ['aus', 'Aus']]" :key="r[0]" role="radio" :aria-checked="((e.grafik || {}).raytracing || 'auto') === r[0]" @click="setzen({ grafik: { raytracing: r[0] } })">{{ r[1] }}</button></div>
        <h2 style="margin-top:26px!important">DLSS</h2><p class="unter">Nur mit Nvidia-RTX-Karte. DLSS rechnet aus kleinerer Auflösung hoch und macht das Bild deutlich schneller, DLAA glättet bei voller Auflösung. Automatisch nimmt DLSS Qualität, ohne RTX-Karte die normale Kantenglättung.</p>
        <div class="wahlknopfe" role="radiogroup" aria-label="DLSS">
          <button v-for="r in [['auto', 'Automatisch'], ['qualitaet', 'Qualität'], ['leistung', 'Leistung'], ['dlaa', 'DLAA'], ['aus', 'Aus']]" :key="r[0]" role="radio" :aria-checked="((e.grafik || {}).dlss || 'auto') === r[0]" @click="setzen({ grafik: { dlss: r[0] } })">{{ r[1] }}</button></div>
        <h2 style="margin-top:26px!important">Zwischenbilder</h2><p class="unter">Nur mit Nvidia-Karten ab RTX 40. Die Karte setzt zwischen zwei gerechnete Bilder ein zusätzliches, das Bild läuft flüssiger. Die Steuerung reagiert dafür etwas verzögert. In Windows muss die hardwarebeschleunigte GPU-Planung eingeschaltet sein.</p>
        <div class="wahlknopfe" role="radiogroup" aria-label="Zwischenbilder">
          <button v-for="z in [[false, 'Aus'], [true, 'An']]" :key="String(z[0])" role="radio" :aria-checked="!!(e.grafik || {}).zwischenbilder === z[0]" @click="setzen({ grafik: { zwischenbilder: z[0] } })">{{ z[1] }}</button></div>
        <h2 style="margin-top:26px!important">Fenster</h2><p class="unter">F11 schaltet jederzeit um. Die Wahl bleibt beim nächsten Start.</p>
        <div class="wahlknopfe" role="radiogroup" aria-label="Fenster">
          <button v-for="f in [[false, 'Fenster'], [true, 'Vollbild']]" :key="String(f[0])" role="radio" :aria-checked="!!(e.fenster || {}).vollbild === f[0]" @click="setzen({ fenster: { vollbild: f[0] } })">{{ f[1] }}</button></div>
        <h2 style="margin-top:26px!important">Auflösung für Aufnahmen</h2><p class="unter">„Bildschirm“ füllt immer den ganzen Bildschirm, auch über die Fernverbindung. Eine feste Größe gilt ab dem nächsten Start und nur, wenn sie auf den Bildschirm passt. Sonst nimmt das Studio die Bildschirmgröße, damit nichts abgeschnitten wird.</p>
        <div class="wahlknopfe" role="radiogroup" aria-label="Auflösung">
          <button v-for="a in [['bildschirm', 'Bildschirm'], ['1k', '1K (1920×1080)'], ['2k', '2K (2560×1440)'], ['4k', '4K (3840×2160)']]" :key="a[0]" role="radio" :aria-checked="((e.fenster || {}).aufloesung || 'bildschirm') === a[0]" @click="setzen({ fenster: { aufloesung: a[0] } })">{{ a[1] }}</button></div>
      </section>

      <section class="karte"><div class="statuszeile"><h2 style="flex:1">Momo verbinden</h2><span class="punkt" :class="{ an: !!momo }"></span>{{ momo ? 'verbunden mit ' + momo.name : 'nicht verbunden' }}</div>
        <p class="unter">Momo und dieser Rechner müssen im selben WLAN sein. Beim ersten Koppeln fragt das Studio einmal nach Momos Startpasswort, richtet danach einen Schlüssel ein und bittet dich, das Startpasswort zu ändern.</p>
        <div class="knopfreihe">
          <button @click="suchen" :disabled="m.sucht">${ic('search', 18)} {{ m.sucht ? 'Sucht …' : 'Momo im WLAN suchen' }}</button>
          <button v-if="momo" @click="testen(momo, false)">${ic('refresh-cw', 18)} Verbindung testen</button></div>
        <p v-if="m.text" class="hinweis" style="margin-top:10px" :class="m.ok === false ? 'krit' : ''">{{ m.text }}</p>
        <div v-if="m.kandidat" class="kasten">
          <b class="t">Gefunden: {{ m.kandidat.adresse }}</b>
          <p class="unter" style="margin:4px 0 12px">Einmal Momos Passwort eingeben. Das Studio legt seinen Schlüssel auf Momo ab und vergisst das Passwort sofort wieder.</p>
          <div class="feldreihe"><label class="feld">Passwort (nur dieses eine Mal)<input type="password" v-model="m.passwort" autocomplete="off" placeholder="Passwort"></label>
            <button class="haupt" @click="koppeln(false)" :disabled="!m.passwort || m.laeuft">{{ m.laeuft ? 'Koppelt …' : 'Koppeln' }}</button></div>
        </div>
        <div v-if="m.finger" class="warnkasten"><b>Erste Verbindung.</b> Fingerabdruck: <code>{{ m.finger }}</code>. Stimmt er mit dem auf Momos Bildschirm überein? Das Studio merkt ihn sich und warnt, falls er sich später ändert.
          <div class="knopfreihe" style="margin-top:8px"><button class="klein haupt" @click="koppeln(true)">Ja, vertrauen</button><button class="klein" @click="m.finger = ''">Abbrechen</button></div></div>
        <button class="klappknopf" :aria-expanded="m.profi" @click="m.profi = !m.profi">${ic('chevron-right', 14)} Für Fortgeschrittene</button>
        <div v-if="m.profi" class="feldreihe" style="margin-top:12px">
          <label class="feld">Adresse von Momo<input v-model="m.adresse"></label>
          <label class="feld">Benutzer (SSH)<input v-model="m.benutzer"></label>
          <button @click="m.kandidat = { adresse: m.adresse }">Mit dieser Adresse koppeln</button></div>
      </section>

      <section class="karte breit"><div class="statuszeile"><h2 style="flex:1">Controller</h2><span class="punkt" :class="{ an: S.pad.verbunden }"></span>{{ S.pad.verbunden ? 'verbunden' : 'kein Controller' }}</div>
        <p class="unter">Xbox-, PlayStation- und die meisten anderen Gamepads gehen per USB-Kabel oder Bluetooth. Per Kabel ist nichts einzurichten: einstecken und eine Taste drücken.</p>
        <div class="zweiteilig" style="margin-top:0">
          <div>
            <div class="pad-liste">
              <div class="pad-zeile" :class="{ an: S.pad.verbunden }">${ic('gamepad-2', 26)}<div><b>{{ S.pad.verbunden ? S.pad.name : 'Noch kein Controller gefunden' }}</b>
                <small>{{ S.pad.verbunden ? 'bereit' : 'Einstecken oder koppeln, dann eine Taste drücken' }}</small></div></div></div>
            <div class="knopfreihe" style="margin-top:12px">
              <button @click="bluetooth" :disabled="c.bt === 'sucht' || c.bt === 'koppelt'">${ic('bluetooth', 18)} {{ c.bt === 'sucht' ? 'Sucht …' : c.bt === 'koppelt' ? 'Koppelt …' : 'Neuen Controller koppeln' }}</button>
              <button @click="ruetteln" :disabled="!S.pad.verbunden">{{ c.geruettelt === null ? 'Testen' : c.geruettelt ? 'Gerüttelt ✓' : 'Rütteln geht mit diesem Controller nicht' }}</button></div>
            <p v-if="c.bt === 'sucht'" class="hinweis" style="margin-top:12px">Halte am Controller die Kopplungstaste, bis das Licht schnell blinkt. Xbox: kleine Taste oben neben dem Ladeanschluss. PlayStation: PS und Share zusammen. Das Studio sucht bis zu einer Minute und koppelt den Controller selbst.</p>
            <p v-else-if="c.bt" class="hinweis" :class="{ krit: ['kein_adapter', 'bt_aus', 'fehler'].includes(c.bt) }" style="margin-top:12px">{{ c.btText }}
              <button v-if="['kein_adapter', 'bt_aus', 'fehler', 'nichts'].includes(c.bt)" class="klein" style="margin-left:8px" @click="btEinstellungen">Bluetooth-Einstellungen öffnen</button></p>
            <div v-if="c.btListe.length && c.bt !== 'koppelt' && c.bt !== 'fertig'" class="knopfreihe" style="margin-top:8px">
              <button v-for="g in c.btListe" :key="g.id" class="klein" @click="btKoppeln(g)">{{ g.name }} koppeln</button></div>
            <div class="pad" style="margin-top:14px"><PadBild/></div>
          </div>
          <div>
            <h3 style="margin:0 0 10px;font:700 13px var(--lese);color:var(--text)">Tastenbelegung</h3>
            <table class="belegung"><tbody>
              <tr v-for="b in BELEGUNG" :key="b[0]"><td>{{ b[0] }}</td><td>{{ b[1] }}</td><td class="leise">{{ b[2] }}</td></tr>
              <tr v-for="(t, i) in ['A', 'B', 'X', 'Y']" :key="t" :class="{ an: S.pad.tasten[i] }"><td>{{ t }}</td>
                <td><select :value="S.studioGesten[t]" @change="lieblingSetzen(t, $event.target.value)" :aria-label="'Geste auf ' + t">
                  <option v-for="g in S.gesten.filter(g => !g.name.startsWith('Bereich'))" :value="g.name">{{ g.name }}</option></select></td><td class="leise">{{ i + 1 }}</td></tr>
            </tbody></table>
            <p class="hinweis" style="margin-top:8px">A, B, X und Y legst du hier selbst auf Gesten. Die Zeile leuchtet, wenn du die Taste drückst.</p>
          </div>
        </div>
      </section>

      <section class="karte breit"><h2>Wo trainiert Momo?</h2><p class="unter">Die meisten trainieren auf diesem Rechner. Mit einem Grafik-Server oder einem zweiten PC geht es schneller.</p>
        <div class="wahlkarten" role="radiogroup" aria-label="Trainingsort">
          <button role="radio" :aria-checked="ort === 'hier'" @click="setzen({ training: { ort: 'hier' } })"><b>Auf diesem Rechner</b><small>{{ hierText }}</small></button>
          <button role="radio" :aria-checked="ort === 'fern'" @click="setzen({ training: { ort: 'fern' } })"><b>Anderer Rechner (SSH)</b><small>z. B. Grafik-Server oder PC im Netz</small></button></div>
        <div v-if="ort === 'hier'" class="kasten">
          <div class="statuszeile"><b class="t" style="flex:1">Training auf diesem Rechner einrichten</b>
            <span class="punkt" :class="{ an: t.stand && t.stand.fertig }"></span>{{ t.stand ? (t.stand.fertig ? 'bereit' : 'noch einzurichten') : 'prüft …' }}</div>
          <p class="hinweis" style="margin:6px 0 12px">Momo lernt mit der Grafikkarte, und dieses Training läuft nur unter Linux. Unter Windows bringt Windows Linux selbst mit (WSL). Das Studio prüft, was fehlt, und richtet es mit dir ein. Wo ein Passwort oder Administratorrechte nötig sind, öffnet sich ein eigenes Fenster, in das du selbst tippst. Das Studio sieht keine Passwörter.</p>
          <p v-if="t.stand && t.stand.text" class="hinweis" :class="t.stand.fertig ? 'gut' : ''">{{ t.stand.text }}</p>
          <ol v-if="t.stand && t.stand.schritte.length" class="einricht-schritte">
            <li v-for="(x, i) in t.stand.schritte" :key="x.id" :class="{ gut: x.gut }">
              <span class="nr">{{ x.gut ? '✓' : i + 1 }}</span>
              <div><b>{{ x.name }}</b><small>{{ x.text }}</small></div>
              <button v-if="!x.gut && erster(x)" class="klein haupt" @click="einrichten(x.id)">Einrichten</button></li></ol>
          <div class="knopfreihe" style="margin-top:12px"><button class="klein" @click="pruefen" :disabled="t.prueft">${ic('refresh-cw', 16)} {{ t.prueft ? 'Prüft …' : 'Neu prüfen' }}</button></div>
          <p v-if="t.text" class="hinweis" style="margin-top:10px">{{ t.text }}</p>
        </div>
        <template v-if="ort === 'fern'">
          <div class="feldreihe" style="margin-top:16px">
            <label class="feld">Rechner<input v-model="f.adresse" placeholder="z. B. gpu.example.com"></label>
            <label class="feld">Benutzer<input v-model="f.benutzer" placeholder="z. B. ubuntu"></label>
            <label class="feld">Port<input v-model.number="f.port" type="number"></label>
            <button class="haupt" @click="fernTesten" :disabled="!f.adresse || f.laeuft">{{ f.laeuft ? 'Prüft …' : f.ok ? 'Verbunden ✓' : 'Verbindung testen' }}</button></div>
          <div class="kasten">
            <b class="t">Schlüssel auf den Server bringen</b>
            <p class="unter" style="margin:4px 0 14px">Momo Studio hat einen eigenen Schlüssel. Der geheime Teil bleibt immer auf diesem Rechner. Der Server braucht nur den öffentlichen Teil, damit er das Studio künftig ohne Passwort erkennt. Wähle einen der beiden Wege:</p>
            <div class="wahlkarten" role="radiogroup" aria-label="Weg zum Server">
              <button role="radio" :aria-checked="f.weg === 'pw'" @click="f.weg = 'pw'"><b>Mit Passwort, einmalig</b><small>Für eigene Server und PCs. Am bequemsten.</small></button>
              <button role="radio" :aria-checked="f.weg === 'kopie'" @click="f.weg = 'kopie'"><b>Schlüssel kopieren</b><small>Für gemietete GPU-Server mit Kundenbereich.</small></button></div>
            <div v-if="f.weg === 'pw'" style="margin-top:14px">
              <p class="hinweis" style="margin-bottom:10px">Gib einmal das Passwort für <b>{{ (f.benutzer || 'benutzer') + '@' + (f.adresse || 'rechner') }}</b> ein. Das Studio meldet sich damit an, trägt seinen öffentlichen Schlüssel in <code>~/.ssh/authorized_keys</code> ein und vergisst das Passwort sofort wieder. Es wird nirgends gespeichert.</p>
              <div class="feldreihe"><label class="feld">Passwort (nur dieses eine Mal)<input type="password" v-model="f.passwort" autocomplete="off" placeholder="Passwort"></label>
                <button class="haupt" @click="fernKoppeln(false)" :disabled="!f.adresse || !f.passwort || f.laeuft">Schlüssel übertragen</button></div></div>
            <div v-else style="margin-top:14px">
              <p class="hinweis" style="margin-bottom:6px">Kopiere den öffentlichen Schlüssel und füge ihn dort ein, wo dein Server Schlüssel annimmt:</p>
              <ul class="hinweis" style="margin:0 0 12px;padding-left:18px;line-height:1.6">
                <li><b>Gemieteter GPU-Server</b> (Vast.ai, RunPod, Lambda und andere): im Kundenbereich unter „SSH Keys“ oder „SSH Public Key“ einfügen und speichern.</li>
                <li><b>Eigener Server oder PC:</b> dort als neue Zeile in die Datei <code>~/.ssh/authorized_keys</code> des Benutzers einfügen.</li></ul>
              <div class="schluessel-zeile"><code>{{ f.schluessel || 'Schlüssel wird erzeugt …' }}</code><button class="haupt" @click="kopieren" :disabled="!f.schluessel">${ic('copy', 16)} {{ f.kopiert ? 'Kopiert ✓' : 'Kopieren' }}</button></div>
              <p class="hinweis" style="margin-top:10px">Danach oben auf „Verbindung testen“ tippen.</p></div>
            <div v-if="f.finger" class="warnkasten"><b>Erste Verbindung zu {{ f.adresse }}.</b> Fingerabdruck des Servers: <code>{{ f.finger }}</code>. Stimmt er mit dem überein, den dein Anbieter oder der Server anzeigt? Das Studio merkt ihn sich und warnt, falls er sich später ändert.
              <div class="knopfreihe" style="margin-top:8px"><button class="klein haupt" @click="f.weg === 'pw' && f.passwort ? fernKoppeln(true) : fernTesten(true)">Ja, vertrauen</button><button class="klein" @click="f.finger = ''">Abbrechen</button></div></div>
            <p v-if="f.text" class="hinweis" style="margin-top:12px" :class="f.ok === false ? 'krit' : 'gut'">{{ f.text }}</p>
          </div>
        </template>
      </section>
    </div>`,
    setup() {
      const GRAFIK = [['auto', 'Automatisch'], ['niedrig', 'Niedrig'], ['mittel', 'Mittel'], ['hoch', 'Hoch'], ['episch', 'Episch']];
      const z = reactive({ e: {}, sys: null });
      const m = reactive({ sucht: false, text: '', ok: null, kandidat: null, passwort: '', finger: '', profi: false, adresse: 'momo.local', benutzer: 'momo', laeuft: false });
      const c = reactive({ geruettelt: null, bt: '', btText: '', btListe: [] });
      const t = reactive({ stand: null, prueft: false, text: '' });
      const pruefen = versuch(async () => { t.prueft = true; try { t.stand = await holen('/api/app/training_einrichten'); } finally { t.prueft = false; } });
      pruefen();
      const f = reactive({ adresse: '', benutzer: '', port: 22, weg: 'pw', passwort: '', schluessel: '', kopiert: false, finger: '', text: '', ok: null, laeuft: false });
      const laden = versuch(async () => {
        z.e = await holen('/api/app/einstellungen');
        const tr = (z.e.trainingsrechner || [])[0];
        if (tr) Object.assign(f, { adresse: tr.adresse, benutzer: tr.benutzer, port: tr.port || 22, ok: true });
        holen('/api/app/system').then(s => (z.sys = s)).catch(() => {});
      });
      laden();
      watch(() => f.weg, w => { if (w === 'kopie' && !f.schluessel) holen('/api/app/schluessel').then(r => (f.schluessel = r.oeffentlich)).catch(e => (f.text = e.message, f.ok = false)); });
      const ergebnis = (ziel, r) => {
        ziel.finger = r.schritt === 'fingerabdruck' ? r.fingerabdruck : '';
        if (r.schritt === 'fingerabdruck') { ziel.text = ''; return; }
        ziel.ok = !!r.ok; ziel.text = r.ok ? 'Verbunden' + (r.info && r.info.name ? ' mit ' + r.info.name : '') + '. Ab jetzt ohne Passwort.' : r.text;
        if (r.ok) { ziel.passwort = ''; laden(); }
      };
      const btKoppeln = versuch(async g => {
        c.bt = 'koppelt'; c.btText = '';
        const r = await senden('/api/app/bluetooth/koppeln', { id: g.id });
        c.bt = r.ok ? 'fertig' : 'fehler';
        c.btText = r.ok ? `${r.name || g.name} ist gekoppelt. Eine Taste drücken, dann ist er bereit.` : `Koppeln hat nicht geklappt (${r.status || 'unbekannt'}). Controller wieder in den Kopplungsmodus bringen und noch einmal suchen.`;
      });
      return {
        S, z, m, c, f, t, GRAFIK, BELEGUNG, pruefen,
        erster: x => t.stand.schritte.find(y => !y.gut) === x,
        einrichten: versuch(async id => { const r = await senden('/api/app/training_einrichten', { schritt: id }); t.text = r.text; }),
        get e() { return z.e; },
        ort: computed(() => (z.e.training || {}).ort || 'hier'),
        momo: computed(() => (z.e.momos || []).find(x => x.name === z.e.aktiver_momo) || null),
        grafikText: computed(() => (z.e.grafik || {}).erkannt ? 'Vorschlag für diesen Rechner: ' + z.e.grafik.erkannt : 'Automatisch wählt die App passend zu deiner Grafikkarte.'),
        hierText: computed(() => {
          const k = z.sys && z.sys.grafikkarten && z.sys.grafikkarten[0];
          return k ? 'Vorgabe · ' + (k.name || 'Grafikkarte') : 'Vorgabe';
        }),
        setzen: versuch(async teil => { z.e = await senden('/api/app/einstellungen', teil); }),
        suchen: versuch(async () => {
          m.sucht = true; m.text = ''; m.kandidat = null;
          try {
            const r = await holen('/api/app/suchen');
            if (r.kandidaten.length) { m.kandidat = r.kandidaten[0]; m.text = ''; }
            else { m.ok = false; m.text = 'Kein Momo gefunden. Ist er eingeschaltet und im selben WLAN? Unter „Für Fortgeschrittene“ kannst du die Adresse selbst eingeben.'; }
          } finally { m.sucht = false; }
        }),
        koppeln: versuch(async vertraut => {
          m.laeuft = true;
          try {
            const r = await senden('/api/app/verbinden', { name: 'momo', adresse: m.kandidat.adresse, benutzer: m.benutzer, passwort: m.passwort, fingerabdruck: vertraut ? m.finger : undefined });
            ergebnis(m, r); if (r.ok) m.kandidat = null;
          } finally { m.laeuft = false; }
        }),
        testen: versuch(async (eintrag) => { const r = await senden('/api/app/testen', { name: eintrag.name }); ergebnis(m, r); }),
        fernKoppeln: versuch(async vertraut => {
          f.laeuft = true;
          try { ergebnis(f, await senden('/api/app/verbinden', { name: f.adresse, adresse: f.adresse, benutzer: f.benutzer, port: f.port, passwort: f.passwort, trainingsrechner: true, fingerabdruck: vertraut ? f.finger : undefined })); }
          finally { f.laeuft = false; }
        }),
        fernTesten: versuch(async vertraut => {
          f.laeuft = true;
          try { ergebnis(f, await senden('/api/app/eintragen', { name: f.adresse, adresse: f.adresse, benutzer: f.benutzer, port: f.port, trainingsrechner: true, fingerabdruck: vertraut === true ? f.finger : undefined })); }
          finally { f.laeuft = false; }
        }),
        kopieren: versuch(async () => { await navigator.clipboard.writeText(f.schluessel); f.kopiert = true; setTimeout(() => (f.kopiert = false), 2500); }),
        // Controller selbst suchen und koppeln: bis zu einer Minute, einen gefundenen Controller koppelt das Studio sofort
        bluetooth: versuch(async () => {
          c.bt = 'sucht'; c.btListe = [];
          const bis = Date.now() + 60000;
          while (Date.now() < bis) {
            const r = await senden('/api/app/bluetooth/suchen');
            if (!r.geht) { c.bt = 'fehler'; c.btText = 'Auf diesem System koppelt das Studio nicht selbst.'; return; }
            if (r.adapter === false) { c.bt = 'kein_adapter'; c.btText = 'Dieser Rechner hat kein Bluetooth. Controller per USB-Kabel anschließen oder einen Bluetooth-Stick einstecken.'; return; }
            if (r.an === false) { c.bt = 'bt_aus'; c.btText = 'Bluetooth ist ausgeschaltet. Bitte in den Bluetooth-Einstellungen einschalten und noch einmal suchen.'; return; }
            const pads = r.geraete.filter(g => g.controller);
            if (pads.length) return btKoppeln(pads[0]);
            c.btListe = r.geraete.filter(g => g.koppelbar).slice(0, 6);
          }
          c.bt = 'nichts'; c.btText = 'Kein Controller gefunden. Blinkt das Licht schnell? Dann noch einmal suchen.';
        }),
        btKoppeln,
        btEinstellungen: versuch(async () => { const r = await senden('/api/app/bluetooth'); if (!r.ok) melde('Die Bluetooth-Einstellungen ließen sich nicht öffnen. Bitte im System selbst öffnen.', 'krit'); }),
        ruetteln: async () => { c.geruettelt = await MomoPad.ruetteln(); },
        lieblingSetzen: versuch(async (t, name) => {
          const r = await senden('/api/controller', { studio: Object.assign({}, S.studioGesten, { [t]: name }) });
          S.studioGesten = r.studio; melde(t + ': ' + name);
        }),
      };
    },
  };

  const KAPITEL = [
    ['Erste Schritte', '3 Minuten', 'Momo Studio zeigt Momo in einer echten 3D-Welt. Die Bewegungen rechnet dieselbe Physik wie im Training, darum verhält sich Momo hier so wie in echt.', [
      ['Welt wählen', 'Oben rechts unter „Welt“ suchst du dir einen Ort aus, zum Beispiel Zimmer, Park oder Trainingsraum.'],
      ['Kamera bewegen', 'Mit gedrückter Maustaste ziehen dreht die Kamera um Momo, das Mausrad holt ihn näher heran.'],
      ['Momo loslaufen lassen', 'Unten in der Mitte auf „Los!“ tippen. Mit den beiden Kreisen, der Tastatur oder einem Controller steuerst du ihn.'],
      ['Platz schaffen', 'Die Leisten links und rechts klappst du über die Griffe am Rand ein und wieder aus.']],
      'Beim ersten Start zeigt das Studio drei kurze Tipps. Mit „Nächster Tipp“ blätterst du, mit dem × sind sie weg.'],
    ['Momo verbinden', '5 Minuten', 'Wenn dein echter Momo verbunden ist, macht er mit, was du im Studio auslöst.', [
      ['Momo einschalten', 'Schalter an Momos Rücken. Nach etwa einer Minute leuchten die Augen.'],
      ['Gleiches WLAN', 'Momo und dein Rechner müssen im selben WLAN sein. Manche Gast-WLANs trennen Geräte voneinander.'],
      ['Suchen und koppeln', 'Einstellungen → Momo verbinden → „Momo im WLAN suchen“. Beim ersten Mal fragt das Studio einmal nach Momos Startpasswort und richtet danach einen Schlüssel ein. Das Passwort wird nicht gespeichert.'],
      ['Fingerabdruck bestätigen', 'Beim allerersten Verbinden zeigt das Studio Momos Fingerabdruck. Stimmt er mit dem auf Momos Bildschirm überein, auf „Ja, vertrauen“ tippen.']],
      'Ändere danach Momos Startpasswort. Das Studio braucht es nicht mehr.'],
    ['Controller verbinden', '2 Minuten', 'Mit einem Gamepad steuerst du Momo wie in einem Spiel. Xbox- und PlayStation-Controller gehen, die meisten anderen auch.', [
      ['Per Kabel', 'USB-Kabel einstecken und eine Taste drücken. Unten links in der Leiste steht dann „Xbox-Pad“ oder „PS-Pad“.'],
      ['Per Bluetooth', 'Einstellungen → Controller → „Neuen Controller koppeln“. Das öffnet die Bluetooth-Einstellungen deines Systems. Dort den Controller hinzufügen.'],
      ['Kopplungstaste', 'Xbox: kleine Taste oben neben dem Ladeanschluss. PlayStation: PS-Taste und Share zusammen gedrückt halten, bis das Licht schnell blinkt.'],
      ['Testen', 'Auf „Testen“ tippen: der Controller rüttelt kurz, wenn er das kann. Linker Stick lässt Momo laufen, rechter Stick dreht ihn.']],
      'A, B, X und Y legst du unter Einstellungen → Controller selbst auf Gesten.'],
    ['Welten und Spielzeug', '4 Minuten', 'In der rechten Leiste legst du Spielzeug, Hindernisse und Möbel in die Welt. So siehst du, wie Momo damit zurechtkommt.', [
      ['Gruppe aufklappen', 'Auf Gesten, Spielzeug, Hindernisse, Möbel oder Boden tippen. Ein zweiter Tipp klappt sie wieder zu.'],
      ['Hinlegen', 'Ein Teil antippen stellt es vor Momo. In der Welt anklicken und ziehen verschiebt es.'],
      ['Wegräumen', 'Ein Teil anklicken und in der Leiste auf den Papierkorb tippen. „Alles wegräumen“ steht unter Boden.'],
      ['Geschenke', 'Spielzeug und Hindernisse sind Momos Belohnung. Am Anfang hat er nichts. Jede geschaffte Lernstufe bringt etwas dazu, das er dann auch wirklich benutzen kann.']],
      'Gesperrte Teile siehst du als Silhouette mit Schloss. Darunter steht, mit welcher Stufe sie kommen.'],
    ['Training', '6 Minuten', 'Beim Training lernt Momo in vielen tausend Durchläufen das Laufen. Das kostet Rechenleistung, darum wählst du, wo es läuft.', [
      ['Auf diesem Rechner', 'Die Vorgabe. Nichts einzurichten, du brauchst eine Nvidia-Grafikkarte.'],
      ['Auf einem anderen Rechner', 'Für einen Grafik-Server oder einen zweiten PC: Einstellungen → Wo trainiert Momo → Anderer Rechner (SSH).'],
      ['Schlüssel übertragen', 'Adresse und Benutzer eintragen. Dann entweder einmal das Passwort eingeben (das Studio richtet den Schlüssel ein und speichert das Passwort nicht) oder bei Mietservern den Schlüssel mit „Kopieren“ im Kundenbereich unter „SSH Keys“ einfügen.'],
      ['Lernstand ansehen', 'Unter Training siehst du den Lernplan. Jede bestandene Stufe kannst du unter Lernstand in der Welt ausprobieren.']],
      'Studio und Training teilen sich die Grafikkarte nicht gut. Läuft ein Training auf diesem Rechner, schließe das Studio.'],
    ['Tasten und Kürzel', '1 Minute', 'Für alle, die lieber die Tastatur nehmen.', [
      ['W A S D', 'Momo laufen lassen. Pfeile links und rechts drehen ihn, mit Umschalt schaut nur der Kopf.'],
      ['Leertaste', 'Pause und weiter.'],
      ['1 2 3 4', 'Die Gesten auf A, B, X und Y.'],
      ['Esc', 'Von jeder Seite zurück zur Welt.']], ''],
    ['Wenn etwas nicht geht', '3 Minuten', 'Die häufigsten Stolpersteine und was hilft.', [
      ['Momo wird nicht gefunden', 'Ist Momo eingeschaltet und im selben WLAN? Unter Einstellungen → Momo verbinden → Für Fortgeschrittene kannst du seine Adresse selbst eingeben.'],
      ['Controller reagiert nicht', 'Einmal ab- und wieder anstecken und eine Taste drücken. Bei Bluetooth in den Systemeinstellungen entfernen und neu koppeln.'],
      ['Studio ruckelt', 'Einstellungen → Grafik eine Stufe niedriger stellen oder Raytracing aus. Läuft ein Training auf diesem Rechner, schaltet „Automatisch“ Raytracing schon aus.'],
      ['Momo läuft nicht los', 'Ohne Lernstand kann Momo noch nicht laufen. Unter Training startest du sein erstes Training.']], ''],
  ];
  const Hilfe = {
    template: `<div class="hilfe-seite">
      <nav class="hilfe-kapitel" aria-label="Kapitel">
        <input type="text" v-model="z.suche" placeholder="Suchen, z. B. „Controller“" aria-label="Anleitung durchsuchen">
        <button v-for="k in liste" :key="k.i" :aria-current="z.k === k.i" @click="z.k = k.i"><span class="nr">{{ k.i + 1 }}</span><span><b>{{ k.titel }}</b><small>{{ k.dauer }}</small></span></button>
        <p v-if="!liste.length" class="hinweis">Nichts gefunden.</p>
      </nav>
      <article class="hilfe-text" :key="z.k">
        <div class="ueber">KAPITEL {{ z.k + 1 }} · {{ akt[1].toUpperCase() }}</div>
        <h2>{{ akt[0] }}</h2><p>{{ akt[2] }}</p>
        <ol class="hilfe-schritte">
          <li v-for="(s, i) in akt[3]" :key="i"><button class="haken" :aria-pressed="fertig(i)" @click="haken(i)" aria-label="Schritt erledigt">{{ fertig(i) ? '✓' : i + 1 }}</button>
            <div><b>{{ s[0] }}</b><p>{{ s[1] }}</p></div></li></ol>
        <div v-if="akt[4]" class="hilfe-tipp">${ic('lightbulb', 20)}<div>{{ akt[4] }}</div></div>
        <div class="hilfe-fuss">
          <button @click="z.k = Math.max(0, z.k - 1)" :disabled="z.k === 0">Zurück</button>
          <button class="haupt" @click="weiter">{{ z.k < KAPITEL.length - 1 ? 'Weiter: ' + KAPITEL[z.k + 1][0] : 'Fertig' }}</button>
          <span>{{ anzahl }} von {{ akt[3].length }} Schritten erledigt</span></div>
      </article></div>`,
    setup() {
      let erledigt = {};
      try { erledigt = JSON.parse(localStorage.getItem('momo_hilfe') || '{}'); } catch (e) {}
      const z = reactive({ k: 0, suche: '', erledigt });
      const akt = computed(() => KAPITEL[z.k]);
      const fertig = i => !!z.erledigt[z.k + '-' + i];
      return {
        z, akt, KAPITEL, fertig,
        liste: computed(() => {
          const q = z.suche.trim().toLowerCase();
          return KAPITEL.map((k, i) => ({ i, titel: k[0], dauer: k[1], text: JSON.stringify(k).toLowerCase() })).filter(k => !q || k.text.includes(q));
        }),
        anzahl: computed(() => akt.value[3].filter((_, i) => fertig(i)).length),
        haken(i) { z.erledigt = Object.assign({}, z.erledigt, { [z.k + '-' + i]: !fertig(i) }); try { localStorage.setItem('momo_hilfe', JSON.stringify(z.erledigt)); } catch (e) {} },
        weiter() { if (z.k < KAPITEL.length - 1) z.k++; else location.hash = '#steuern'; },
      };
    },
  };

  const LOGO = `<svg class="rail-logo" width="44" height="48" viewBox="0 0 44 48" aria-hidden="true"><line x1="15" y1="12" x2="12" y2="3" stroke="#e8f0f2" stroke-width="2.5" stroke-linecap="round"/><line x1="29" y1="12" x2="32" y2="3" stroke="#e8f0f2" stroke-width="2.5" stroke-linecap="round"/><circle cx="12" cy="3" r="2.6" fill="#5fd4cf"/><circle cx="32" cy="3" r="2.6" fill="#5fd4cf"/><rect x="3" y="12" width="38" height="34" rx="9" fill="#f4f6f5"/><rect x="5.5" y="14.5" width="33" height="29" rx="7" fill="#0d1114"/><rect x="13" y="24" width="6" height="8" rx="3" fill="#7fe8e2"/><rect x="25" y="24" width="6" height="8" rx="3" fill="#7fe8e2"/></svg>`;
  /* ---- Rahmen: Leiste (auf allen Seiten gleich), Kopf mit Zurück und Schließen, Inhalt ---- */
  const leiste = createApp({
    template: `<a href="#steuern" aria-label="Momo Studio, zur Welt">${LOGO}</a>
      <nav class="rail-nav" aria-label="Seiten">
        <a v-for="s in SEITEN.filter(x => !x.unten)" class="rail-knopf" :href="'#' + s.id" :aria-current="S.seite === s.id ? 'page' : null" :title="s.lang || s.name">
          <span v-html="ic(s.icon, 22)" style="display:contents"></span><span>{{ s.name }}</span></a></nav>
      <div class="rail-platz"></div>
      <nav class="rail-nav" aria-label="Hilfe und Einstellungen">
        <a v-for="s in SEITEN.filter(x => x.unten)" class="rail-knopf" :href="'#' + s.id" :aria-current="S.seite === s.id ? 'page' : null" :title="s.lang || s.name">
          <span v-html="ic(s.icon, 22)" style="display:contents"></span><span>{{ s.name }}</span></a></nav>
      <button v-if="app" type="button" class="rail-knopf rail-aus" @click="beenden" title="Momo Studio beenden (Alt+F4)"><span v-html="ic('power', 22)" style="display:contents"></span><span>Beenden</span></button>
      <a class="rail-pad" :class="{ an: S.pad.verbunden }" href="#einstellungen" :title="S.pad.verbunden ? S.pad.name : 'Controller verbinden'">
        <span v-html="ic('gamepad-2', 22)" style="display:contents"></span><span>{{ S.pad.verbunden ? padKurz : 'kein Pad' }}</span></a>`,
    setup() {
      return {
        S, SEITEN, ic, app: !!window.MOMO_DURCHSICHTIG,
        async beenden() { if (await frage('Momo Studio beenden?', 'Beenden')) senden('/api/app/beenden').catch(() => {}); },
        padKurz: computed(() => /xbox/i.test(S.pad.name) ? 'Xbox-Pad' : /dualsense|playstation|wireless controller/i.test(S.pad.name) ? 'PS-Pad' : 'Controller'),
      };
    },
  });

  const kopf = createApp({
    template: `<div class="kopfzeile-oben"><a class="zurueck" href="#steuern">${ic('chevron-left', 16)} Zurück zur Welt <kbd>Esc</kbd></a></div>
      <h1>{{ seite.lang || seite.name }}</h1><p class="ms-satz">{{ seite.satz }}</p>
      <a class="schliessen" href="#steuern" aria-label="Schließen" title="Schließen (Esc)">${ic('x', 18)}</a>
      <div class="ms-lage">
        <span v-if="S.bild.policy && S.seite !== 'einstellungen' && S.seite !== 'hilfe'"><span v-html="ic('activity', 16)" style="display:contents"></span><b>{{ policyName(S.bild.policy) }}</b></span>
        <span v-if="S.meldung" :class="{ fehlt: S.meldung.art === 'krit' }" role="status" style="color:var(--text)"><span v-html="ic(S.meldung.art === 'krit' ? 'circle-alert' : 'info', 16)" style="display:contents"></span>{{ S.meldung.text }}</span>
      </div>`,
    setup() { return { S, ic, zahl, policyName, seite: computed(() => SEITEN.find(s => s.id === S.seite) || SEITEN[0]) }; },
  });

  const inhalt = createApp({
    components: { Modell, Gesten, Steuern, Training, Pruefen, Servo, Einstellungen, Hilfe },
    template: `<component :is="name" :key="S.seite"></component>`,
    setup() {
      const namen = { modell: 'Modell', gesten: 'Gesten', steuern: 'Steuern', training: 'Training', pruefen: 'Pruefen', servo: 'Servo', einstellungen: 'Einstellungen', hilfe: 'Hilfe' };
      return { S, name: computed(() => namen[S.seite] || 'Steuern') };
    },
  });

  function kennzahlenLaden() { holen('/api/kennzahlen').then(k => (S.kennzahlen = k)).catch(() => {}); }
  function seiteAusHash() {
    const id = (location.hash || '#steuern').slice(1);
    const vorher = S.seite;
    S.seite = SEITEN.some(s => s.id === id) ? id : 'steuern';
    document.title = 'Momo Studio – ' + (SEITEN.find(s => s.id === S.seite) || SEITEN[0]).name;
    document.documentElement.dataset.seite = S.seite;
    if (S.seite !== 'steuern') { D3.waehlen(null); }
    D3.folgen = S.seite === 'steuern' && S.folgen;
    D3.dingeGruppe.visible = S.seite === 'steuern';                    // Gegenstände gehören zur Seite Momo
    if (vorher !== S.seite) {
      if (S.seite !== 'steuern' && S.seite !== 'training' && (S.bild.modus === 'policy' || S.bild.modus === 'laedt')) senden('/api/modus', { modus: 'pose' }).catch(() => {});
      if (D3.koerper.length) D3.heim();
    }
  }

  async function start() {
    seiteAusHash();
    addEventListener('hashchange', seiteAusHash);
    addEventListener('keydown', e => {                                   // Esc: von jeder Unterseite zurück zur Welt
      if (e.key === 'Escape' && FRAGE.text) { FRAGE.antwort(false); return; }
      if (e.key !== 'Escape' || S.seite === 'steuern' || document.querySelector('.auswahl-liste')) return;
      if (/INPUT|TEXTAREA/.test((document.activeElement || {}).tagName || '')) { document.activeElement.blur(); return; }
      location.hash = '#steuern';
    });
    if (localStorage.getItem('momo_leiste_zu') === '1') document.documentElement.classList.add('leiste-zu');
    leiste.mount('#momo-seite'); kopf.mount('#kopf'); inhalt.mount('#inhalt');
    const fd = document.createElement('div'); document.body.appendChild(fd);
    createApp({
      template: `<div v-if="F.text" class="frage-schirm" @keydown.esc="F.antwort(false)"><div class="frage" role="alertdialog" aria-modal="true">
        <p>{{ F.text }}</p><div class="knopfreihe"><button class="haupt" ref="ja" @click="F.antwort(true)">{{ F.ja }}</button><button @click="F.antwort(false)">Abbrechen</button></div></div></div>`,
      setup() { return { F: FRAGE }; },
      updated() { if (this.$refs.ja) this.$refs.ja.focus(); },
    }).mount(fd);
    document.documentElement.classList.add('momo');
    stromStarten();
    kennzahlenLaden();
    const [g, c, sv] = await Promise.all([holen('/api/gesten'), holen('/api/controller'), holen('/api/server')]);
    S.gInfo = { grenzen: g.grenzen, ruhe: g.ruhe, namen: g.namen, gruppen: g.gruppen };
    S.gesten = g.gesten; S.teile = c.teile; S.tArten = c.arten; S.server = sv.server; S.studioGesten = c.studio || {};
    if (S.server.length && !S.server.some(s => s.name === S.srv)) S.srv = S.server[0].name;
    MomoPad.zuordnen(c.teile);
    MomoPad.start();
    let padVorher = '';                                  // nur bei Änderung übernehmen, sonst zeichnet Vue 14-mal je Sekunde neu
    setInterval(() => {
      const p = MomoPad.zustand, neu = { verbunden: p.verbunden, name: p.name, tasten: Object.assign({}, p.tasten), vx: p.vx, vy: p.vy, wz: p.wz, lt: p.lt, rt: p.rt, quelle: p.quelle, dreht: p.dreht, kn: p.kn.map(v => Math.round(v * 20) / 20) };
      const j = JSON.stringify(neu);
      if (j !== padVorher) { padVorher = j; Object.assign(S.pad, neu); }
    }, 70);
    await szeneLaden();
    if (window.gsap && !ruhig) gsap.from('.rail-knopf', { x: -16, opacity: 0, duration: 0.45, stagger: 0.05, delay: 0.1, ease: 'power2.out', clearProps: 'all' });
  }
  start().catch(e => melde('Studio konnte nicht starten: ' + e.message, 'krit'));
})();
