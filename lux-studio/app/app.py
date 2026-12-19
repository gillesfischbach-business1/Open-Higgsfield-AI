"""Lux Studio – freie, quelloffene KI-Werkstatt für dein Luxemburg-Spiel.

Gerechnet wird auf den kostenlosen GitHub-Rechnern (GitHub Actions) in deinem
Repo Open-Higgsfield-AI. Dein PC zeigt nur die Oberfläche an.

Start:  start.bat doppelklicken (oder: python app.py)
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import gradio as gr

import backend as b


def _fehler(e: Exception):
    if isinstance(e, b.StudioFehler):
        raise gr.Error(str(e), duration=None)
    raise gr.Error(f"Unerwarteter Fehler: {type(e).__name__}: {e}", duration=None)


def _lauf(aufgabe, prompt="", bild=None, format_="quadrat"):
    """Generator: liefert (None, Fortschritt) und am Ende (Ergebnis, Fortschritt)."""
    log: list[str] = []

    def melde(s):
        if log and log[-1].startswith("⏳") and s.startswith("⏳"):
            log[-1] = s
        else:
            log.append(s)

    erg, fehler = {}, {}

    def arbeit():
        try:
            erg.update(b.auftrag(aufgabe, prompt, bild, format_, melde=melde))
        except Exception as e:  # noqa: BLE001
            fehler["e"] = e

    t = threading.Thread(target=arbeit, daemon=True)
    t.start()
    letzter = None
    while t.is_alive():
        t.join(2)
        text = "\n".join(log)
        if text != letzter:
            letzter = text
            yield None, text
    if "e" in fehler:
        _fehler(fehler["e"])
    yield erg, "\n".join(log) + f"\nLauf auf GitHub: {erg.get('url', '')}"


FORMATE = {"Quadrat": "quadrat", "Hochformat": "hoch", "Querformat": "quer"}


# ---------------------------------------------------------------------------
# Handler (jeweils mit Fortschrittsanzeige)
# ---------------------------------------------------------------------------
def h_fabrik(beschr):
    for erg, log in _lauf("figur", beschr):
        if erg is None:
            yield None, None, None, log
        else:
            yield (b.datei(erg, "freigestellt.png") or b.datei(erg, "figur.png"),
                   b.datei(erg, "modell.glb"), erg["dateien"], log)


def h_bild(prompt, stil, fmt):
    zusatz = {"Luxemburg-Spielstil": ", realistic 3d video game art, Luxembourg, warm earthy tones, golden hour light",
              "Figur in T-Pose (für 3D)": ", full body character in a T-pose, front view, plain white background"
              }.get(stil, "")
    if not (prompt or "").strip():
        raise gr.Error("Bitte beschreibe zuerst, was auf dem Bild sein soll.")
    for erg, log in _lauf("bild", prompt.strip() + zusatz, None, FORMATE[fmt]):
        if erg is None:
            yield None, None, log
        else:
            p = b.datei(erg, "bild.png")
            yield p, p, log


def h_frei(bild):
    if not bild:
        raise gr.Error("Bitte zuerst ein Bild hochladen.")
    for erg, log in _lauf("freistellen", "", bild):
        if erg is None:
            yield None, None, log
        else:
            p = b.datei(erg, "freigestellt.png")
            yield p, p, log


def h_3d(bild):
    if not bild:
        raise gr.Error("Bitte zuerst ein Bild hochladen.")
    for erg, log in _lauf("3d", "", bild):
        if erg is None:
            yield None, None, log
        else:
            yield b.datei(erg, "modell.glb"), [p for p in erg["dateien"] if p.endswith((".glb", ".obj"))], log


def h_textur(prompt):
    if not (prompt or "").strip():
        raise gr.Error("Bitte beschreibe die Textur (z. B. „old luxembourg sandstone wall“).")
    for erg, log in _lauf("textur", prompt.strip()):
        if erg is None:
            yield None, None, None, log
        else:
            f = b.datei(erg, "textur_farbe.png")
            yield f, b.kachel_vorschau(f), [p for p in erg["dateien"] if "textur" in Path(p).name], log


def h_nahtlos(foto):
    try:
        p = b.nahtlos_offline(foto)
    except Exception as e:
        _fehler(e)
    return p, b.kachel_vorschau(p), [p], "Fertig (direkt auf deinem PC berechnet)."


def h_ergebnisse():
    dateien = sorted((p for p in b.OUT_DIR.rglob("*") if p.is_file() and not p.name.startswith("_")
                      and p.suffix.lower() in (".png", ".jpg", ".glb", ".obj")),
                     key=lambda p: p.stat().st_mtime, reverse=True)[:80]
    bilder = [str(p) for p in dateien if p.suffix.lower() in (".png", ".jpg")]
    return bilder, [str(p) for p in dateien] or None


def h_token(t):
    t = (t or "").strip()
    if not t.startswith(("github_pat_", "ghp_")):
        return "Das sieht nicht wie ein GitHub-Token aus (beginnt mit github_pat_ oder ghp_)."
    b.TOKEN_DATEI.write_text(t, encoding="utf-8")
    try:
        return b.verbindung_testen()
    except b.StudioFehler as e:
        return f"Token gespeichert, aber: {e}"


def h_test():
    try:
        return b.verbindung_testen()
    except b.StudioFehler as e:
        return f"❌ {e}"


# ---------------------------------------------------------------------------
# Oberfläche
# ---------------------------------------------------------------------------
CSS = """
.gradio-container {max-width: 1200px !important}
.hinweis {font-size: 0.92em; opacity: 0.85}
footer {display:none !important}
"""
THEMA = gr.themes.Soft(primary_hue="amber", secondary_hue="teal")
TOKEN_LINK = ("https://github.com/settings/personal-access-tokens/new?name=Lux+Studio"
              "&description=Lux+Studio+Werkstatt&expires_in=366&actions=write&contents=write")

with gr.Blocks(title="Lux Studio") as demo:
    gr.Markdown("# 🏰 Lux Studio\nFreie KI-Werkstatt für dein Luxemburg-Spiel. Gerechnet wird kostenlos "
                "auf GitHub, dein PC zeigt nur die Ergebnisse an. Ein Auftrag dauert meist **2–6 Minuten**.")
    if not b.token():
        gr.Markdown("⚠️ **Noch nicht mit GitHub verbunden.** Einmalig einrichten im Tab **„ℹ️ Hilfe & Konto“** "
                    "(ganz rechts).")

    with gr.Tabs() as tabs:
        with gr.Tab("⭐ Charakter-Fabrik", id="fabrik"):
            gr.Markdown("**Vom Text zur 3D-Figur in einem Auftrag:** Bild in T-Pose malen → Hintergrund "
                        "entfernen → 3D-Modell bauen. Beschreibung am besten auf Englisch.", elem_classes="hinweis")
            with gr.Row():
                with gr.Column():
                    f_text = gr.Textbox(label="Beschreibung der Figur", lines=3,
                                        value="young male freerunner, dark jacket, cargo pants, sneakers, small backpack")
                    f_btn = gr.Button("🚀 Figur bauen", variant="primary", size="lg")
                    f_log = gr.Textbox(label="Fortschritt", lines=7, interactive=False)
                with gr.Column():
                    f_bild = gr.Image(label="Figur (2D)", type="filepath", interactive=False)
                    f_mod = gr.Model3D(label="3D-Modell (mit der Maus drehen)")
                    f_files = gr.File(label="Dateien", file_count="multiple")
            f_btn.click(h_fabrik, [f_text], [f_bild, f_mod, f_files, f_log])

        with gr.Tab("🎨 Bild malen", id="bild"):
            gr.Markdown("Modell: **SD-Turbo** (läuft auf dem GitHub-Prozessor, 512 Pixel). "
                        "Gut für Ideen, Skizzen und Vorlagen für 3D.", elem_classes="hinweis")
            with gr.Row():
                with gr.Column():
                    i_prompt = gr.Textbox(label="Was soll auf dem Bild sein? (Englisch)", lines=3)
                    i_stil = gr.Radio(["keiner", "Luxemburg-Spielstil", "Figur in T-Pose (für 3D)"],
                                      value="Luxemburg-Spielstil", label="Stil")
                    i_fmt = gr.Radio(list(FORMATE), value="Quadrat", label="Format")
                    i_btn = gr.Button("🎨 Bild malen", variant="primary")
                    i_log = gr.Textbox(label="Fortschritt", lines=4, interactive=False)
                with gr.Column():
                    i_out = gr.Image(label="Ergebnis", type="filepath", interactive=False)
                    with gr.Row():
                        i_zu_frei = gr.Button("➡️ Hintergrund entfernen")
                        i_zu_3d = gr.Button("➡️ Zu 3D-Modell")
            i_letztes = gr.State()
            i_btn.click(h_bild, [i_prompt, i_stil, i_fmt], [i_out, i_letztes, i_log])

        with gr.Tab("✂️ Hintergrund entfernen", id="frei"):
            gr.Markdown("Modell: **ISNet** über rembg. Ergebnis: PNG mit durchsichtigem Hintergrund.",
                        elem_classes="hinweis")
            with gr.Row():
                r_in = gr.Image(label="Bild", type="filepath")
                r_out = gr.Image(label="Freigestellt", type="filepath", interactive=False, format="png")
            with gr.Row():
                r_btn = gr.Button("✂️ Freistellen", variant="primary")
                r_zu_3d = gr.Button("➡️ Zu 3D-Modell")
            r_log = gr.Textbox(label="Fortschritt", lines=3, interactive=False)
            r_letztes = gr.State()
            r_btn.click(h_frei, [r_in], [r_out, r_letztes, r_log])

        with gr.Tab("🧊 Foto → 3D", id="3d"):
            gr.Markdown("Modell: **TripoSR** (MIT). Tipp: ein Objekt oder eine Figur, von vorne, "
                        "ganzer Körper, schlichter Hintergrund. Der Hintergrund wird automatisch entfernt.",
                        elem_classes="hinweis")
            with gr.Row():
                with gr.Column():
                    d_in = gr.Image(label="Foto oder Bild", type="filepath")
                    d_btn = gr.Button("🧊 3D-Modell bauen", variant="primary")
                    d_log = gr.Textbox(label="Fortschritt", lines=5, interactive=False)
                with gr.Column():
                    d_out = gr.Model3D(label="3D-Modell (mit der Maus drehen)")
                    d_file = gr.File(label="GLB / OBJ herunterladen", file_count="multiple")
            d_btn.click(h_3d, [d_in], [d_out, d_file, d_log])

        with gr.Tab("🧱 Texturen", id="textur"):
            gr.Markdown("Oben: **nahtlose Textur mit KI** inklusive Normal-, Höhen- und Rauheits-Map. "
                        "Unten: eigenes Foto **ohne KI** sofort kachelbar machen.", elem_classes="hinweis")
            with gr.Row():
                with gr.Column():
                    t_prompt = gr.Textbox(label="Beschreibung (z. B. „old luxembourg sandstone wall“)")
                    t_btn = gr.Button("🧱 Textur mit KI (GitHub)", variant="primary")
                    t_foto = gr.Image(label="…oder eigenes Foto", type="filepath")
                    t_off = gr.Button("🔁 Foto kachelbar machen (sofort, auf deinem PC)")
                    t_log = gr.Textbox(label="Fortschritt", lines=4, interactive=False)
                with gr.Column():
                    t_out = gr.Image(label="Textur", type="filepath", interactive=False)
                    t_kachel = gr.Image(label="Kachel-Probe 3×3 (sieht man Nähte?)", interactive=False)
                    t_files = gr.File(label="Alle Maps herunterladen", file_count="multiple")
            t_btn.click(h_textur, [t_prompt], [t_out, t_kachel, t_files, t_log])
            t_off.click(h_nahtlos, [t_foto], [t_out, t_kachel, t_files, t_log])

        with gr.Tab("📂 Meine Ergebnisse", id="erg"):
            gr.Markdown(f"Alles, was du erzeugt hast (neueste zuerst). Ordner: `{b.OUT_DIR}`",
                        elem_classes="hinweis")
            e_btn = gr.Button("🔄 Aktualisieren")
            e_gal = gr.Gallery(label="Bilder", columns=6, height=420)
            e_files = gr.File(label="Alle Dateien", file_count="multiple")
            e_btn.click(h_ergebnisse, None, [e_gal, e_files])

        with gr.Tab("ℹ️ Hilfe & Konto", id="hilfe"):
            gr.Markdown(f"""
