---
name: demo-video
description: Use when Les wants to make a narrated demo or screencast video — a standup demo, feature walkthrough, or explainer — from terminal runs, web pages, a title card, and a talking-head narration take. Covers the beat sheet, capturing terminal clips (VHS) and scripted page scrolls (Playwright), splitting one continuous narration recording into paragraphs (whisper.cpp), and stitching a timed preview with a circle camera inset, crossfades, audio cleanup, loudness and music (ffmpeg).
---

# Demo video

Make a narrated demo video with scripts that give the same result each run. The human writes, reads and judges. The scripts capture, cut, time and mix.

Scripts live in `scripts/` next to this file. Below, `$SKILL` means this skill's folder (for example `~/.agents/skills/demo-video`). Run the scripts from the project folder.

## The pipeline

| Step | Tool | Output |
|---|---|---|
| 1. Beat sheet | `beats.md` (edit by hand) | Narration paragraphs and shot lists |
| 2. Terminal clips | `vhs tapes/<clip>.tape` | `captures/screen-*.mp4` |
| 3. Page scrolls | `node $SKILL/scripts/record-pages.mjs [--theme dark]` | `captures/*.mp4`, from `pages.json` |
| 4. Title or lead-out card | `node $SKILL/scripts/record-html.mjs assets/title-card.html captures/title-card.mp4 6` | an animated HTML card as video |
| 4b. Decorations | edit `assets/decor.html`, then `node $SKILL/scripts/record-decor.mjs` | `assets/decor/{ring,frame,tag}.png`: the camera ring, the talking-head frame, the name tag (see `pip.ring`, `talking_head`, a shot's `tag`) |
| 5. Edit list | `takes/takes.json` (edit by hand) | Shots, segments, cues, and every tuning value |
| 6. Cue check | `make check`; after a script edit `make sync`, then `make sync-write` | cues in step with `beats.md` |
| 7. Animatic | `make animatic` (`stitch.py --no-narration`) | a picture-only preview timed from word counts |
| 8. Narration take | `make prompter`, then the human records one continuous file (OBS) | `captures/<take>.mkv` |
| 9. Split the take | `make split TAKE="captures/<take>.mkv"` (`narration.py`) | `narration/map.json`, with a report |
| 10. Preview | `make preview` (`stitch.py`) | `out/preview-NN.mp4`, with a report; with a take, captions from the `beats.md` text: `out/preview-NN.srt`, `.vtt`, and a soft subtitle track in the `.mp4` (`captions.py`). Never burned in. Google Drive and Slack ignore the track: upload the `.srt` to Drive |

The project `Makefile` (from `init.sh`) wraps the Python scripts. `make help` lists the commands.

## Start a project

```bash
$SKILL/scripts/init.sh <project dir>   # folders, templates, local git (media ignored)
$SKILL/scripts/doctor.sh               # tools: ffmpeg, whisper-cli + model, node + playwright, vhs
```

If `doctor.sh` names a missing tool, give Les its install line. Do not install system tools without asking.

## Order of work: lock everything before the take

The narration is the most expensive step to redo: Les must record it again. So finish the steps in this order:

1. Write `beats.md`: the story, the narration paragraphs, and a shot list per beat.
2. Make every capture: terminal clips, page scrolls, title card, lead-out card, stills.
3. Check the narration against the captures. Every number, name and on-screen claim in the narration must match what the clip shows. A new terminal take changes the numbers on screen.
4. Build `takes.json`. Run `make check`, then `make animatic`. The animatic times each paragraph from its word count at `narration.wpm`. Check the picture order and the clip cuts, and fix each "picture longer than voice".
5. Only then does Les record the narration, reading from `make prompter`.

Expect many script edits. After each one, run `make sync` and read the plan, then `make sync-write`. It renumbers the cues, drops removed paragraphs, and adds a placeholder slate for a new paragraph in a picture beat. Replace each placeholder with real picture.

If the script or a capture changes after the take, `make check` names the paragraphs that changed. Ask Les if the change needs a new take.

## The beat sheet

The scripts read only two things from `beats.md`:
- A beat heading: `## <number>. <name>`.
- Narration: blocks of `>` lines. One `>` line is one teleprompter line. A blank `>` line ends a paragraph: a pause and a cut. Paragraph ids are `<beat>.<n>`.

Everything else is for people: direction, shot lists, timing notes. Each paragraph becomes one cue group in the edit list. Read [references/beats-format.md](references/beats-format.md) for the full format and for where to end a paragraph.

## Captures

- **Terminal (VHS):** `tapes/common.tape` sets the look and sources `env.sh` off camera, so the clip shows only the command. VHS cuts idle waits, so a 3-minute build becomes a short clip. Use `Wait@<timeout> /<prompt regex>/` to wait for the prompt. A tape runs the real command: if the command costs money or changes shared state, get Les's approval before rendering.
- **Web pages (Playwright):** In `pages.json`, each shot is a page and its steps: `hold`, or scroll `to` a Playwright selector, with an `offset` for where the target sits in the frame. Record both themes if the page has them. `{theme}` in the output name becomes `-dark`.
- **HTML cards:** Write a 1920×1080 page with CSS entrance animations. Use the product's own design tokens. `record-html.mjs` records it.

## The narration take (tell Les)

- Read from the teleprompter: `make prompter` opens `out/prompter.html`. Put the window near the camera. Space, the arrow keys, or a presentation clicker move to the next paragraph. Move on during the pause, so the key click falls in the part that is cut out. Each paragraph shows a pause countdown, then a bar that drains over its estimated reading time. The timers never advance by themselves. Back restarts the paragraph with its pause, for a re-read after a flub.
- Mixer gain: the loudest words near -10 to -6 dB on the OBS meter.
- Pause 2–3 s between paragraphs, and 4 s or more between beats.
- Loose wording is fine: the match is by shared words.
- After a flub: pause, then re-read the whole paragraph from its start. The last take wins.
- After the last word, stay still for 3 s before touching the mouse or keyboard.

## Reading the reports

`narration.py` prints, per paragraph: in, out, length, score and the words heard. `LOW` (score under 0.5) or `MISSING` means: check that paragraph. A low score is often only extra words that Les added. `(take N)` means that it found a re-read.

`stitch.py` prints, per cue group: voice length, fixed picture length, hold and total. "picture longer than voice" means: shorten or speed up that group's clips, or move a cut. Then a PIP that dims may show (see `dip_min`).

Check your own work before you ask Les to watch: extract frames at joins and fades (`ffmpeg -ss <t> -i <file> -frames:v 1`, with `hstack` to compare) and measure audio (`ebur128`, `volumedetect`). Each build gets a new number, because video players keep the old file open.

## The edit list and tuning values

`takes/takes.json` holds the shots and all tuning values: `timing`, `audio`, `narration`, `pip`, `music`. The scripts hold only defaults. Read [references/takes-json.md](references/takes-json.md) before you edit it.

## Pins

The project is a local git repository with no remote. Media folders are ignored. To pin a good cut, commit, tag it (`git tag preview-NN`), and copy the video to `out/pin-preview-NN.mp4`. Put the settings that matter in the commit message.

## Traps

Read [references/traps.md](references/traps.md) before you change `narration.py` or `stitch.py`, or when a cut, a level or a frame looks wrong. Each entry cost a round trip once.

## Copyright and credit

Music needs a licence that allows the use. Record the credit in `music.credit`, and show it on screen (a lead-out card) when the licence requires a credit.
