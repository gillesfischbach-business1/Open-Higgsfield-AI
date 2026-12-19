"""Lux Studio – Arbeiter für GitHub Actions (nur CPU, keine Konten nötig).

Aufgaben:
  bild        Text -> Bild                     (SD-Turbo)
  freistellen Bild -> PNG ohne Hintergrund     (rembg / BiRefNet bzw. ISNet)
  3d          Bild -> 3D-Modell (GLB)          (TripoSR, MIT)
  textur      Text -> nahtlose Textur + PBR-Maps (SD-Turbo mit Rundum-Faltung)
  figur       Text -> T-Pose-Bild -> freistellen -> 3D-Modell

Aufruf: python run.py --aufgabe bild --prompt "..." [--eingabe datei.png] --aus ergebnis/
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HIER = Path(__file__).resolve().parent
STIL_TPOSE = ("full body game character standing in a T-pose, arms straight out to the sides, "
              "front view, whole body visible from head to feet, plain white background, "
              "even soft studio lighting, 3d render, game asset")
NEGATIV = "blurry, cropped, cut off, text, watermark, deformed"

LOG: list[str] = []


def log(s: str) -> None:
    zeile = f"[{time.strftime('%H:%M:%S')}] {s}"
    LOG.append(zeile)
    print(zeile, flush=True)


# ---------------------------------------------------------------------------
# Bild malen (SD-Turbo, 512 px, 1–4 Schritte – auf CPU ca. 10–40 Sekunden)
# ---------------------------------------------------------------------------
_PIPE = None


def _pipe():
    global _PIPE
    if _PIPE is None:
        import torch
        from diffusers import AutoPipelineForText2Image
        torch.set_num_threads(os.cpu_count() or 4)
        log("Lade Bildmodell SD-Turbo …")
        _PIPE = AutoPipelineForText2Image.from_pretrained("stabilityai/sd-turbo", torch_dtype=torch.float32)
        _PIPE.set_progress_bar_config(disable=True)
    return _PIPE


def bild(prompt: str, aus: Path, breite=512, hoehe=512, schritte=4, seed=None, name="bild") -> Path:
    import torch
    pipe = _pipe()
    g = torch.Generator().manual_seed(int(seed) if seed not in (None, "") else int(time.time()) % 2**31)
    log(f"Male Bild ({breite}×{hoehe}, {schritte} Schritte): {prompt[:80]}")
    img = pipe(prompt=prompt, num_inference_steps=int(schritte), guidance_scale=0.0,
               width=int(breite), height=int(hoehe), generator=g).images[0]
    ziel = aus / f"{name}.png"
    img.save(ziel)
    arr = np.asarray(img, dtype=np.float32)
    log(f"Bild fertig: {img.size[0]}×{img.size[1]}, Helligkeit {arr.mean():.0f}/255, Kontrast {arr.std():.0f}")
    return ziel


# ---------------------------------------------------------------------------
# Hintergrund entfernen (rembg, Modelle kommen von GitHub-Releases)
# ---------------------------------------------------------------------------
def freistellen(eingabe: Path, aus: Path, modell="isnet-general-use") -> Path:
    from rembg import new_session, remove
    log(f"Entferne Hintergrund ({modell}) …")
    sess = new_session(modell)
    img = Image.open(eingabe).convert("RGB")
    out = remove(img, session=sess)
    ziel = aus / "freigestellt.png"
    out.save(ziel)
    alpha = np.asarray(out)[..., 3]
    log(f"Freigestellt: {100 * (alpha > 128).mean():.0f} % des Bildes bleiben stehen")
    return ziel


# ---------------------------------------------------------------------------
# Foto -> 3D (TripoSR, MIT) – auf CPU ca. 1–3 Minuten
# ---------------------------------------------------------------------------
def _triposr_bereit() -> Path:
    ziel = HIER / "_TripoSR"
    if not (ziel / "tsr").exists():
        log("Hole TripoSR von GitHub …")
        subprocess.run(["git", "clone", "--depth", "1",
                        "https://github.com/VAST-AI-Research/TripoSR", str(ziel)], check=True)
    # TripoSR braucht eigentlich "torchmcubes" (muss kompiliert werden).
    # Wir ersetzen es durch PyMCubes, das fertig installierbar ist.
    sys.path.insert(0, str(HIER / "shim"))
    sys.path.insert(0, str(ziel))
    return ziel


def _vorbereiten(eingabe: Path, rand=0.85) -> Image.Image:
    """Freistellen, zuschneiden, auf grauen Hintergrund setzen (wie TripoSR-Demo)."""
    img = Image.open(eingabe)
    if img.mode != "RGBA" or np.asarray(img)[..., 3].min() == 255:
        from rembg import new_session, remove
        img = remove(img.convert("RGB"), session=new_session("isnet-general-use"))
    a = np.asarray(img.convert("RGBA")).astype(np.float32) / 255.0
    alpha = a[..., 3]
    ys, xs = np.where(alpha > 0.5)
    if len(xs) == 0:
        raise RuntimeError("Im Bild wurde kein Objekt gefunden.")
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    a = a[y0:y1 + 1, x0:x1 + 1]
    h, w = a.shape[:2]
    s = int(max(h, w) / rand)
    leinwand = np.zeros((s, s, 4), np.float32)
    oy, ox = (s - h) // 2, (s - w) // 2
    leinwand[oy:oy + h, ox:ox + w] = a
    rgb = leinwand[..., :3] * leinwand[..., 3:4] + 0.5 * (1 - leinwand[..., 3:4])
    return Image.fromarray((rgb * 255).astype(np.uint8))


def dreid(eingabe: Path, aus: Path, aufloesung=256) -> Path:
    import torch
    _triposr_bereit()
    from tsr.system import TSR  # noqa: E402

    torch.set_num_threads(os.cpu_count() or 4)
    log("Bereite Bild für 3D vor …")
    img = _vorbereiten(eingabe)
    img.save(aus / "3d-eingabe.png")
    log("Lade TripoSR …")
    model = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt")
    model.renderer.set_chunk_size(8192)
    log("Baue 3D-Modell (dauert auf CPU 1–3 Minuten) …")
    with torch.no_grad():
        codes = model([img], device="cpu")
        mesh = model.extract_mesh(codes, True, resolution=int(aufloesung))[0]
    import trimesh
    if mesh.volume < 0:  # Flächen zeigen nach innen → umdrehen
        mesh.invert()
    # Ausrichtung wie in der TripoSR-Demo (Y nach oben für Godot/Blender)
    mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
    mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    ziel = aus / "modell.glb"
    mesh.export(ziel)
    mesh.export(aus / "modell.obj")
    log(f"3D-Modell fertig: {len(mesh.vertices)} Punkte, {len(mesh.faces)} Dreiecke")
    return ziel


# ---------------------------------------------------------------------------
# Nahtlose Textur + PBR-Maps
# ---------------------------------------------------------------------------
def _rundum(pipe) -> None:
    """Alle Faltungen 'rundum' rechnen lassen → Bild ist an allen Rändern kachelbar."""
    import torch
    for modul in (pipe.unet, pipe.vae):
        for m in modul.modules():
            if isinstance(m, torch.nn.Conv2d):
                m.padding_mode = "circular"


def pbr_maps(farbe: Path, aus: Path, staerke=4.0) -> dict:
    img = np.asarray(Image.open(farbe).convert("L"), dtype=np.float32) / 255.0
    hoehe = np.asarray(Image.fromarray((img * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2)),
                       dtype=np.float32) / 255.0
    dx = (np.roll(hoehe, -1, 1) - np.roll(hoehe, 1, 1)) * staerke
    dy = (np.roll(hoehe, -1, 0) - np.roll(hoehe, 1, 0)) * staerke
    n = np.stack([-dx, dy, np.ones_like(dx)], -1)          # OpenGL-Normalen (Godot/Blender)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    normal = ((n * 0.5 + 0.5) * 255).astype(np.uint8)
    rau = np.clip(0.55 + (0.5 - hoehe) * 0.6, 0, 1)
    pfade = {
        "normal": aus / "textur_normal.png",
        "hoehe": aus / "textur_hoehe.png",
        "rauheit": aus / "textur_rauheit.png",
    }
    Image.fromarray(normal).save(pfade["normal"])
    Image.fromarray((hoehe * 255).astype(np.uint8)).save(pfade["hoehe"])
    Image.fromarray((rau * 255).astype(np.uint8)).save(pfade["rauheit"])
    return pfade


def kachel_probe(farbe: Path, aus: Path) -> Path:
    im = Image.open(farbe).convert("RGB")
    w, h = im.size
    big = Image.new("RGB", (w * 2, h * 2))
    for i in range(2):
        for j in range(2):
            big.paste(im, (i * w, j * h))
    ziel = aus / "kachel-probe.jpg"
    big.save(ziel, quality=88)
    return ziel


def textur(prompt: str, aus: Path, seed=None) -> Path:
    pipe = _pipe()
    _rundum(pipe)
    voll = f"{prompt}, seamless tileable texture, flat top-down photo, even lighting, no shadows, high detail"
    f = bild(voll, aus, 512, 512, 4, seed, name="textur_farbe")
    pbr_maps(f, aus)
    kachel_probe(f, aus)
    return f


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--aufgabe", required=True, choices=["bild", "freistellen", "3d", "textur", "figur"])
    ap.add_argument("--prompt", default="")
    ap.add_argument("--eingabe", default="")
    ap.add_argument("--format", default="quadrat", choices=["quadrat", "hoch", "quer"])
    ap.add_argument("--seed", default="")
    ap.add_argument("--aus", default="ergebnis")
    a = ap.parse_args()
    aus = Path(a.aus)
    aus.mkdir(parents=True, exist_ok=True)
    groesse = {"quadrat": (512, 512), "hoch": (512, 704), "quer": (704, 512)}[a.format]
    status = {"aufgabe": a.aufgabe, "ok": False}
    t0 = time.time()
    try:
        if a.aufgabe in ("bild", "textur", "figur") and not a.prompt.strip():
            raise RuntimeError("Bitte eine Beschreibung (prompt) angeben.")
        if a.aufgabe in ("freistellen", "3d") and not (a.eingabe and Path(a.eingabe).exists()):
            raise RuntimeError("Bitte ein Eingabebild angeben.")
        if a.aufgabe == "bild":
            bild(a.prompt, aus, *groesse, seed=a.seed)
        elif a.aufgabe == "freistellen":
            freistellen(Path(a.eingabe), aus)
        elif a.aufgabe == "3d":
            dreid(Path(a.eingabe), aus)
        elif a.aufgabe == "textur":
            textur(a.prompt, aus, a.seed)
        elif a.aufgabe == "figur":
            b = bild(f"{a.prompt}, {STIL_TPOSE}", aus, 512, 704, 4, a.seed, name="figur")
            fr = freistellen(b, aus)
            dreid(fr, aus)
        status["ok"] = True
        log(f"Fertig in {time.time() - t0:.0f} Sekunden.")
    except Exception as e:  # verständliche Meldung statt Absturz
        import traceback
        traceback.print_exc()
        status["fehler"] = f"{type(e).__name__}: {e}"
        log(f"FEHLER: {status['fehler']}")
    status["sekunden"] = round(time.time() - t0)
    status["dateien"] = sorted(p.name for p in aus.iterdir())
    (aus / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    (aus / "protokoll.txt").write_text("\n".join(LOG), encoding="utf-8")
    if os.environ.get("GITHUB_ACTIONS"):  # Kurzfassung oben im Lauf anzeigen
        kurz = " | ".join(z.split("] ", 1)[-1] for z in LOG[-6:]).replace("\n", " ")
        print(f"::notice title=Lux Studio {a.aufgabe}::{'OK' if status['ok'] else 'FEHLER'} – {kurz}"[:900])
    return 0 if status["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
