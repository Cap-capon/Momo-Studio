// Momo Studio – Desktop-App. Startet das Studio (Python, MuJoCo) im Hintergrund und zeigt es in einem eigenen Fenster.
// Arbeitsordner (Welt, Policies, Modell, Protokoll): <Dokumente>/Momo Studio – bleibt bei Updates erhalten.
const { app, BrowserWindow, Menu, shell, dialog } = require("electron");
const { spawn, execFile } = require("child_process");
const fs = require("fs");
const http = require("http");
const net = require("net");
const crypto = require("crypto");
const path = require("path");

const ENTWICKLUNG = !app.isPackaged;
const RES = ENTWICKLUNG ? path.join(__dirname, "resources") : process.resourcesPath;
const STUDIO_VORLAGE = path.join(RES, "studio");
// Zufalls-Schlüssel je Start: ohne ihn nimmt der Studio-Dienst keine /api/-Aufrufe an. Das Fenster bekommt ihn
// einmal über /?token=…, der Dienst legt ihn als Cookie ab. Andere Webseiten im Browser kennen ihn nicht.
const TOKEN = crypto.randomBytes(32).toString("hex");
const studioAdresse = () => `http://127.0.0.1:${port}/?token=${TOKEN}`;
// Nur echte Webseiten nach außen öffnen, keine file:-, smb:- oder Programm-Adressen.
function aussenOeffnen(url) {
  try { if (new URL(url).protocol === "https:") shell.openExternal(url); } catch (e) { /* ungültige Adresse: nichts tun */ }
}
const START_SKRIPT = ENTWICKLUNG ? path.join(__dirname, "start_studio.py") : path.join(RES, "start_studio.py");
const PYTHON = process.platform === "win32" ? path.join(RES, "python", "python.exe") : path.join(RES, "python", "bin", "python3");

let fenster = null, studio = null, port = 0, beenden = false, protokoll = null, arbeit = null;

// ---------- Arbeitsordner ----------
// Bei neuer App-Version wird der Programmteil ersetzt; was der Nutzer erzeugt (Welt, Trainingsrechner, eigene Stufen,
// Policies und Trainingsergebnisse unter ausgabe/) bleibt.
const PROGRAMMTEIL = ["momo_zwilling", "playground_momo", "extern", "projekt", "quelle_netze", "fusion_export",
  "konfig.yaml", "momo_massen.yaml", "LICENSE", "NOTICE", path.join("ausgabe", "modell")];
const NUTZERDATEIEN = ["studio_welt.json", "studio_server.json", "eigene_stufen.yaml"].map((n) => path.join("daten", n));

function arbeitsordner() {
  const ordner = process.env.MOMO_STUDIO_ORDNER || path.join(app.getPath("documents"), "Momo Studio");
  fs.mkdirSync(ordner, { recursive: true });
  const marke = path.join(ordner, ".app_version");
  const stand = fs.existsSync(marke) ? fs.readFileSync(marke, "utf8").trim() : "";
  const version = app.getVersion() + (ENTWICKLUNG ? "-dev" : "");
  if (stand !== version || ENTWICKLUNG) {
    status(stand ? "Aktualisiere den Arbeitsordner …" : "Richte den Arbeitsordner ein (einmalig) …");
    for (const teil of PROGRAMMTEIL) fs.rmSync(path.join(ordner, teil), { recursive: true, force: true });
    fs.cpSync(STUDIO_VORLAGE, ordner, {
      recursive: true, force: true, verbatimSymlinks: true,
      filter: (q) => {
        const rel = path.relative(STUDIO_VORLAGE, q);
        if (NUTZERDATEIEN.includes(rel) && fs.existsSync(path.join(ordner, rel))) return false;   // Nutzerstand behalten
        if (rel.startsWith("ausgabe" + path.sep) && !rel.startsWith(path.join("ausgabe", "modell"))
            && fs.existsSync(path.join(ordner, rel))) return false;                                   // Ergebnisse behalten
        return true;
      },
    });
    fs.writeFileSync(marke, version + "\n");
  }
  return ordner;
}

// ---------- Studio-Prozess ----------
function freierPort() {
  return new Promise((ok, fehler) => {
    const s = net.createServer();
    s.unref();
    s.on("error", fehler);
    s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => ok(p)); });
  });
}

