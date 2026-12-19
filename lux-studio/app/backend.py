"""Lux Studio – Backend über GitHub Actions.

Dein PC rechnet nichts Schweres. Jede Aufgabe wird als Auftrag an deine
GitHub-Werkstatt geschickt (Repo Open-Higgsfield-AI, Workflow „Lux Studio“).
Ein kostenloser GitHub-Rechner führt ihn aus, das Studio lädt das Ergebnis
danach automatisch herunter.

Nötig ist einmalig ein GitHub-Token (siehe Tab „Hilfe & Konto“).
"""
from __future__ import annotations

import io
import json
import os
import time
import uuid
import zipfile
from pathlib import Path

import requests

HIER = Path(__file__).resolve().parent
OUT_DIR = Path(os.environ.get("LUX_OUT", HIER / "outputs")).resolve()
OUT_DIR.mkdir(parents=True, exist_ok=True)
TOKEN_DATEI = HIER / "github_token.txt"

REPO = os.environ.get("LUX_REPO", "gillesfischbach-business1/Open-Higgsfield-AI")
WORKFLOW = "lux-studio.yml"
EINGABE_ZWEIG = "lux-eingaben"
API = "https://api.github.com"


class StudioFehler(Exception):
    """Fehler mit verständlicher deutscher Meldung."""


# ---------------------------------------------------------------------------
# Verbindung zu GitHub
# ---------------------------------------------------------------------------
def token() -> str | None:
    t = os.environ.get("LUX_GITHUB_TOKEN")
    if not t and TOKEN_DATEI.exists():
        t = TOKEN_DATEI.read_text(encoding="utf-8").strip()
    return t or None


def _s() -> requests.Session:
    t = token()
    if not t:
        raise StudioFehler("Noch kein GitHub-Token eingetragen. Bitte einmalig im Tab „ℹ️ Hilfe & Konto“ einrichten.")
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {t}", "Accept": "application/vnd.github+json",
                      "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "lux-studio"})
    return s


def _pruefe(r: requests.Response, was: str) -> requests.Response:
    if r.status_code in (401,):
        raise StudioFehler("GitHub kennt den Token nicht (abgelaufen oder falsch kopiert). Bitte neu eintragen.")
    if r.status_code in (403, 404):
        raise StudioFehler(f"GitHub verweigert „{was}“. Hat der Token Zugriff auf das Repo {REPO} "
                           "mit den Rechten „Actions: Read and write“ und „Contents: Read and write“?")
    if r.status_code >= 400:
        raise StudioFehler(f"GitHub-Fehler bei „{was}“ ({r.status_code}): {r.text[:200]}")
    return r


def verbindung_testen() -> str:
    s = _s()
    r = _pruefe(s.get(f"{API}/repos/{REPO}", timeout=20), "Repo lesen")
    _pruefe(s.get(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW}", timeout=20), "Workflow lesen")
    return f"✅ Verbunden mit {r.json()['full_name']}. Die Werkstatt ist bereit."


# ---------------------------------------------------------------------------
# Auftrag schicken, warten, Ergebnis holen
# ---------------------------------------------------------------------------
def _eingabe_hochladen(s: requests.Session, pfad: str, auftrag: str) -> str:
    """Legt das Bild im Zweig lux-eingaben ab und gibt den Pfad dort zurück."""
    import base64
    r = s.get(f"{API}/repos/{REPO}/git/ref/heads/{EINGABE_ZWEIG}", timeout=20)
    if r.status_code == 404:  # Zweig beim ersten Mal anlegen (vom Standard-Zweig aus)
        info = _pruefe(s.get(f"{API}/repos/{REPO}", timeout=20), "Repo lesen").json()
        sha = _pruefe(s.get(f"{API}/repos/{REPO}/git/ref/heads/{info['default_branch']}", timeout=20),
                      "Zweig lesen").json()["object"]["sha"]
        _pruefe(s.post(f"{API}/repos/{REPO}/git/refs", json={"ref": f"refs/heads/{EINGABE_ZWEIG}", "sha": sha},
                       timeout=20), "Zweig anlegen")
    endung = Path(pfad).suffix.lower() or ".png"
    ziel = f"auftraege/{auftrag}{endung}"
    daten = base64.b64encode(Path(pfad).read_bytes()).decode()
    _pruefe(s.put(f"{API}/repos/{REPO}/contents/{ziel}",
                  json={"message": f"Lux Studio Eingabe {auftrag}", "content": daten, "branch": EINGABE_ZWEIG},
                  timeout=120), "Bild hochladen")
    return ziel


def _starten(s: requests.Session, inputs: dict) -> None:
    for ref in ("main", "lux-studio"):
        r = s.post(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
                   json={"ref": ref, "inputs": inputs}, timeout=30)
        if r.status_code == 204:
            return
        if r.status_code != 422:   # 422 = Workflow gibt es in diesem Zweig (noch) nicht
            _pruefe(r, "Auftrag starten")
    raise StudioFehler("Der Workflow „Lux Studio“ wurde im Repo nicht gefunden.")


def _lauf_finden(s: requests.Session, auftrag: str, frist=120) -> dict:
    ende = time.time() + frist
    while time.time() < ende:
        r = _pruefe(s.get(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW}/runs",
                          params={"event": "workflow_dispatch", "per_page": 20}, timeout=20), "Läufe lesen")
        for lauf in r.json().get("workflow_runs", []):
            if auftrag in (lauf.get("display_title") or ""):
                return lauf
        time.sleep(4)
    raise StudioFehler("GitHub hat den Auftrag nicht gestartet. Bitte noch einmal versuchen.")


