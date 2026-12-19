# 🏰 Lux Studio

Freie, quelloffene KI-Werkstatt (Higgsfield-Alternative) für das Luxemburg-Jump-and-Run.
Die Oberfläche läuft auf deinem PC, gerechnet wird kostenlos auf **GitHub Actions**
(Workflow `.github/workflows/lux-studio.yml`, Arbeiter in `lux-studio/worker/`).

| Aufgabe | Modell | Lizenz |
|---|---|---|
| Bild malen, nahtlose Texturen | SD-Turbo | Stability Community |
| Hintergrund entfernen | ISNet (rembg) | Apache-2.0 / MIT |
| Foto → 3D (GLB/OBJ) | TripoSR | MIT |
| Charakter-Fabrik | alle drei hintereinander | |

GitHub-Rechner haben keine Grafikkarte: kein Video, kein automatisches Rigging.

## Starten
1. Ordner `lux-studio/app` auf den PC kopieren, `start.bat` doppelklicken (braucht Python).
2. Im Tab „Hilfe & Konto“ einmalig einen GitHub-Token eintragen.

Ohne Programm: GitHub → Actions → „Lux Studio“ → „Run workflow“, Ergebnis unter „Artifacts“.
