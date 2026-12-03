"""PhishRadar demo video, built the same way as the Kavach (SiteGuard) demo.

    uv run --with kokoro==0.9.4 --with misaki==0.9.4 --with soundfile --with numpy python demo/tts.py     # 1. voice-over
    uv run --with playwright --with soundfile --with numpy python demo/make_demo.py                      # 2. video

Same recipe as Kavach:
  * Kokoro voice-over (voice af_heart), one WAV per line of demo/script.json
  * 1920x1080 frames: drawn slides plus a REAL recording of the live dashboard (Chrome screencast, sharp JPEGs)
  * a synthesised music pad under the voice, no third-party assets
  * the dashboard part reads from Lightning Tables for real; it never clicks Confirm or Dismiss

Output: docs/demo/phishradar-demo.mp4
"""
import base64
import html
import json
import subprocess
import time
from pathlib import Path

import numpy as np
import soundfile as sf
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "demo" / "work"
IMG = ROOT / "docs" / "img"
OUT = ROOT / "docs" / "demo" / "phishradar-demo.mp4"
DASH = "http://127.0.0.1:8010/"
W, H, SR = 1920, 1080, 24000
GAP, PAD = 0.45, 0.7  # silence between lines, and after the last line of a scene

DUR = json.loads((WORK / "durations.json").read_text())
SCENES = [
    ("intro", ["intro1"]),
    ("problem", ["prob1"]),
    ("arch", ["arch1", "arch2"]),
    ("live", ["live0", "live1", "live2", "live3"]),
    ("sql", ["sql1"]),
    ("lineage", ["gov1"]),
    ("honest", ["honest1"]),
    ("close", ["close1"]),
]


# ------------------------------------------------------------------ timeline
def plan():
    t, voice, scenes = 0.6, [], {}
    for name, keys in SCENES:
        start = t
        starts = {}
        for key in keys:
            starts[key] = t
            voice.append((t, key))
            t += DUR[key] + GAP
        t = t - GAP + PAD
        scenes[name] = (start, t, starts)
    return voice, scenes, t + 0.6


VOICE, TIMES, TOTAL = plan()


# ------------------------------------------------------------------ slides
CSS = """
*{box-sizing:border-box}
body{margin:0;width:1920px;height:1080px;overflow:hidden;color:#fff;
 font-family:-apple-system,'Helvetica Neue',Helvetica,Arial,sans-serif;
 background:radial-gradient(1200px 700px at 78% 12%,rgba(79,70,229,.30),transparent 60%),
            radial-gradient(900px 600px at 10% 95%,rgba(14,165,233,.18),transparent 60%),#080c18;
 display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.brand{position:absolute;left:70px;top:48px;font-size:34px;font-weight:700;letter-spacing:.3px;display:flex;align-items:center;gap:14px}
.dot{width:20px;height:20px;border-radius:50%;background:#4fd1a1;box-shadow:0 0 0 6px rgba(79,209,161,.2),0 0 0 14px rgba(79,209,161,.1)}
h1{font-size:150px;margin:0;letter-spacing:-2px;background:linear-gradient(90deg,#fff,#a5b4fc);-webkit-background-clip:text;color:transparent}
h2{font-size:64px;margin:0 0 30px;font-weight:700}
.sub{font-size:46px;color:#aab4d8;margin-top:22px;max-width:1500px;line-height:1.3}
.big{font-size:60px;line-height:1.35;max-width:1500px}
.label{font-size:30px;letter-spacing:6px;text-transform:uppercase;color:#7aa2ff;margin-bottom:26px}
.chips{display:flex;gap:18px;justify-content:center;margin-top:52px;flex-wrap:wrap}
.chip{padding:12px 28px;border-radius:999px;font-size:30px;font-weight:600;border:1.5px solid rgba(255,255,255,.18);background:rgba(255,255,255,.06)}
.chip.g{color:#4fd1a1;border-color:rgba(79,209,161,.5)} .chip.b{color:#7aa2ff;border-color:rgba(122,162,255,.5)} .chip.o{color:#ffb84d;border-color:rgba(255,184,77,.5)}
.red{color:#ff5d6c}.green{color:#4fd1a1}.amber{color:#ffb84d}.blue{color:#7aa2ff}
.mono{font-family:Menlo,ui-monospace,monospace}
.flow{display:flex;align-items:center;gap:10px;margin-top:20px}
.node{width:228px;min-height:190px;border-radius:22px;padding:24px 14px;background:#121a33;border:2px solid #2a3a73;display:flex;flex-direction:column;justify-content:center;gap:10px}
.node b{font-size:30px}.node span{font-size:22px;color:#9aa6d1}
.node.agent{border-color:#7c3aed;box-shadow:0 0 50px rgba(124,58,237,.35)}
.node.lt{border-color:#0ea5e9;box-shadow:0 0 50px rgba(14,165,233,.30)}
.arrow{font-size:40px;color:#7aa2ff}
.dim{opacity:.22}
.panel{background:#0e1530;border:2px solid #2a3a73;border-radius:22px;padding:28px 34px;text-align:left}
.panel h3{margin:0 0 16px;font-size:30px;color:#7aa2ff}
pre{margin:0;font-family:Menlo,ui-monospace,monospace;font-size:27px;line-height:1.5;color:#e7ecff;white-space:pre-wrap}
.kw{color:#c4a1ff}.str{color:#4fd1a1}.cm{color:#7f8bb8}
.cards{display:flex;gap:34px;margin-top:20px}
.card{width:520px;border-radius:26px;padding:44px 34px;background:#121a33;border:2px solid #2a3a73}
.card .n{font-size:120px;font-weight:800;line-height:1}.card .t{font-size:30px;color:#aab4d8;margin-top:18px;line-height:1.35}
.cap{position:absolute;bottom:40px;font-size:30px;color:#9aa6d1}
img.full{width:1720px;max-height:860px;object-fit:contain;border-radius:18px;border:2px solid #2a3a73}
"""


