#!/usr/bin/env python3
"""Post-take audition page for narration/map.json.

    python3 audition.py [--project DIR] [--port 0] [--no-open] [--write-only]

Reads beats.md and narration/map.json and serves an interactive HTML review page
over HTTP so you can click-to-play each paragraph's cut [in..out] (or ±1 s context)
directly from the recording before running a full stitch.py render.
"""

import argparse
import html
import json
import subprocess
import sys
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import beatsheet


def build(root):
    beats_file = root / "beats.md"
    map_file = root / "narration/map.json"
    if not beats_file.exists():
        sys.exit(f"no beats.md in {root}")
    if not map_file.exists():
        sys.exit(f"no narration/map.json in {root}: run make split TAKE=... first")

    beats, paras = beatsheet.parse(beats_file)
    nmap = json.loads(map_file.read_text())
    p_map = nmap.get("paragraphs", {})
    old_script = nmap.get("script", {})
    rec = nmap.get("recording", "")
    unmatched = nmap.get("unmatched", [])
    titles = {b["beat"]: b["title"] for b in beats}

    total_voice = 0.0
    flagged_count = 0
    missing_count = 0
    cards = []
    cur_beat = None

    for p in paras:
        pid = p["id"]
        if p["beat"] != cur_beat:
            cur_beat = p["beat"]
            cards.append(
                f'<h2 class="beat-head">{cur_beat} &middot; {html.escape(titles.get(cur_beat, ""))}</h2>'
            )

        r = p_map.get(pid)
        changed = pid in old_script and old_script[pid] != p["text"]
        if r is None:
            missing_count += 1
            flagged_count += 1
            cards.append(
                f'<article class="card is-flagged is-missing" data-flagged="1">'
                f'<header class="card-head">'
                f'<span class="pid">{pid}</span>'
                f'<span class="badge bad">MISSING</span>'
                f"</header>"
                f'<div class="cols">'
                f'<div><div class="label">Script (beats.md)</div><p class="script">{html.escape(p["text"])}</p></div>'
                f'<div><div class="label">Heard</div><p class="heard dim">No words matched this paragraph.</p></div>'
                f"</div></article>"
            )
            continue

        t_in, t_out = float(r["in"]), float(r["out"])
        dur = max(0.0, t_out - t_in)
        total_voice += dur
        score = r.get("score", 0.0)
        cover = r.get("cover", 0.0)
        takes = r.get("takes", 1)
        dropped = r.get("dropped", [])
        added = r.get("added", [])
        low = min(score, cover) < 0.5
        flagged = low or takes > 1 or bool(dropped) or bool(added) or changed
        if flagged:
            flagged_count += 1

        badges = []
        if low:
            badges.append('<span class="badge bad">LOW</span>')
        if takes > 1:
            badges.append(f'<span class="badge warn">take {takes}</span>')
        if dropped:
            badges.append(f'<span class="badge bad">{len(dropped)} dropped</span>')
        if added:
            badges.append(f'<span class="badge warn">{len(added)} added</span>')
        if changed:
            badges.append('<span class="badge warn">script edited</span>')
        if not badges:
            badges.append('<span class="badge ok">OK</span>')

        notes = []
        for t in dropped:
            notes.append(
                f'<div class="note bad"><b>DROPPED:</b> {html.escape(t)}</div>'
            )
        for t in added:
            notes.append(f'<div class="note warn"><b>ADDED:</b> {html.escape(t)}</div>')

        cards.append(
            f'<article class="card{" is-flagged" if flagged else ""}" data-flagged="{"1" if flagged else "0"}" '
            f'data-id="{pid}" data-in="{t_in:.2f}" data-out="{t_out:.2f}">'
            f'<header class="card-head">'
            f'<div class="head-left">'
            f'<span class="pid">{pid}</span>'
            f'<span class="times">{t_in:.2f}s &rarr; {t_out:.2f}s ({dur:.1f}s)</span>'
            f'<span class="scores">score {score:.2f} &middot; cover {cover:.2f}</span>'
            f"{''.join(badges)}"
            f"</div>"
            f'<div class="actions">'
            f'<button class="btn play" data-pad="0" type="button">&#9654; Play cut</button>'
            f'<button class="btn play-ctx" data-pad="1.0" type="button">&plusmn;1s</button>'
            f"</div>"
            f"</header>"
            f'<div class="cols">'
            f'<div><div class="label">Script (beats.md)</div><p class="script">{html.escape(p["text"])}</p></div>'
            f'<div><div class="label">Heard ({takes} take{"s" if takes != 1 else ""})</div><p class="heard">{html.escape(r.get("heard", ""))}</p></div>'
            f"</div>"
            f"{''.join(notes)}"
            f"</article>"
        )

    unmatched_html = ""
    if unmatched:
        items = "".join(f"<li>{html.escape(u)}</li>" for u in unmatched)
        unmatched_html = (
            f'<section class="unmatched"><h3>Not placed ({len(unmatched)} phrases)</h3>'
            f"<ul>{items}</ul></section>"
        )

    summary = (
        f"<span><b>{html.escape(rec)}</b></span>"
        f"<span>{len(paras)} paragraphs</span>"
        f"<span>{total_voice / 60:.1f} min voice</span>"
        f"<span>{flagged_count} flagged</span>"
        f"<span>{missing_count} missing</span>"
    )
    return (
        PAGE.replace("{{SUMMARY}}", summary)
        .replace("{{CARDS}}", "\n".join(cards))
        .replace("{{UNMATCHED}}", unmatched_html)
    )