### Einmalig: mit GitHub verbinden (2 Minuten)
1. Öffne **[diesen Link]({TOKEN_LINK})** (Name und Rechte sind schon vorausgefüllt).
2. Bei **„Repository access“** wähle **„Only select repositories“** und dann **Open-Higgsfield-AI**.
3. Prüfe unter „Permissions“: **Actions = Read and write**, **Contents = Read and write**.
4. Ganz unten **„Generate token“**, den Token (beginnt mit `github_pat_`) kopieren und hier einfügen.
""")
            k_tok = gr.Textbox(label="GitHub-Token", type="password")
            with gr.Row():
                k_btn = gr.Button("Speichern und testen", variant="primary")
                k_test = gr.Button("Verbindung testen")
            k_msg = gr.Markdown()
            k_btn.click(h_token, [k_tok], [k_msg])
            k_test.click(h_test, None, [k_msg])
            gr.Markdown(f"""
### So funktioniert Lux Studio
Jeder Knopf schickt einen Auftrag an deine Werkstatt auf GitHub (Repo **{b.REPO}**, Workflow „Lux Studio“).
Ein kostenloser GitHub-Rechner (4 Prozessorkerne, 16 GB) erledigt ihn, das Studio lädt das Ergebnis herunter.
Weil das Repo öffentlich ist, sind die Rechenminuten unbegrenzt gratis. **Achtung:** Deshalb sind deine
Beschreibungen und hochgeladenen Bilder für andere sichtbar (im Zweig `lux-eingaben` und im Lauf-Protokoll).

