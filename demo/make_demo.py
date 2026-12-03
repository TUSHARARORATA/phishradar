"""PhishRadar demo video (about 100 seconds), built from the real running dashboard.

    uv run --with playwright python demo/make_demo.py

What it does, in order:
  1. Writes the narration with macOS `say` (built-in voice, no download) and turns it into audio.
  2. Gives each scene a length that fits its narration.
  3. Records the browser with Playwright while it plays the scenes: title and explainer slides,
     the LIVE dashboard at http://127.0.0.1:8010 (real data from Lightning Tables), and the
     analyst_decisions table read back from Lightning.
  4. Joins the video and the narration into docs/demo/phishradar-demo.mp4 with ffmpeg.

It never clicks Confirm or Dismiss, so it does not write any decisions.
"""
import json
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "demo" / "work"
OUT = ROOT / "docs" / "demo" / "phishradar-demo.mp4"
DASH = "http://127.0.0.1:8010/"
CLUSTER, ENV = "lkc-j52gdw8", "env-kz83rg"
W, H = 1280, 720

STYLE = """
body{margin:0;height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;
background:#0b1020;color:#e7ecff;font-family:-apple-system,Helvetica,Arial,sans-serif;text-align:center}
h1{font-size:64px;margin:0 0 14px} h2{font-size:34px;margin:0 0 18px;color:#9aa6d1;font-weight:600}
p{font-size:26px;line-height:1.4;max-width:980px;margin:8px 0}
.red{color:#ff5d6c} .green{color:#4fd1a1} .amber{color:#ffb84d} .blue{color:#7aa2ff}
.flow{display:flex;gap:14px;align-items:center;flex-wrap:wrap;justify-content:center;margin-top:24px}
.box{background:#121a33;border:1px solid #23305a;border-radius:12px;padding:16px 18px;font-size:20px;min-width:150px}
.arrow{font-size:30px;color:#9aa6d1}
table{border-collapse:collapse;font-size:20px;margin-top:10px} td,th{border-bottom:1px solid #23305a;padding:8px 14px;text-align:left}
th{color:#9aa6d1} code{font-family:Menlo,monospace;font-size:18px;color:#9aa6d1}
"""


def page_html(body):
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{STYLE}</style></head><body>{body}</body></html>"


def fetch_decisions():
    cmd = ["confluent", "lightning", "query", "--cluster", CLUSTER, "--environment", ENV, "--sql",
           "SELECT domain, decision, analyst, decided_at FROM analyst_decisions ORDER BY decided_at DESC LIMIT 5",
           "--max-rows", "10", "-o", "json"]
    try:
        rows = json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout or "[]")
    except Exception:
        rows = []
    return rows


def lightning_html(rows):
    body = "".join(
        f"<tr><td>{r['domain'][:58]}</td><td class='{'red' if r['decision']=='CONFIRM' else 'green'}'>{r['decision']}</td>"
        f"<td>{r['analyst']}</td><td>{r['decided_at'][11:19]} UTC</td></tr>" for r in rows)
    return page_html(f"""
      <h2>Lightning Tables: analyst_decisions</h2>
      <code>SELECT domain, decision, analyst, decided_at FROM analyst_decisions</code>
      <table><tr><th>Name seen in certificate log</th><th>Decision</th><th>Analyst</th><th>Time</th></tr>{body}</table>""")


TITLE = page_html("""<h1>PhishRadar</h1><h2>Lookalike phishing domains, found in public certificate logs</h2>
  <p>Built on Confluent: Kafka, Flink SQL, Streaming Agents, Lightning Tables</p>""")

PROBLEM = page_html("""<h2>The problem</h2>
  <p>Scammers register names like <span class='red'>appleid-info.help</span></p>
  <p>and get a real certificate for them. The brand finds out too late.</p>""")

PIPELINE = page_html("""<h2>How it works</h2><div class='flow'>
  <div class='box'>Certificate logs<br><small>public CT log</small></div><div class='arrow'>&rarr;</div>
  <div class='box'>Kafka<br><small>ct_domains</small></div><div class='arrow'>&rarr;</div>
  <div class='box'>Flink SQL<br><small>rules score each name</small></div><div class='arrow'>&rarr;</div>
  <div class='box'>Streaming Agent<br><small>verdict + evidence</small></div><div class='arrow'>&rarr;</div>
  <div class='box'>Lightning Tables<br><small>served to dashboard</small></div></div>""")

HONEST = page_html("""<h2>Honest limits</h2>
  <p>The agent only suggests. A person confirms or dismisses.</p>
  <p>On our two test reviews, precision is <span class='amber'>0%</span>. We are still measuring it.</p>""")

CLOSE = page_html("""<h1>PhishRadar</h1>
  <p>Real certificate data, Flink SQL, a Streaming Agent, and Lightning Tables.</p>
  <p class='blue'>The code is on GitHub: TUSHARARORATA/phishradar</p>""")