def slice_wav(recording, t_in, t_out, pad=0.0):
    s = max(0.0, t_in - pad)
    e = max(s + 0.05, t_out + pad)
    dur = min(120.0, e - s)
    res = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            f"{s:.3f}",
            "-t",
            f"{dur:.3f}",
            "-i",
            str(recording),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-f",
            "wav",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    return res.stdout


def make_handler(root):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/":
                body = build(root).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/clip":
                q = urllib.parse.parse_qs(parsed.query)
                try:
                    t_in = float(q["in"][0])
                    t_out = float(q["out"][0])
                    pad = max(0.0, min(5.0, float(q.get("pad", ["0"])[0])))
                except (KeyError, ValueError, IndexError):
                    self.send_error(400, "invalid in/out/pad parameters")
                    return

                nmap = json.loads((root / "narration/map.json").read_text())
                rec = Path(nmap["recording"])
                if not rec.is_absolute():
                    rec = root / rec
                if not rec.exists():
                    self.send_error(404, f"missing recording: {rec}")
                    return

                wav = slice_wav(rec, t_in, t_out, pad)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(wav)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(wav)
                return

            self.send_error(404)

        def log_message(self, fmt, *args):
            pass

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", default=".", help="project folder (default: cwd)")
    ap.add_argument(
        "--port", type=int, default=0, help="HTTP port (default: ephemeral)"
    )
    ap.add_argument("--no-open", action="store_true", help="do not open browser")
    ap.add_argument(
        "--write-only",
        action="store_true",
        help="write out/audition.html and exit without starting the server",
    )
    a = ap.parse_args()
    root = Path(a.project).resolve()

    html_doc = build(root)
    out = root / "out/audition.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html_doc)
    print(out)
    if a.write_only:
        return

    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(root))
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print(f"audition server: {url}  (Ctrl+C to stop)", flush=True)
    if not a.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Narration audition</title>