def page(body):
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body><div class='brand'><span class='dot'></span>PhishRadar</div>{body}</body></html>"


def data_uri(path):
    return "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def node(title, sub, cls="", dim=False):
    return f"<div class='node {cls} {'dim' if dim else ''}'><b>{title}</b><span>{sub}</span></div>"


def arch(lit):
    items = [
        ("Certificate log", "public, real", ""),
        ("Kafka", "ct_domains", ""),
        ("Flink SQL", "rules score each name", ""),
        ("Streaming Agent", "verdict + evidence", "agent"),
        ("Lightning Tables", "served to the dashboard", "lt"),
        ("Analyst", "confirm or dismiss", ""),
    ]
    parts = []
    for i, (a, b, c) in enumerate(items):
        parts.append(node(a, b, c, dim=i >= lit))
        if i < len(items) - 1:
            parts.append(f"<div class='arrow {'dim' if i + 1 >= lit else ''}'>&rarr;</div>")
    return page("<div class='label'>How it works</div><h2>From certificate log to analyst decision</h2><div class='flow'>" + "".join(parts) + "</div>")


RULES_SQL = """<span class="cm">-- risk score from simple rules</span>
(<span class="kw">CASE WHEN</span> tld <span class="kw">IN</span> (<span class="str">'help'</span>, <span class="str">'zip'</span>, <span class="str">'top'</span>, <span class="str">'live'</span>, ...) <span class="kw">THEN</span> 1 <span class="kw">ELSE</span> 0 <span class="kw">END</span>)
+ (<span class="kw">CASE WHEN</span> <span class="kw">LOCATE</span>(<span class="str">'-'</span>, label) &gt; 0 <span class="kw">THEN</span> 1 <span class="kw">ELSE</span> 0 <span class="kw">END</span>)
+ (<span class="kw">CASE WHEN</span> <span class="kw">REGEXP_EXTRACT</span>(label,
    <span class="str">'(login|secure|verify|account|support|...)'</span>, 1)
    <span class="kw">IS NOT NULL THEN</span> 1 <span class="kw">ELSE</span> 0 <span class="kw">END</span>) <span class="kw">AS</span> risk_score"""

AGENT_SQL = """<span class="cm">-- one Streaming Agent call per candidate</span>
<span class="kw">FROM</span> lookalike_candidates_v2 <span class="kw">AS</span> c,
<span class="kw">LATERAL TABLE</span>(<span class="kw">AI_RUN_AGENT</span>(
  <span class="str">`phish_triage_agent`</span>,
  <span class="kw">CONCAT</span>(<span class="str">'Certificate-log name: '</span>, c.domain,
         <span class="str">'\\nBrand imitated: '</span>, c.brand, ...),
  <span class="kw">MAP</span>[<span class="str">'debug'</span>, <span class="str">'true'</span>]
));"""


def sql_slide():
    return page(f"<div class='label'>Under the hood</div><h2>Plain Flink SQL, plus one agent call</h2>"
                f"<div style='display:flex;gap:34px'><div class='panel' style='width:900px'><h3>Rules</h3><pre>{RULES_SQL}</pre></div>"
                f"<div class='panel' style='width:860px'><h3>Streaming Agent</h3><pre>{AGENT_SQL}</pre></div></div>")


