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
| 7b. Scratch TTS | `make scratch` (`scratch.py` + `stitch.py --scratch`) | optional macOS `say` stand-in narration + `assets/scratch-head.png` |
| 8. Narration take | `make mic-check TAKE=…` on a 10 s test, then `make prompter`, then the human records one continuous file (OBS) | `captures/<take>.mkv` |
| 9. Split the take | `make split TAKE="captures/<take>.mkv"` (`narration.py`) | `narration/map.json`, with a report (and optional CTC word timing + filler `cuts` via `align.py`) |
| 9b. Audition cuts | `make audition` (`audition.py`) | local browser page to play `[in..out]` or `±1s` per paragraph before rendering |
| 10. Preview | `make preview` (`stitch.py`) | `out/preview-NN.mp4`, with a report; with a take, captions from the `beats.md` text: `out/preview-NN.srt`, `.vtt`, and a soft subtitle track in the `.mp4` (`captions.py`). Never burned in. Google Drive and Slack ignore the track: upload the `.srt` to Drive |

The project `Makefile` (from `init.sh`) wraps the Python scripts. `make help` lists the commands.

## Start a project

```bash
$SKILL/scripts/init.sh <project dir>   # folders, templates, local git (media ignored)
$SKILL/scripts/doctor.sh               # tools: ffmpeg, whisper-cli + model, node + playwright, vhs
```

If `doctor.sh` names a missing tool, give Les its install line. Do not install system tools without asking.

## Decide on day 1

The templates turn on every finishing part, so the first preview already looks like the last. Agree each item with Les on day 1, and remove the ones he does not want. A finishing part added after a "final" cut costs a new round each time.

- [ ] **Theme and design tokens:** dark or light, and the product's colors. Put them in `assets/theme.css` (shared by `title-card.html`, `outro-card.html` and `decor.html`).
- [ ] **Decorations:** the camera ring (`pip.ring`), the frame around the talking head (`talking_head`) or continuous `backdrop` behind framed shots, and the name tag in the first talking-head beat (the shot's `tag`). Edit the tag text in `assets/decor.html`, then run `record-decor.mjs`.
- [ ] **Title and outro cards:** the text, the presenter's name, and the music credit on the outro card if the licence requires it.
- [ ] **Music:** the track, its licence, and `music.credit`.
- [ ] **Captions:** on by default (a soft track and `.srt`/`.vtt` files). Where will people watch it? Google Drive and Slack need the `.srt` upload.
- [ ] **Release name:** `release.name` in `takes.json`, for example `lorchard-eval-rig-demo`. `make final` adds `-v1`, `-v2`.

## Order of work: lock everything before the take

The narration is the most expensive step to redo: Les must record it again. So finish the steps in this order:

1. Write `beats.md`: the story, the narration paragraphs, and a shot list per beat.
2. Make every capture: terminal clips, page scrolls, title card, outro card, stills, and the decorations (`record-decor.mjs`).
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

- Before the take, record 10 s in OBS (3 s of silence, then a few sentences), and run `make mic-check TAKE="captures/<file>.mkv"`. It reports the peak, the speech level and the noise floor, the audio format, and the audio filters on each OBS source. Then it plays the recording raw. Fix each warning before the take: the audio chain cannot fix them after.
- Read from the teleprompter: `make prompter` opens `out/prompter.html`. Put the window near the camera. Space, the arrow keys, or a presentation clicker move to the next paragraph. Move on during the pause, so the key click falls in the part that is cut out. Each paragraph shows a pause countdown, then a bar that drains over its estimated reading time. The timers never advance by themselves. Back restarts the paragraph with its pause, for a re-read after a flub.
- Mixer gain: the loudest words near -10 to -6 dB on the OBS meter.
- Pause 2–3 s between paragraphs, and 4 s or more between beats.
- Loose wording is fine: the match is by shared words.
- After a flub: pause, then re-read the whole paragraph from its start. The last take wins.
- After the last word, stay still for 3 s before touching the mouse or keyboard.
- The captions show the `beats.md` text, not the words heard. If you change a sentence's meaning while you read, tell the editor.
- After the take, edit `beats.md` only on purpose. Each edit makes the captions differ from the take.

## Reading the reports

`narration.py` prints, per paragraph: in, out, length, two scores and the words heard. `score` is the part of the heard words that is in the script. `cover` is the part of the script that was heard. `LOW` (either score under 0.5) or `MISSING` means: check that paragraph. A low score is often only extra words that Les added. `(take N)` means that it found a re-read.

Under a paragraph, `DROPPED` names a script sentence that is not in the cut: a bad cut or a skipped line. `ADDED` names a sentence in the cut that is not in the script: an ad-lib, or a script edit after the take. Each one needs a decision: fix the cut, change the script, or accept it. Short sentences (under 4 content words) are not checked, because whisper mishears them.

Run `make audition` right after `make split` to click-to-play each paragraph's cut `[in..out]` (or `±1s` context) against `beats.md` and `heard` text before rendering a full preview.

`stitch.py` prints, per cue group: voice length, fixed picture length, hold and total. "picture longer than voice" means: shorten or speed up that group's clips, or move a cut. Then a PIP that dims may show (see `dip_min`).

Check your own work before you ask Les to watch: extract frames at joins and fades (`ffmpeg -ss <t> -i <file> -frames:v 1`, with `hstack` to compare) and measure audio (`ebur128`, `volumedetect`). Measure the mean brightness of the frames on each side of every cut (`signalstats`): a jump to near-white is a blank first frame. Measure the take's level in 50 ms windows around the first word: a short spike before speech is a key press, not a word. Each build gets a new number, because video players keep the old file open.

## The edit list and tuning values

`takes/takes.json` holds the shots and all tuning values: `timing`, `audio`, `narration`, `pip`, `music`. The scripts hold only defaults. Read [references/takes-json.md](references/takes-json.md) before you edit it.

## Pins and releases

The project is a local git repository with no remote. Media folders are ignored. To pin a good cut, commit, tag it (`git tag preview-NN`), and copy the video to `out/pin-preview-NN.mp4`. Put the settings that matter in the commit message.

To release a cut, commit, then run `make final PREVIEW=NN`. It copies `out/preview-NN.mp4`, `.srt` and `.vtt` to `release/<name>-vN.*` and tags the commit `<name>-vN`. It refuses if a tracked file has changes. The `.srt` goes with the video wherever the video goes.

## Traps

Read [references/traps.md](references/traps.md) before you change `narration.py` or `stitch.py`, or when a cut, a level or a frame looks wrong. Each entry cost a round trip once.

`narration.py` has a regression test: `python3 $SKILL/tests/test_narration.py`. It runs a synthetic take with the known traps (a key press, a re-read, a pause between sentences, an ad-lib). Run it after each change to `narration.py`. After a take that Les accepts, save it as a fixture in the project: `python3 $SKILL/tests/test_narration.py --save tests/split-<date>.json --project . "captures/<take>.mkv"`. Then `make test-split` runs the skill's take and the project's fixtures. A real fixture holds the script and a transcript: keep it in the project, never in the skill's public repository.

## Copyright and credit

Music needs a licence that allows the use. Record the credit in `music.credit`, and show it on screen (a lead-out card) when the licence requires a credit.
