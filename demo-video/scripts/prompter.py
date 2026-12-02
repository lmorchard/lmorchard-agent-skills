#!/usr/bin/env python3
"""A teleprompter page for the narration take, made from beats.md.

    python3 prompter.py [--project DIR] [--out out/prompter.html]

Open the page in a browser window next to OBS. It shows only the narration: your
own line breaks, a pause mark at each paragraph end, a beat break between beats,
and "on camera" on talking-head beats. The current paragraph is bright and sits
near the top of the window, close to the camera.

Timers pace the read but never move on by themselves. When you move to a paragraph,
its pause mark counts down (pause, or long pause before a new beat), then a bar under
the paragraph drains over its estimated reading time (words at narration.wpm). Past
the estimate it shows "+Ns". A corner clock shows time so far against the estimate.
The first press starts a 3 s "ready" countdown on the first paragraph.

Keys: Space, Right, Down, PageDown, j = next paragraph. Left, Up, PageUp, k = restart
this paragraph with its pause (after a flub), or, during a pause, go back one.
+ and - = text size. Home = reset to the start. f = full screen. Click = jump there.
A presentation clicker sends PageDown and PageUp, so it works too.
Move to the next paragraph during the pause: a key click there is cut out with it.

**bold** and *italic* in a narration line show as emphasis (for stress).
"""

import argparse
import html
import json
import re
from pathlib import Path

import beatsheet
import cues

PAUSE = 2.5  # seconds between paragraphs; takes.json "narration": {"pause": ...}
BEAT_PAUSE = 4.0  # seconds between beats; "narration": {"beat_pause": ...}
LEAD_IN = 3.0  # before the first word, and stillness after the last


def inline(text):
    t = html.escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    return re.sub(r"\*(.+?)\*", r"<em>\1</em>", t)


