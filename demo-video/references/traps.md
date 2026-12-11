# Traps

Each entry cost a round trip on the first video (December 2026 standup demo). The fixes are in the scripts. Do not undo them.

## Process

- **Narration before the captures were final.** Les recorded narration that did not match later captures, and had to record again. Lock the script and every capture first (SKILL.md, "Order of work").
- **A command that only fails on camera.** Rehearse each terminal command once before you write its tape. Then the tape renders the second run.
- **Two runs that share a resource.** A tape runs the real command. If another run uses the same resource (a port, a slot, a lock), the two runs collide.
- **Tools that go quiet under an agent.** Some tools (Firefox's `mach`) check the `CLAUDECODE` env var and print less. Unset it in `env.sh`.
- **A stale video in the player.** VLC and QuickTime keep the old file open after a rebuild. That is why each build gets a new number.
- **"Still quiet" while the file measures right.** Check the player's own volume and the output device before you change the mix.
- **Finishing parts planned, then forgotten.** The decorations and captions were agreed early but built only after a cut was called final: three more rounds. Decide them on day 1 (SKILL.md, "Decide on day 1"). The templates turn them on.
- **A script edit after the take passes the split.** A sentence was removed from `beats.md` after the take, then the split ran. `map.json` recorded the edited script, and the score stayed 1.00 with an extra sentence in the take. The score measured heard words in the script only, and the alignment left the extra sentence unplaced, so it was not in the heard text. The report now reads every word inside each cut and prints `ADDED` and `DROPPED` sentences.
- **Old script copies in a project.** A project kept its own `narration.py` and `stitch.py` from before the skill. They differed from the skill's scripts, and a card was recorded with the project's copy. Run every script from `$SKILL/scripts` (the Makefile does). Delete project copies.

## Narration split

- **whisper on the whole file drifts.** Word times ran 1–5 s late on the first takes. On the 2026-12-02 take they ran 7 s *early* at one paragraph, and the pass dropped a whole sentence ("Quality varies… that adds up"), so a cut fell mid-paragraph. Fix in `transcribe()`: cut the audio into runs of speech at measured pauses (0.8 s or more) and run whisper on each run alone. Word times then stay inside their run. Check: a paragraph's `heard` text must contain every sentence you read.
- **Snap cuts to measured pauses, never to word times.** With per-run times, use the nearest pause: the last one before the first word, the first one after the last word. The longest nearby pause (the old rule for late times) pulled in a sigh before 4.3 and 3 s of silence after it.
- **The restart test must use the first sentence only.** A paragraph's "opening" was its first 8 words, which ran into its second sentence. Once real pauses showed up between sentences, a second sentence after a pause ("The agent talks…", "Thanks for watching") read as a re-read and cut off the first.
- **Peak-based silence detection misses room tone.** ffmpeg `silencedetect` judges peaks. Use RMS in 50 ms windows: floor = 10th percentile, quiet = floor + `quiet_db`.
- **Clicks split pauses.** A mouse click or OBS mute splits a pause into short parts. Merge in two passes: gaps under 0.3 s, then blips under 0.6 s between pauses of 1 s or more.
- **The first and last paragraphs have no neighbour.** The first included 2.3 s of silence. The last included trackball noise, then a fix cut "Thanks" short. Search for speech runs, bridge dips of 0.1 s or less inside a word, and ignore runs under 0.2 s (clicks).
- **The teleprompter key press reads as the first word.** Space at the start of the take made a short burst of sound, and 1.1 started 1.7 s early (a long pause after the title). Speech holds its level for 3 windows in a row (0.15 s) at speech peak; a key press has single, separate spikes.
- **A re-read with no gap.** whisper can show no pause before a re-read. Compare each phrase with the first take's opening too: a near-exact repeat (≥ 0.8) counts as a restart.
- **`snap_out` without an upper bound swallows the next paragraph.** If the gap between two paragraphs has no measured 0.35 s silence, `snap_out` skips past the next paragraph to the pause after it. Clamp `snap_out` to `<= next_start`.

## Video

- **Playwright clips start on a white frame.** The video starts with the blank page, before `goto`. On a dark page it flashes at the cut. `record-pages.mjs` cuts off the time before the page loaded. For an older clip, start its segment at `"in": 0.05`.
- **Playwright records at CSS size.** A 1280 viewport in a 1920 video leaves a grey border. Use a full-size viewport and CSS zoom.
- **A one-frame blink at every join.** ffmpeg image inputs loop at 25 fps and end early. Set `-framerate`, run the mask and the held frame 0.5 s past the end, and use `eof_action=repeat`.
- **A frozen face at the end.** A long freeze shows whatever expression the speaker had. The final fade starts `end_live` after the last word.
- **The PIP dims and rises between every paragraph.** Les found this distracting. Stay live and crossfade for short gaps. Dim only for holds of `dip_min` or more.
- **PIP opacity under 100% read badly.** Les asked for 90%, then went back to 100%.
- **VHS ignores `Set FontSize` after `Source common.tape`.** Put `Set FontSize` at the top of each `.tape` file (before `Source`), not inside `common.tape`.

## Audio

- **Home recordings are quiet.** They come in around -28 to -35 LUFS, and online video sits near -14 LUFS. The audio chain always normalizes.
- **`loudnorm` ramps up.** If the gain is large, `loudnorm` falls back to dynamic mode, which starts quiet and gets loud over the first seconds. Use one fixed gain plus `alimiter`.
- **Denoise after compression raises the noise.** Denoise first.
- **`afftdn nr=12` sounds watery under the voice.** `nr=6` plus a gentle `agate` (range -12 dB) did not.
- **Music masks speech.** Even 10 dB under the voice, music masked it. A sidechain-compressor duck was too weak. Les preferred no ducking, with subtle music (`level_db` -16 on a -18 LUFS track). Ducking from the paragraph spans (`duck_db`) works if you need it.
- **More mixer gain is better than more digital gain.** Raising the mic gain gave 5 dB more distance between speech and room noise.
- **"Flutter" in the voice that the raw take also has.** Unresolved. The audio chain did not cause it, and lighter denoise settings did not help. It is not an OBS filter: the scene collection had no filters on the mic. Suspects: the take was AAC at 160 kbps and quiet (peak -14 dBFS), so the cleanup raised codec artifacts by about 16 dB; or processing in the mixer or macOS. For the next take, record PCM audio with more mixer gain, and compare. `make mic-check` warns about both.