def image_slide(path, caption):
    return page(f"<div class='label'>{html.escape(caption)}</div><img class='full' src='{data_uri(path)}'>")


SLIDES = {
    "intro": page("<h1>PhishRadar</h1><div class='sub'>Catch lookalike phishing domains in public certificate logs</div>"
                  "<div class='chips'><span class='chip g'>Streaming Agents</span><span class='chip b'>Lightning Tables</span>"
                  "<span class='chip o'>Flink SQL</span><span class='chip'>Real public data</span></div>"),
    "problem": page("<div class='label'>The problem</div><div class='mono red' style='font-size:110px;font-weight:700'>appleid-info.help</div>"
                    "<div class='big' style='margin-top:40px'>A real certificate was issued for this name.<br>Brand teams often find out too late.</div>"),
    "arch_a": arch(3),
    "arch_b": arch(6),
    "sql": sql_slide(),
    "lin1": image_slide(IMG / "stream-lineage-1-whole.png", "Confluent Stream Lineage: the whole pipeline"),
    "lin2": image_slide(IMG / "stream-lineage-2-first-half.png", "First half: producer, ct_domains, candidate jobs"),
    "lin3": image_slide(IMG / "stream-lineage-3-second-half.png", "Second half: verdict jobs and topics"),
    "honest": page("<div class='label'>Honest numbers</div><div class='cards'>"
                   "<div class='card'><div class='n amber'>7 / 147</div><div class='t'>likely phishing / suspicious: the agent's labels, in the snapshot taken for this video</div></div>"
                   "<div class='card'><div class='n red'>0%</div><div class='t'>precision on our 2 test reviews. Not a measurement yet</div></div>"
                   "<div class='card'><div class='n blue'>200</div><div class='t'>rows per Lightning query, so the queue is a capped view</div></div></div>"
                   "<div class='cap'>Labels are the agent's, not proof. A person decides.</div>"),
    "close": page("<h1>PhishRadar</h1><div class='sub mono blue'>github.com/TUSHARARORATA/phishradar</div>"
                  "<div class='chips'><span class='chip g'>Streaming Agents</span><span class='chip b'>Lightning Tables</span>"
                  "<span class='chip o'>Flink SQL</span></div>"),
}


# ------------------------------------------------------------------ recording
def hold_until(page_, t0, offset):
    left = offset - (time.time() - t0)
    if left > 0:
        page_.wait_for_timeout(left * 1000)


def glide(pg, target_y, secs=1.0):
    """Scroll in small steps. A one-shot smooth scroll gives Chrome's screencast almost no frames."""
    cur = pg.evaluate("window.scrollY")
    steps = max(int(secs * 20), 1)
    for i in range(1, steps + 1):
        p = i / steps
        y = cur + (target_y - cur) * (1 - (1 - p) ** 3)
        pg.evaluate(f"window.scrollTo(0, {y})")
        pg.wait_for_timeout(secs * 1000 / steps)