function studioStarten(ordner) {
  const umgebung = {
    ...process.env,
    PYTHONPATH: [ordner, path.join(ordner, "extern", "Open_Duck_Playground")].join(path.delimiter),
    PYTHONNOUSERSITE: "1", PYTHONUTF8: "1", PYTHONUNBUFFERED: "1", PYTHONDONTWRITEBYTECODE: "1",
    MOMO_PROJEKT: path.join(ordner, "projekt"),
    MOMO_EXTERN: path.join(ordner, "extern"),
    MOMO_AUSGABE: path.join(ordner, "ausgabe"),
    MOMO_MODELL: path.join(ordner, "ausgabe", "modell"),
    MOMO_STUFEN: path.join(ordner, "daten", "training_stufen.yaml"),
    MOMO_VARIANTE: "app",
    MOMO_DIENST_TOKEN: TOKEN,
    MOMO_STUDIO_HOST: "127.0.0.1",
  };
  if (process.platform === "darwin") umgebung.PATH = ["/usr/local/bin", "/opt/homebrew/bin", umgebung.PATH || "/usr/bin:/bin"].join(":");
  protokoll = fs.createWriteStream(path.join(ordner, "studio_app.log"), { flags: "w" });
  studio = spawn(PYTHON, [START_SKRIPT, String(port)], { cwd: ordner, env: umgebung, windowsHide: true });
  const letzte = [];
  const lesen = (b) => {
    protokoll.write(b);
    for (const z of b.toString().split(/\r?\n/)) if (z.trim()) { letzte.push(z); if (letzte.length > 40) letzte.shift(); }
  };
  studio.stdout.on("data", lesen);
  studio.stderr.on("data", lesen);
  studio.on("exit", (code) => {
    studio = null;
    if (beenden) return;
    status("Das Studio wurde beendet (Code " + code + ").", letzte.join("\n") || "keine Ausgabe");
  });
  studio.on("error", (e) => status("Das Studio ließ sich nicht starten.", String(e)));
}

function warten(versuch = 0) {
  if (beenden || !studio) return;
  const req = http.get({ host: "127.0.0.1", port, path: "/", timeout: 2000 }, (r) => {
    r.resume();
    if (r.statusCode === 200) fenster.loadURL(studioAdresse());
    else setTimeout(() => warten(versuch + 1), 500);
  });
  req.on("error", () => {
    if (versuch === 4) status("Lade das Modell und den Simulator …");
    setTimeout(() => warten(versuch + 1), 500);
  });
  req.on("timeout", () => req.destroy());
}

function studioBeenden() {
  beenden = true;
  if (!studio) return;
  if (process.platform === "win32") execFile("taskkill", ["/pid", String(studio.pid), "/T", "/F"], () => {});
  else { try { studio.kill("SIGTERM"); } catch (e) { /* schon weg */ } }
}

// ---------- Fenster ----------
function status(text, fehler) {
  if (!fenster) return;
  const lauf = () => fenster.webContents.executeJavaScript(
    `window.momoStatus && window.momoStatus(${JSON.stringify(text)}, ${JSON.stringify(fehler || "")})`).catch(() => {});
  if (fenster.webContents.isLoading()) fenster.webContents.once("did-finish-load", lauf); else lauf();
}

function menue() {
  const vorlage = [
    ...(process.platform === "darwin" ? [{ role: "appMenu" }] : []),
    {
      label: "Momo",
      submenu: [
        { label: "Arbeitsordner öffnen", click: () => arbeit && shell.openPath(arbeit) },
        { label: "Protokoll öffnen", click: () => arbeit && shell.openPath(path.join(arbeit, "studio_app.log")) },
        { label: "Im Browser öffnen", click: () => port && shell.openExternal(studioAdresse()) },
        { type: "separator" },
        { label: "Neu laden", accelerator: "CmdOrCtrl+R", click: () => fenster && port && fenster.loadURL(studioAdresse()) },
        { role: "toggleDevTools", label: "Entwicklerwerkzeuge" },
        { role: "togglefullscreen", label: "Vollbild" },
        ...(process.platform === "darwin" ? [] : [{ type: "separator" }, { role: "quit", label: "Beenden" }]),
      ],
    },
    { role: "editMenu", label: "Bearbeiten" },
    { role: "windowMenu", label: "Fenster" },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(vorlage));
}

async function starten() {
  menue();
  fenster = new BrowserWindow({
    width: 1440, height: 900, minWidth: 900, minHeight: 600, backgroundColor: "#16181c", title: "Momo Studio",
    icon: path.join(__dirname, "build", "icon.png"),
    webPreferences: { contextIsolation: true, nodeIntegration: false, backgroundThrottling: false },
  });
  fenster.webContents.setWindowOpenHandler(({ url }) => { aussenOeffnen(url); return { action: "deny" }; });
  fenster.on("closed", () => { fenster = null; });
  await fenster.loadFile(path.join(__dirname, "ladebild.html"));
  try {
    if (!fs.existsSync(PYTHON)) throw new Error("Python fehlt in der App: " + PYTHON);
    arbeit = arbeitsordner();
    port = await freierPort();
    status("Starte den Simulator …");
    studioStarten(arbeit);
    warten();
  } catch (e) {
    status("Start fehlgeschlagen.", String(e && e.stack || e));
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => { if (fenster) { if (fenster.isMinimized()) fenster.restore(); fenster.focus(); } });
  app.whenReady().then(starten);
  app.on("before-quit", studioBeenden);
  app.on("window-all-closed", () => { studioBeenden(); app.quit(); });
  process.on("exit", studioBeenden);
}
