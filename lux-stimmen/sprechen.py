# Lux Stimmen: alle Spielsätze mit Chatterbox Multilingual (MIT) auf Deutsch sprechen lassen.
# Je Satz mehrere Aufnahmen, Spracherkennung (faster-whisper) prüft jede, die genaueste gewinnt.
import json, os, sys, time, re, unicodedata
import torch, torchaudio as ta
_tl = torch.load  # Modelldateien wurden auf GPU gespeichert: auf CPU umleiten
torch.load = lambda *a, **k: _tl(*a, **{**k, 'map_location': k.get('map_location') or torch.device('cpu')})
from chatterbox.mtl_tts import ChatterboxMultilingualTTS
from faster_whisper import WhisperModel

shard, shards, takes = int(sys.argv[1]), int(sys.argv[2]), int(os.environ.get('TAKES', '3'))
seed0 = int(os.environ.get('SEED', '1000'))
only = [x for x in os.environ.get('NUR', '').split(',') if x]
lines = json.load(open('lux-stimmen/lines.json'))
lines = [l for i, l in enumerate(lines) if (only and l['id'] in only) or (not only and i % shards == shard)]
out = 'ausgabe'; os.makedirs(out, exist_ok=True)
torch.set_num_threads(os.cpu_count() or 4)
t0 = time.time(); tts = ChatterboxMultilingualTTS.from_pretrained(device='cpu'); print('Modell geladen', round(time.time() - t0), 's', flush=True)
asr = WhisperModel('small', device='cpu', compute_type='int8')


def norm(s):
    s = unicodedata.normalize('NFKC', s.lower())
    s = re.sub(r'[^a-zäöüß ]+', ' ', s)
    return ' '.join(s.split())


def cer(a, b):
    a, b = norm(a), norm(b)
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        p, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            p, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, p + (ca != cb))
    return d[len(b)] / max(1, len(a))


bericht = []
for l in lines:
    text = l.get('say') or l['text']
    ref = f"lux-stimmen/refs/{l['ref']}.wav"
    best = None
    for k in range(takes):
        torch.manual_seed(seed0 + k * 17)
        t1 = time.time()
        wav = tts.generate(text, language_id='de', audio_prompt_path=ref, exaggeration=l['ex'], cfg_weight=l['cfg'], temperature=0.7 + 0.05 * (k % 4))
        p = f"{out}/{l['id']}_{k}.wav"; ta.save(p, wav, tts.sr)
        segs, _ = asr.transcribe(p, language='de', beam_size=5)
        heard = ' '.join(s.text for s in segs)
        dur = wav.shape[-1] / tts.sr
        c = cer(text, heard)
        rate = len(norm(text)) / max(dur, 0.1); pen = 0.15 if rate < 7 or rate > 22 else 0  # Stammeln/Hetzen abwerten
        score = c + pen
        print(f"{l['id']} take{k} cer={c:.3f} dur={dur:.1f}s {time.time() - t1:.0f}s | {heard}", flush=True)
        if best is None or score < best[0]: best = (score, k, c, heard, dur)
    os.replace(f"{out}/{l['id']}_{best[1]}.wav", f"{out}/{l['id']}.wav")
    for k in range(takes):
        if os.path.exists(f"{out}/{l['id']}_{k}.wav"): os.remove(f"{out}/{l['id']}_{k}.wav")
    bericht.append(dict(id=l['id'], take=best[1], cer=round(best[2], 3), dauer=round(best[4], 2), gehoert=best[3]))
json.dump(bericht, open(f'{out}/bericht_{shard}.json', 'w'), ensure_ascii=False, indent=1)
print('fertig', len(bericht), 'Sätze in', round(time.time() - t0), 's')
