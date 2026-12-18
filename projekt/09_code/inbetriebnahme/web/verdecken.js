/* verdecken.js – Vorführ-Modus: Adressen, WLAN-Name, Gerätenamen und Wohnort stehen nicht im Bild (Videos, Gäste).
   Nur die Anzeige ändert sich. Was eine Seite zurückschickt (Bluetooth-Adresse, Felder der Einstellungen), bleibt unberührt.
   Der Server schreibt data-vorfuehr an <html>: eine JSON-Liste fester Wörter (WLAN, Ort, Straße). Ein- und ausgeschaltet wird über /puls.json. */
(function () {
  const PUNKTE = '•••', wurzel = document.documentElement;
  const MUSTER = [
    /\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g,                                             // E-Mail
    /(https?:\/\/)[^\s/"'<>„“]+/g,                                                 // Rechner in einer Internetadresse
    /\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b/gi,                                     // Bluetooth, Funkzelle
    /(?<![\w:])(?=[0-9a-f:]*[0-9a-f])(?:[0-9a-f]{1,4}:){4,7}[0-9a-f]{1,4}(?![\w:])/gi,   // IPv6, lang (eine Uhrzeit hat nur zwei Doppelpunkte)
    /(?<![\w:])(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4})*)?::(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4})*)?(?![\w:])/gi,
    /(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w]|\.\d)/g,                            // IPv4
    /\b[\w-]+(?:\.[\w-]+)*\.(?:ts\.net|local|lan|home|fritz\.box)\b/gi,            // Namen im Heimnetz
    /(Netze: ).+/g];
  const AUS = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'OPTION']), FELDER = ['title', 'placeholder', 'aria-label'];
  let worte = null, stil = null, beob = null;

  const text = t => { let s = t;
    for (const m of MUSTER) s = s.replace(m, (_, vor) => (typeof vor === 'string' ? vor : '') + PUNKTE);
    return worte ? s.replace(worte, PUNKTE) : s; };
  const knoten = k => {
    if (k.nodeType === 3) { const e = k.parentElement; if (!e || AUS.has(e.tagName) || e.closest('#wl-name')) return;      // #wl-name liest die Seite wieder aus
      const n = text(k.data); if (n !== k.data) k.data = n; return; }
    if (k.nodeType !== 1 || AUS.has(k.tagName)) return;
    for (const f of FELDER) { const v = k.getAttribute(f); if (v) { const n = text(v); if (n !== v) k.setAttribute(f, n); } }
    k.childNodes.forEach(knoten); };

  const an = liste => {
    const w = (liste || []).filter(x => x && x.length > 2).sort((a, b) => b.length - a.length).map(x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    worte = w.length ? new RegExp('(?<![\\p{L}\\p{N}])(?:' + w.join('|') + ')(?![\\p{L}\\p{N}])', 'gu') : null;
    if (!stil) { stil = document.createElement('style');
      stil.textContent = '#n-adr td,#wl .n,#wl-name,main input:not([type]),main input[type=text],main input[type=url],main input[type=email]{color:transparent!important;text-shadow:none!important;caret-color:currentColor}' +
        'main input:not([type])::placeholder,main input[type=text]::placeholder,main input[type=url]::placeholder,main input[type=email]::placeholder{color:transparent!important}#n-adr td::selection,main input::selection{color:transparent!important}';
      document.head.appendChild(stil); }
    if (!beob) { beob = new MutationObserver(l => l.forEach(m => { if (m.type === 'childList') m.addedNodes.forEach(knoten); else knoten(m.target); }));
      beob.observe(wurzel, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: FELDER }); }
    knoten(wurzel); };

  let jetzt = wurzel.dataset.vorfuehr || '';
  window.momoVerdecken = liste => { const neu = liste ? JSON.stringify(liste) : '';
    if (neu === jetzt) return; const umschalten = !neu !== !jetzt; jetzt = neu;
    if (neu) an(liste);
    if (umschalten) location.reload(); };                  // neu laden: auch schon gezeigte Sätze und das echte Gedächtnis verschwinden
  if (jetzt) { let l = []; try { l = JSON.parse(jetzt); } catch (e) {} jetzt = JSON.stringify(l); an(l); }
})();