<style>
  :root {
    --bg: #13111b; --sheet: #1e1b29; --well: #110f18; --edge: #353147;
    --fg: #f8f8f2; --muted: #b9b5ce; --dim: #797593;
    --accent: #8be9fd; --warn: #ffb86c; --bad: #ff5555; --ok: #50fa7b;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.5 -apple-system, system-ui, sans-serif; }
  .topbar {
    position: sticky; top: 0; z-index: 10; background: rgba(19, 17, 27, 0.94);
    backdrop-filter: blur(8px); border-bottom: 1px solid var(--edge);
    padding: 12px 24px; display: flex; flex-wrap: wrap; align-items: center; gap: 16px; justify-content: space-between;
  }
  .summary { display: flex; flex-wrap: wrap; gap: 14px; font: 13px/1.3 ui-monospace, monospace; color: var(--muted); }
  .summary b { color: var(--accent); }
  .controls { display: flex; align-items: center; gap: 16px; font-size: 13px; color: var(--muted); }
  .controls label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
  .player-bar { display: flex; align-items: center; gap: 12px; }
  audio { height: 32px; width: 280px; }
  #now-playing { font: 12px/1 ui-monospace, monospace; color: var(--accent); min-width: 150px; }
  main { max-width: 1120px; margin: 0 auto; padding: 24px 20px 80px; }
  h2.beat-head {
    margin: 30px 0 12px; font: 600 13px/1 ui-monospace, monospace;
    letter-spacing: .08em; text-transform: uppercase; color: var(--accent);
    border-bottom: 1px solid var(--edge); padding-bottom: 8px;
  }
  .card {
    background: var(--sheet); border: 1px solid var(--edge); border-radius: 6px;
    padding: 14px 18px; margin-bottom: 12px;
  }
  .card.is-flagged { border-color: var(--warn); }
  .card.is-missing { border-color: var(--bad); }
  .card.playing { box-shadow: 0 0 0 2px var(--accent); }
  .card-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; }
  .head-left { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
  .pid { font: 700 15px/1 ui-monospace, monospace; color: var(--fg); }
  .times, .scores { font: 12.5px/1 ui-monospace, monospace; color: var(--muted); }
  .badge {
    font: 600 11px/1 ui-monospace, monospace; text-transform: uppercase; letter-spacing: .05em;
    padding: 4px 7px; border-radius: 3px; border: 1px solid currentColor;
  }
  .badge.ok { color: var(--ok); }
  .badge.warn { color: var(--warn); }
  .badge.bad { color: var(--bad); }
  .actions { display: flex; gap: 6px; }
  .btn {
    background: var(--well); color: var(--fg); border: 1px solid var(--edge); border-radius: 4px;
    padding: 6px 11px; font: 600 12.5px/1 ui-monospace, monospace; cursor: pointer;
  }
  .btn:hover { border-color: var(--accent); color: var(--accent); }
  .cols { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  @media (max-width: 780px) { .cols { grid-template-columns: 1fr; } }
  .label { font: 600 11px/1 ui-monospace, monospace; text-transform: uppercase; letter-spacing: .06em; color: var(--dim); margin-bottom: 4px; }
  .script, .heard { margin: 0; font-size: 14.5px; }
  .heard { color: var(--muted); }
  .dim { color: var(--dim); font-style: italic; }
  .note { margin-top: 8px; padding: 7px 10px; border-radius: 4px; background: var(--well); font: 12.5px/1.4 ui-monospace, monospace; }
  .note.bad { border-left: 3px solid var(--bad); color: #ffb3b3; }
  .note.warn { border-left: 3px solid var(--warn); color: #ffd9a8; }
  .unmatched { margin-top: 28px; padding: 14px 18px; background: var(--sheet); border: 1px solid var(--edge); border-radius: 6px; }
  .unmatched h3 { margin: 0 0 8px; font: 600 13px/1 ui-monospace, monospace; text-transform: uppercase; color: var(--warn); }
  .unmatched ul { margin: 0; padding-left: 20px; color: var(--muted); font: 13px/1.5 ui-monospace, monospace; }
  body.flagged-only .card[data-flagged="0"] { display: none; }
</style>
</head>
<body>
<div class="topbar">
  <div class="summary">{{SUMMARY}}</div>
  <div class="controls">
    <label><input id="only-flagged" type="checkbox"> Flagged only</label>
    <div class="player-bar">
      <span id="now-playing">ready</span>
      <audio id="player" controls preload="none"></audio>
    </div>
  </div>
</div>
<main>
  {{CARDS}}
  {{UNMATCHED}}
</main>
<script>
  const player = document.getElementById("player");
  const nowEl = document.getElementById("now-playing");
  const onlyFlagged = document.getElementById("only-flagged");
  let activeCard = null;

  onlyFlagged.addEventListener("change", () => {
    document.body.classList.toggle("flagged-only", onlyFlagged.checked);
  });

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-pad]");
    if (!btn) return;
    const card = btn.closest(".card");
    const pid = card.dataset.id;
    const tIn = card.dataset.in;
    const tOut = card.dataset.out;
    const pad = btn.dataset.pad;
    if (activeCard) activeCard.classList.remove("playing");
    activeCard = card;
    card.classList.add("playing");
    nowEl.textContent = `${pid} (${tIn} -> ${tOut}${pad !== "0" ? ` ±${pad}s` : ""})`;
    player.src = `/clip?in=${encodeURIComponent(tIn)}&out=${encodeURIComponent(tOut)}&pad=${encodeURIComponent(pad)}`;
    player.play().catch(() => {});
  });

  player.addEventListener("ended", () => {
    if (activeCard) activeCard.classList.remove("playing");
  });
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