def auftrag(aufgabe: str, prompt: str = "", bild: str | None = None, format_: str = "quadrat",
            melde=lambda s: None, max_minuten: int = 45) -> dict:
    """Schickt einen Auftrag, wartet und gibt {'ordner', 'dateien', 'status', 'url'} zurück."""
    s = _s()
    kennung = time.strftime("%m%d%H%M%S") + uuid.uuid4().hex[:4]
    inputs = {"aufgabe": aufgabe, "prompt": prompt or "", "format": format_, "auftrag_id": kennung}
    if bild:
        melde("Bild wird zu GitHub hochgeladen …")
        inputs["eingabe"] = _eingabe_hochladen(s, bild, kennung)
    melde("Auftrag wird gestartet …")
    _starten(s, inputs)
    lauf = _lauf_finden(s, kennung)
    url = lauf["html_url"]
    start = time.time()
    while True:
        lauf = _pruefe(s.get(f"{API}/repos/{REPO}/actions/runs/{lauf['id']}", timeout=20), "Lauf lesen").json()
        if lauf["status"] == "completed":
            break
        minuten = (time.time() - start) / 60
        if minuten > max_minuten:
            raise StudioFehler(f"Der Auftrag dauert zu lange. Du kannst ihn hier ansehen: {url}")
        text = {"queued": "wartet auf einen freien GitHub-Rechner", "in_progress": "wird gerechnet"}.get(
            lauf["status"], lauf["status"])
        melde(f"⏳ Auftrag {text} … ({minuten:.1f} Min.)")
        time.sleep(10)
    melde("Ergebnis wird heruntergeladen …")
    arts = _pruefe(s.get(f"{API}/repos/{REPO}/actions/runs/{lauf['id']}/artifacts", timeout=20),
                   "Ergebnis suchen").json().get("artifacts", [])
    if not arts:
        raise StudioFehler(f"Der Auftrag ist fehlgeschlagen, es gibt kein Ergebnis. Details: {url}")
    ordner = OUT_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}_{aufgabe}_{kennung[-4:]}"
    ordner.mkdir(parents=True, exist_ok=True)
    for a in arts:
        z = _pruefe(s.get(a["archive_download_url"], timeout=300), "Ergebnis laden")
        zipfile.ZipFile(io.BytesIO(z.content)).extractall(ordner)
    status = {}
    if (ordner / "status.json").exists():
        status = json.loads((ordner / "status.json").read_text(encoding="utf-8"))
    if not status.get("ok"):
        raise StudioFehler(f"Der GitHub-Rechner meldet: {status.get('fehler', 'unbekannter Fehler')} – Details: {url}")
    dateien = sorted(str(p) for p in ordner.iterdir() if p.name not in ("status.json",))
    melde(f"✅ Fertig in {status.get('sekunden', '?')} Sekunden Rechenzeit.")
    return {"ordner": str(ordner), "dateien": dateien, "status": status, "url": url}


def datei(erg: dict, name: str) -> str | None:
    p = Path(erg["ordner"]) / name
    return str(p) if p.exists() else None


# ---------------------------------------------------------------------------
# Werkzeuge, die direkt auf deinem PC laufen (ohne GitHub, ohne KI)
# ---------------------------------------------------------------------------
def nahtlos_offline(bild: str) -> str:
    """Macht ein Foto kachelbar."""
    import numpy as np
    from PIL import Image

    if not bild:
        raise StudioFehler("Bitte zuerst ein Foto hochladen.")
    img = np.asarray(Image.open(bild).convert("RGB"), dtype=np.float32)
    h, w, _ = img.shape

    def rampe(n: int):
        x = np.linspace(0.0, 1.0, n)
        f = 1.0 - np.abs(2.0 * x - 1.0)
        return f * f * (3 - 2 * f)

    gx = rampe(w)[None, :, None]
    img = img * gx + np.roll(img, w // 2, axis=1) * (1 - gx)
    gy = rampe(h)[:, None, None]
    img = img * gy + np.roll(img, h // 2, axis=0) * (1 - gy)
    ziel = OUT_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}_textur-nahtlos_{uuid.uuid4().hex[:4]}.png"
    Image.fromarray(np.clip(img, 0, 255).astype("uint8")).save(ziel)
    return str(ziel)


def kachel_vorschau(bild: str, n: int = 3) -> str:
    from PIL import Image

    im = Image.open(bild).convert("RGB")
    im.thumbnail((400, 400))
    w, h = im.size
    big = Image.new("RGB", (w * n, h * n))
    for i in range(n):
        for j in range(n):
            big.paste(im, (i * w, j * h))
    ziel = OUT_DIR / f"_vorschau_{uuid.uuid4().hex[:6]}.jpg"
    big.save(ziel, quality=85)
    return str(ziel)