def build(root):
    beats, paras = beatsheet.parse(root / "beats.md")
    camera, narr = set(), {}
    takes_file = root / "takes/takes.json"
    if takes_file.exists():
        takes = json.loads(takes_file.read_text())
        narr = takes.get("narration", {})
        for shot in takes.get("shots", []):
            if shot.get("slot_type") == "talking_head_full":
                camera.add(beatsheet.beat_of_shot(shot))
    rate = narr.get("wpm", cues.WPM)
    pause, beat_pause = narr.get("pause", PAUSE), narr.get("beat_pause", BEAT_PAUSE)
    titles = {b["beat"]: b["title"] for b in beats}
    body, beat = [], None
    for p in paras:
        # Each paragraph has one pause mark before it; its countdown runs before you read.
        if beat is None:
            body.append(f'<div class="mark beat-end" data-wait="{LEAD_IN}">ready</div>')
        elif p["beat"] != beat:
            body.append(
                f'<div class="mark beat-end" data-wait="{beat_pause}">long pause</div>'
            )
        else:
            body.append(f'<div class="mark" data-wait="{pause}">pause</div>')
        if p["beat"] != beat:
            beat = p["beat"]
            tag = '<span class="cam">on camera</span>' if beat in camera else ""
            body.append(f"<h2>{beat} · {html.escape(titles.get(beat, ''))}{tag}</h2>")
        lines = "".join(f"<span>{inline(line)}</span>" for line in p["lines"])
        sec = cues.estimate(p["text"], rate)
        body.append(
            f'<p class="para" data-id="{p["id"]}" data-sec="{sec:.1f}"><b>{p["id"]}</b>'
            f'{lines}<i class="timer"><i class="fill"></i><em class="left"></em></i></p>'
        )
    body.append(
        f'<div class="mark beat-end final" data-wait="{LEAD_IN}">stay still for 3 seconds</div>'
    )
    return PAGE.replace("{{BODY}}", "\n".join(body))


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Narration prompter</title>
<style>
  :root { --size: 44px; --bg: #0d0d0f; --fg: #f2efe6; --dim: #6b6a66; --accent: #ffb454; --over: #c9826b; }
  html, body { margin: 0; background: var(--bg); color: var(--fg); }
  body { font: 500 var(--size)/1.45 -apple-system, "Helvetica Neue", sans-serif; }
  body.idle { cursor: none; }
  main { width: min(86vw, 30em); margin: 0 auto; padding: 25vh 0 80vh; }
  h2 { font-size: 0.42em; font-weight: 600; color: var(--dim); letter-spacing: 0.08em;
       text-transform: uppercase; margin: 1.2em 0 0.6em; }
  .cam { color: var(--accent); margin-left: 1em; }
  .para { position: relative; margin: 0; opacity: 0.28; transition: opacity 0.25s; cursor: pointer; }
  .para.now { opacity: 1; }
  .para span { display: block; }
  .para b { position: absolute; right: 100%; margin-right: 0.8em; top: 0.35em;
            font-size: 0.36em; font-weight: 500; color: var(--dim); }
  .para.now b { color: var(--accent); }
  .mark { font-size: 0.36em; color: var(--dim); margin: 0.9em 0; letter-spacing: 0.3em; }
  .mark::before { content: "· · ·  "; }
  .beat-end { color: var(--accent); margin: 1.4em 0 2em; }
  strong { color: var(--accent); font-weight: 700; }
  .para.wait { opacity: 0.6; }
  .timer { display: none; position: relative; height: 4px; margin-top: 0.35em;
           background: #26252a; border-radius: 2px; }
  .para.now .timer { display: block; }
  .fill { position: absolute; inset: 0 auto 0 0; width: 100%; background: var(--accent);
          border-radius: 2px; opacity: 0.7; }
  .left { position: absolute; right: 0; top: 10px; font: 600 0.45em/1 ui-monospace, monospace;
          color: var(--dim); font-style: normal; }
  .para.over .fill { background: var(--over); width: 100% !important; opacity: 0.5; }
  .para.over .left { color: var(--over); }
  .mark.counting { color: var(--fg); font-size: 0.5em; letter-spacing: 0.15em; }
  #clock { position: fixed; top: 12px; right: 16px; font: 500 15px/1 ui-monospace, monospace;
           color: var(--dim); }
  @media (max-width: 700px) { .para b { position: static; display: block; margin: 0; } }
</style>
</head>
<body>
<div id="clock"></div>
<main>
{{BODY}}
</main>
<script>
  // Timers pace the read; they never move to the next paragraph.
  const paras = [...document.querySelectorAll(".para")];
  // marks[k] is the pause before paras[k]; the last mark is the stillness at the end.
  const marks = [...document.querySelectorAll(".mark[data-wait]")];
  const label = marks.map((m) => m.textContent);
  const clock = document.getElementById("clock");
  const total = marks.reduce((t, m) => t + +m.dataset.wait, 0) + paras.reduce((t, p) => t + +p.dataset.sec, 0);
  const store = {
    get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch {} },
  };
  let i = Math.min(Number(store.get("prompter.i", 0)) || 0, paras.length - 1);
  let size = Number(store.get("prompter.size", 44)) || 44;
  let phase = "idle", t0 = 0, start = 0; // phase: idle, wait, speak, end
  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

  function show(smooth = true) {
    paras.forEach((p, k) => p.classList.toggle("now", k === i && phase !== "end"));
    const el = phase === "end" ? marks[marks.length - 1] : paras[i];
    const top = el.getBoundingClientRect().top + scrollY - innerHeight * 0.22;
    scrollTo({ top, behavior: smooth ? "smooth" : "instant" });
    store.set("prompter.i", i);
  }
  function begin(k) {
    const now = performance.now();
    if (!start) start = now;
    i = k; phase = "wait"; t0 = now; show();
  }
  function tick(now) {
    marks.forEach((m, k) => { m.classList.remove("counting"); m.textContent = label[k]; });
    paras.forEach((p) => p.classList.remove("wait", "over"));
    const p = paras[i];
    const fill = p.querySelector(".fill"), left = p.querySelector(".left");
    const el = (now - t0) / 1000;
    fill.style.width = "100%";
    left.textContent = `${p.dataset.sec}s`;
    if (phase === "wait" || phase === "end") {
      const k = phase === "end" ? marks.length - 1 : i;
      const rest = +marks[k].dataset.wait - el;
      marks[k].classList.add("counting");
      marks[k].textContent = `${label[k]}  ${Math.max(0, rest).toFixed(1)}`;
      if (phase === "wait") p.classList.add("wait");
      if (phase === "wait" && rest <= 0) { phase = "speak"; t0 = now; }
    } else if (phase === "speak") {
      const rest = +p.dataset.sec - el;
      fill.style.width = `${Math.max(0, rest / p.dataset.sec) * 100}%`;
      left.textContent = rest >= 0 ? `${Math.ceil(rest)}s` : `+${Math.floor(-rest)}s`;
      p.classList.toggle("over", rest < 0);
    } else {
      marks[i].textContent = `${label[i]}  (press Space to start)`;
    }
    clock.textContent = `${fmt(start ? (now - start) / 1000 : 0)} / ~${fmt(total)}`;
    requestAnimationFrame(tick);
  }
  function resize(d) {
    size = Math.max(20, Math.min(96, size + d));
    document.documentElement.style.setProperty("--size", size + "px");
    store.set("prompter.size", size);
    show(false);
  }
  addEventListener("keydown", (e) => {
    const k = e.key;
    if ([" ", "ArrowRight", "ArrowDown", "PageDown", "j", "Enter"].includes(k)) {
      if (phase === "idle") begin(i);
      else if (phase === "end") return;
      else if (i < paras.length - 1) begin(i + 1);
      else { phase = "end"; t0 = performance.now(); show(); }
    } else if (["ArrowLeft", "ArrowUp", "PageUp", "k", "Backspace"].includes(k)) {
      // Back restarts this paragraph with its pause (after a flub, re-read it whole).
      // During a pause, it goes back one paragraph.
      begin(phase === "wait" ? Math.max(i - 1, 0) : i);
    } else if (k === "Home") { phase = "idle"; start = 0; i = 0; show(); }
    else if (k === "+" || k === "=") resize(4);
    else if (k === "-") resize(-4);
    else if (k === "f") document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    else return;
    e.preventDefault();
  });
  paras.forEach((p, k) => p.addEventListener("click", () => begin(k)));
  let idle;
  addEventListener("mousemove", () => {
    document.body.classList.remove("idle");
    clearTimeout(idle);
    idle = setTimeout(() => document.body.classList.add("idle"), 2000);
  });
  addEventListener("resize", () => show(false));
  resize(0);
  requestAnimationFrame(tick);
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", default=".")
    ap.add_argument("--out", default="out/prompter.html")
    a = ap.parse_args()
    root = Path(a.project).resolve()
    out = root / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(root))
    print(out)


if __name__ == "__main__":
    main()