Aufträge gehen auch **ohne dieses Programm**: auf GitHub → Reiter **Actions** → **Lux Studio** →
**Run workflow**. Das Ergebnis liegt danach im Lauf unter **Artifacts**.

### Welche Modelle stecken drin?
| Aufgabe | Modell | Lizenz |
|---|---|---|
| Bild malen, Texturen | SD-Turbo | Stability Community (gratis bis 1 Mio. $ Umsatz) |
| Hintergrund entfernen | ISNet (rembg) | Apache-2.0 / MIT |
| Foto → 3D | TripoSR | MIT |

### Was GitHub nicht kann (ehrlich)
GitHub-Rechner haben **keine Grafikkarte**. Deshalb sind die Bilder kleiner (512 Pixel), und
**Video** sowie **automatisches Skelett (Rigging)** gehen nicht. Fürs Skelett: GLB/OBJ bei
[Mixamo](https://www.mixamo.com) hochladen (kostenlos, Adobe-Konto) oder in Blender mit Rigify.

### Tipps
* Beschreibungen auf **Englisch** klappen am besten.
* Für 3D: Figur **von vorne, ganzer Körper, T-Pose, weißer Hintergrund**.
""")

    i_zu_frei.click(lambda p: (p, gr.Tabs(selected="frei")), [i_letztes], [r_in, tabs])
    i_zu_3d.click(lambda p: (p, gr.Tabs(selected="3d")), [i_letztes], [d_in, tabs])
    r_zu_3d.click(lambda p: (p, gr.Tabs(selected="3d")), [r_letztes], [d_in, tabs])


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=3).launch(
        allowed_paths=[str(b.OUT_DIR)],
        inbrowser=not os.environ.get("LUX_NOBROWSER"),
        server_name="127.0.0.1",
        theme=THEMA,
        css=CSS,
    )