def record_live(browser, frames_dir):
    """Chrome screencast of the real dashboard, timed to the voice lines (same method as the Kavach capture)."""
    start, end, lines = TIMES["live"]
    rel = {k: v - start for k, v in lines.items()}
    ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
    pg = ctx.new_page()
    cdp = ctx.new_cdp_session(pg)
    frames = []

    def on_frame(ev):
        cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        name = f"{len(frames):05d}.jpg"
        (frames_dir / name).write_bytes(base64.b64decode(ev["data"]))
        frames.append((time.time(), name))

    cdp.on("Page.screencastFrame", on_frame)
    pg.goto(DASH)
    # The first Lightning read takes several seconds. Wait for real alert rows, not the "Loading" row.
    pg.wait_for_selector("td.domain", timeout=120000)
    pg.wait_for_timeout(800)
    t0 = time.time()
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 90, "maxWidth": W, "maxHeight": H, "everyNthFrame": 1})
    pg.wait_for_timeout(300)
    # live0: show the queue as it is
    hold_until(pg, t0, rel["live1"])
    # live1: point at appleid-info.help and outline its row
    target = pg.evaluate("""() => {
      const cell = [...document.querySelectorAll('td.domain')].find(c => c.textContent.trim() === 'appleid-info.help');
      if (!cell) return 0;
      const row = cell.parentElement;
      row.style.outline = '3px solid #ff5d6c'; row.style.background = 'rgba(255,93,108,.08)';
      const r = row.getBoundingClientRect();
      return Math.max(r.top + window.scrollY - window.innerHeight / 2 + r.height / 2, 0);
    }""")
    glide(pg, target, 1.4)
    hold_until(pg, t0, rel["live2"])
    # live2: back to the top, then tick the "show benign" box (a view setting only, writes nothing)
    glide(pg, 0, 1.0)
    pg.click("#show_benign")
    pg.wait_for_timeout(700)
    glide(pg, 500, 1.2)
    hold_until(pg, t0, rel["live3"])
    # live3: untick, scroll to the top, and outline the precision panel
    glide(pg, 0, 0.8)
    pg.click("#show_benign")
    pg.evaluate("""() => {
      const p = document.querySelectorAll('.panel')[1];
      p.style.outline = '3px solid #4fd1a1'; p.style.borderRadius = '12px';
    }""")
    hold_until(pg, t0, end - start)
    cdp.send("Page.stopScreencast")
    ctx.close()
    # frame durations from real timestamps, stretched to the planned scene length
    times = [t - t0 for t, _ in frames]
    times[0] = 0.0
    segs = []
    for i, (_, name) in enumerate(frames):
        nxt = times[i + 1] if i + 1 < len(frames) else (end - start)
        segs.append((frames_dir / name, max(nxt - times[i], 0.001)))
    scale = (end - start) / sum(d for _, d in segs)
    return [(p, d * scale) for p, d in segs]


def render_slides(browser, out_dir):
    ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
    pg = ctx.new_page()
    paths = {}
    for name, htm in SLIDES.items():
        pg.set_content(htm)
        pg.wait_for_timeout(250)
        paths[name] = out_dir / f"slide_{name}.jpg"  # JPEG like the screencast frames, so ffmpeg reads one format
        pg.screenshot(path=str(paths[name]), type="jpeg", quality=95)
    ctx.close()
    return paths


# ------------------------------------------------------------------ audio and video
def music(n):
    t = np.arange(n) / SR
    x = sum(np.sin(2 * np.pi * f * t) * a for f, a in zip((110.0, 164.81, 220.0, 261.63), (0.5, 0.35, 0.3, 0.2)))
    lfo = 0.7 + 0.3 * np.sin(2 * np.pi * 0.1 * t)
    env = np.minimum(1, t / 3) * np.minimum(1, (n / SR - t) / 3)
    return (x * lfo * env * 0.05).astype(np.float32)


def build_audio(path):
    n = int((TOTAL + 1.0) * SR)
    voice = np.zeros(n, np.float32)
    for start, key in VOICE:
        wav, _ = sf.read(WORK / "voice" / f"{key}.wav", dtype="float32")
        i = int(start * SR)
        voice[i : i + len(wav)] += wav[: max(0, n - i)]
    peak = np.abs(voice).max() or 1.0
    sf.write(path, np.clip(voice * (0.9 / peak) + music(n), -1, 1), SR)


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    frames_dir = WORK / "live_frames"
    frames_dir.mkdir(exist_ok=True)
    for old in frames_dir.glob("*.jpg"):
        old.unlink()
    print(f"total {TOTAL:.1f}s")
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        slides = render_slides(browser, WORK)
        live = record_live(browser, frames_dir)
        browser.close()
    print(f"live frames: {len(live)}")

    def span(name):
        s, e, _ = TIMES[name]
        return e - s

    segs = []
    segs.append((slides["intro"], span("intro")))
    segs.append((slides["problem"], span("problem")))
    arch_start, arch_end, arch_lines = TIMES["arch"]
    split = arch_lines["arch2"] - arch_start
    segs.append((slides["arch_a"], split))
    segs.append((slides["arch_b"], (arch_end - arch_start) - split))
    segs.extend(live)
    segs.append((slides["sql"], span("sql")))
    third = span("lineage") / 3
    segs.extend([(slides["lin1"], third), (slides["lin2"], third), (slides["lin3"], third)])
    segs.append((slides["honest"], span("honest")))
    segs.append((slides["close"], span("close") + 1.2))

    lst = WORK / "frames.txt"
    lines = []
    for path, dur in segs:
        lines.append(f"file '{path}'\nduration {dur:.4f}\n")
    lines.append(f"file '{segs[-1][0]}'\n")
    lst.write_text("".join(lines))

    wav = WORK / "mix.wav"
    build_audio(wav)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wav),
         "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(OUT)],
        check=True,
    )
    print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
