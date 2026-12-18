// Töne des Startbildschirms, aus WebAudio erzeugt (keine fremden Dateien). Zeiten passen zum 14-s-Ablauf in start.html.
// Im Browser spielt start.html sie direkt; in der App lässt CEF Töne ohne Klick nicht zu, dort spielt Unreal momo_intro.wav,
// das 09_code/unreal/intro_ton/intro_ton_rendern.sh aus genau dieser Datei erzeugt.
window.momoTon = function (ac, ausgang, t) {
  'use strict';
  const haupt = ac.createGain();
  haupt.gain.value = 0.55; haupt.connect(ausgang);
  const hall = ac.createConvolver();                               // kurzer, weicher Raumhall, fester Zufall für gleiche Ergebnisse
  let saat = 7;
  const zufall = () => { saat = (saat * 16807) % 2147483647; return saat / 1073741823.5 - 1; };
  const n = Math.floor(ac.sampleRate * 1.6), b = ac.createBuffer(2, n, ac.sampleRate);
  for (let k = 0; k < 2; k++) { const d = b.getChannelData(k); for (let i = 0; i < n; i++) d[i] = zufall() * Math.pow(1 - i / n, 3); }
  hall.buffer = b;
  const hallPegel = ac.createGain(); hallPegel.gain.value = 0.3; hall.connect(hallPegel); hallPegel.connect(haupt);
  const ziel = g => { g.connect(haupt); g.connect(hall); };
  const ab = s => Math.max(ac.currentTime + 0.01, t + s);

  function ton(t0, frq, dauer, art, laut, frqEnde, zittern, halten) {
    const o = ac.createOscillator(), g = ac.createGain();
    o.type = art || 'sine'; o.frequency.setValueAtTime(frq, t0);
    if (frqEnde) o.frequency.exponentialRampToValueAtTime(frqEnde, t0 + dauer);
    if (zittern) {                                                 // leichtes Vibrato wie ein kleiner Stellmotor
      const l = ac.createOscillator(), lg = ac.createGain();
      l.frequency.value = zittern; lg.gain.value = frq * 0.03; l.connect(lg); lg.connect(o.frequency);
      l.start(t0); l.stop(t0 + dauer + 0.05);
    }
    g.gain.setValueAtTime(0.0001, t0); g.gain.exponentialRampToValueAtTime(laut, t0 + Math.min(0.04, dauer / 4));
    if (halten) g.gain.setValueAtTime(laut, t0 + dauer * halten);  // Anteil der Dauer, den der Ton voll klingt
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dauer);
    o.connect(g); ziel(g); o.start(t0); o.stop(t0 + dauer + 0.05);
  }
  function rauschen(t0, dauer, von, bis, laut) {
    const m = Math.ceil(ac.sampleRate * dauer), r = ac.createBuffer(1, m, ac.sampleRate), d = r.getChannelData(0);
    for (let i = 0; i < m; i++) d[i] = zufall();
    const s = ac.createBufferSource(), f = ac.createBiquadFilter(), g = ac.createGain();
    s.buffer = r; f.type = 'bandpass'; f.Q.value = 1.2;
    f.frequency.setValueAtTime(von, t0); f.frequency.exponentialRampToValueAtTime(bis, t0 + dauer);
    g.gain.setValueAtTime(0.0001, t0); g.gain.exponentialRampToValueAtTime(laut, t0 + dauer * 0.5); g.gain.exponentialRampToValueAtTime(0.0001, t0 + dauer);
    s.connect(f); f.connect(g); ziel(g); s.start(t0);
  }

  [0.28, 0.42, 0.56, 0.7, 2.45].forEach((s, i) => ton(ab(s), 180 + i * 90, 0.06, 'square', 0.3));    // Koreva: Zittern der Schrift
  rauschen(ab(0.35), 1.4, 300, 2600, 0.7);                                                          // Blatt dreht sich
  [1.65, 1.8, 1.95].forEach((s, i) => ton(ab(s), [1318, 1760, 2093][i], 0.9, 'sine', 0.3));         // Lichtschein
  ton(ab(4.1), 55, 2.2, 'sine', 0.8, 40); ton(ab(4.1), 110, 1.4, 'triangle', 0.15, 80);              // Unreal-Logo
  rauschen(ab(5.3), 0.9, 1200, 5000, 0.2);
  rauschen(ab(7.8), 0.8, 350, 2200, 0.4);                                                          // Momo fährt ins Bild
  ton(ab(8.55), 150, 0.35, 'sine', 0.7, 55);                                                        // landet
  ton(ab(8.8), 240, 0.18, 'sine', 0.15, 200);                                                       // federt nach
  [8.6, 8.6, 8.6].forEach((s, i) => ton(ab(s), [196, 247, 294][i], 2.4, 'sine', 0.1));             // schläft (weicher Akkord)
  ton(ab(9.25), 220, 3.0, 'triangle', 0.12, 440, 23, 0.8); ton(ab(9.25), 330, 3.0, 'sine', 0.06, 660, 0, 0.8);   // Antennen klappen hoch
  ton(ab(12.3), 1046, 0.22, 'sine', 0.45); ton(ab(12.46), 1568, 0.6, 'sine', 0.45);                 // Augen auf: „bi-ding“
  ton(ab(13.4), 2400, 0.04, 'sine', 0.15); ton(ab(13.62), 2400, 0.04, 'sine', 0.15);                // blinzelt
};
