"""Voice-over for the demo video, generated offline with Kokoro (open-weights text-to-speech).

    demo/.venv/bin/python demo/tts.py

Reads demo/script.json and writes one WAV per line to demo/work/voice/, plus demo/work/durations.json.
"""
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro import KPipeline

HERE = Path(__file__).parent
WORK = HERE / "work"
VOICE = "af_heart"
SPEED = 1.05
SR = 24000


def _disable_espeak_fallback() -> None:
    """On this machine espeak-ng's C library calls exit(1) while loading (wrong baked-in data path).
    Every word the dictionary does not know carries an explicit [word](/phonemes/) override in
    script.json, so the fallback is never needed. Making it raise lets Kokoro continue without it."""
    from misaki import espeak

    def _raise(*_args, **_kwargs):
        raise RuntimeError("espeak fallback disabled")

    espeak.EspeakFallback = _raise


def main() -> None:
    _disable_espeak_fallback()
    lines = json.loads((HERE / "script.json").read_text())
    (WORK / "voice").mkdir(parents=True, exist_ok=True)
    pipe = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
    durations = {}
    for key, text in lines.items():
        audio = np.concatenate([chunk[2].numpy() for chunk in pipe(text, voice=VOICE, speed=SPEED)])
        idx = np.where(np.abs(audio) > 0.01)[0]
        audio = audio[max(idx[0] - 240, 0) : idx[-1] + 2400]
        sf.write(WORK / "voice" / f"{key}.wav", audio, SR)
        durations[key] = round(len(audio) / SR, 3)
        print(key, durations[key])
    (WORK / "durations.json").write_text(json.dumps(durations, indent=1))
    words = sum(len(t.split()) for t in lines.values())
    total = sum(durations.values())
    print("TOTAL speech", round(total, 1), "s,", words, "words,", round(words / total * 60), "wpm")


if __name__ == "__main__":
    main()