# (scene id, narration, kind, arg). kind: static (html), dash (live page), toggle, scroll
SCENES = [
    ("title", "PhishRadar. It finds lookalike phishing domains in public certificate logs, using Confluent.", "static", TITLE),
    ("problem", "Scammers register names like apple id dash info dot help, and get a real certificate for them. The brand finds out too late.", "static", PROBLEM),
    ("pipeline", "Certificate logs stream into Kafka. Flink S Q L flags names that copy a brand. A Streaming Agent reads each one and writes a verdict with evidence. Lightning Tables serve the results.", "static", PIPELINE),
    ("dash", "This is the analyst queue, reading live from Lightning Tables. Agent-flagged names come first.", "dash", None),
    ("toggle", "Benign-looking names are hidden by default. Tick the box to see them.", "toggle", None),
    ("decide", "An analyst confirms or dismisses each alert. Every click writes a decision to Kafka, and the precision panel updates from it.", "scroll", None),
    ("lightning", "The same decisions, read back from Lightning Tables, with the analyst name and the time.", "static", "LIGHTNING"),
    ("honest", "The agent only suggests, and a person decides. On our two test reviews, precision is zero percent. We are still measuring it.", "static", HONEST),
    ("close", "PhishRadar. Real certificate data, Flink S Q L, a Streaming Agent, and Lightning Tables. The code is on GitHub.", "static", CLOSE),
]


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


# Minimum seconds per scene, so the live dashboard has time to be read on screen.
# Target: about half the length of the Kavach demo (193 s), so roughly 90 s here.
MIN_SECONDS = {"dash": 12.0, "toggle": 10.0, "decide": 12.0, "lightning": 10.0, "honest": 10.0}


def make_audio():
    """Narration per scene, each padded to its scene length. Returns the scene lengths."""
    lengths, padded = [], []
    for sid, text, _, _ in SCENES:
        aiff, wav, pad = WORK / f"{sid}.aiff", WORK / f"{sid}.wav", WORK / f"{sid}_pad.wav"
        run(["say", "-v", "Samantha", "-r", "185", "-o", str(aiff), text])
        run(["ffmpeg", "-y", "-i", str(aiff), "-ar", "44100", "-ac", "1", str(wav)])
        length = max(MIN_SECONDS.get(sid, 4.0), duration(wav) + 0.8)
        run(["ffmpeg", "-y", "-i", str(wav), "-af", "apad", "-t", f"{length:.2f}", "-ar", "44100", "-ac", "1", str(pad)])
        lengths.append(length)
        padded.append(pad)
    concat = WORK / "audio_list.txt"
    concat.write_text("".join(f"file '{p}'\n" for p in padded))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c:a", "aac", "-b:a", "160k",
         str(WORK / "narration.m4a")])
    return lengths


def record(lengths, rows):
    for old in WORK.glob("*.webm"):
        old.unlink()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": W, "height": H},
                                  record_video_dir=str(WORK), record_video_size={"width": W, "height": H})
        page = ctx.new_page()
        for (sid, _, kind, arg), length in zip(SCENES, lengths):
            started = time.time()
            if kind == "static":
                html = lightning_html(rows) if arg == "LIGHTNING" else arg
                page.set_content(html)
            elif kind == "dash":
                page.goto(DASH)
                page.wait_for_selector("#rows")
                page.wait_for_timeout(1500)
            elif kind == "toggle":
                page.wait_for_timeout(1200)
                page.click("#show_benign")  # only ticks the view checkbox; writes nothing
            elif kind == "scroll":
                page.evaluate("document.querySelector('.panel').scrollIntoView({behavior:'smooth'})")
            remaining = length - (time.time() - started)
            if remaining > 0:
                page.wait_for_timeout(remaining * 1000)
            print(f"  scene {sid}: {length:.1f}s")
        video = page.video
        ctx.close()
        raw = Path(video.path())
        browser.close()
        return raw


def build(raw):
    video = WORK / "video.mp4"
    run(["ffmpeg", "-y", "-i", str(raw), "-vf", f"fps=30,scale={W}:{H}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-preset", "veryfast", "-an", str(video)])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-i", str(video), "-i", str(WORK / "narration.m4a"), "-map", "0:v", "-map", "1:a",
         "-c:v", "copy", "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(OUT)])
    print(f"wrote {OUT} ({duration(OUT):.1f}s)")


if __name__ == "__main__":
    WORK.mkdir(parents=True, exist_ok=True)
    print("1. narration")
    lengths = make_audio()
    print(f"   total scene time {sum(lengths):.1f}s")
    rows = fetch_decisions()
    print(f"2. recording {len(rows)} decision rows from Lightning")
    raw = record(lengths, rows)
    print("3. building mp4")
    build(raw)
