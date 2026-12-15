# takes/takes.json

The edit list and every tuning value. `stitch.py` and `narration.py` read it. Times are in seconds.

## Top level

| Key | Meaning |
|---|---|
| `fps`, `resolution` | Output frame rate and size, for example `60` and `[1920, 1080]` |
| `release` | `{name}`: the release file name, for `make final` (default: the project folder's name) |
| `theme` | `light` or `dark`. `{theme}` in a source path becomes `""` or `-dark`. `--theme` overrides it |
| `timing` | Picture timing (below) |
| `audio` | Voice cleanup and loudness (below) |
| `narration` | Narration split tuning (below) |
| `pip` | Camera inset (below) |
| `talking_head` | `{frame, box, overlay?}`: talking-head beats show the camera inside `box` `[x, y, w, h]` of the `frame` image or looping video (`assets/decor/frame.png`). Leave it out for full frame (or to use `backdrop`) |
| `backdrop` | `{file, box, frame?}`: optional background image or looping video placed behind every non-`title` shot, with content framed in `box` `[x, y, w, h]` and an optional transparent PNG `frame` overlaid on top. Synced to the output timeline clock so looping video backgrounds continue smoothly across cuts and crossfades. A shot can set `"backdrop": true/false` to override |
| `music` | Music bed (below). Leave it out for no music |
| `shots` | The video, in order |

## Shots

A shot is one beat: `{beat_id, slot_type, segments, fade_in?, fade_out?, crossfade?, tag?, backdrop?, pip_corner?}`.
- `fade_in` / `fade_out`: fade from or to black, picture and sound. A `fade_out` starts `timing.end_live` after the shot's last word, on a frozen last frame.
- `crossfade`: a dissolve with blended sound at each paragraph join. Use 0.3 on talking-head beats and PIP beats.
- `tag`: `{image, start: 1.0, duration: 5.0, fade: 0.4, slide: 60}`. A full-frame transparent image (the name tag, `assets/decor/tag.png`) that slides in from the left on the shot's first group, `start` seconds in.

## Segments

A segment with `"cue": "<paragraph id>"` starts a group. The group runs to the next cue. With a narration map, the group plays that paragraph, and its `stretch` segment grows or shrinks so that the picture lasts as long as the voice. Without a map, a stretch segment lasts its `duration`.

| Segment | Meaning |
|---|---|
| `{source, in, out, speed?}` | A clip cut. `speed` 2 plays it twice as fast |
| `{source, freeze_at, stretch: true}` | One frame held. The usual stretch segment |
| `{image}` | A still image |
| `{talking_head: true, stretch: true}` | The narration camera, full frame. It stays live for the voice, then freezes |
| `{placeholder}` | A plain slate, for a missing capture |

Group hold = max(`min_hold`, voice + `tail` − fixed picture length). With no take for the paragraph, voice is the word-count estimate at `narration.wpm`.

Cue ids must match the paragraph ids of `beats.md`. `cues.py sync` keeps them in step after a script edit and records the script at that point in `takes/script.lock.json`. Commit the lock with `takes.json`.

## timing

| Key | Default | Meaning |
|---|---|---|
| `tail` | 0.6 | Breath after each paragraph |
| `end_live` | 0.2 | Live video after the last word of a shot that fades out. Then the frame freezes |
| `min_hold` | 0.5 | Shortest stretch segment |
| `slate` | `0x1e1e2e` | Letterbox and placeholder color |

## audio

| Key | Default | Meaning |
|---|---|---|
| `loudness` | -14 | Target loudness, LUFS. YouTube plays at -14 |
| `denoise` | high-pass 80 Hz, `afftdn nr=6`, `agate` | ffmpeg filters before the compressor. `""` turns it off |
| `compress` | `acompressor` 3:1 at -30 dB | ffmpeg filter before the gain. `""` turns it off |

The chain is: denoise → compress → one fixed gain to `loudness` → limiter at -1.5 dBFS. `--no-loudnorm` skips the whole chain.

## narration

| Key | Default | Meaning |
|---|---|---|
| `whisper_model` | `$WHISPER_MODEL` or `~/.cache/whisper.cpp/ggml-base.en.bin` | whisper.cpp model |
| `unit_gap` | 0.35 | A pause this long ends a phrase |
| `restart_gap` | 0.8 | A re-read must start after a pause this long |
| `junk_bias` | 0.3 | A phrase must share more than this share of words with a paragraph |
| `skip_penalty` | 1.0 | Cost of a paragraph that was not read |
| `quiet_db` | 12 | A 50 ms window this close to the noise floor is quiet |
| `min_pause` | 0.35 | A quiet run this long is a pause |
| `speech_db` | 15 | Sound level over the floor, for the first and last word search |
| `speech_peak_db` | 24 | A run of sound that peaks this far over the floor is speech |
| `wpm` | 160 | Speaking rate, for the voice estimate in `cues.py check` and in the animatic. Measure it from a take: words ÷ voice minutes |
| `pause`, `beat_pause` | 2.5, 4.0 | Teleprompter countdowns: the pause between paragraphs, and between beats |
| `elide` | `["um", "uh"]` | Fillers to detect and cut via optional CTC forced alignment (`align.py`) |
| `ctc_model` | `~/.cache/demo-video/sherpa-onnx-nemo-ctc-en-conformer-small` | Optional CTC model directory for forced word alignment |

## pip

| Key | Default | Meaning |
|---|---|---|
| `crop` | `[840, 840, 440, 240]` | `[w, h, x, y]` in camera pixels: head and shoulders |
| `size`, `margin` | 360, 40 | Inset diameter and distance from the corner, output pixels |
| `corner` | `br` | Corner for the inset: `br`, `bl`, `tr`, `tl`. Override per shot or cue segment with `pip_corner` |
| `fade` | 0.4 | Fade time |
| `dip_min` | 2.0 | Dim to `hold_opacity` only if the picture runs this long past the voice. Shorter gaps stay live and crossfade |
| `ring`, `ring_pad` | none, 0 | An image under the circle (`assets/decor/ring.png`, a square `size + 2 * ring_pad` wide). It fades with the camera. Use `ring_pad` 24 with the template |

## music

| Key | Meaning |
|---|---|
| `file` | The track, in the project |
| `credit` | The credit line. Show it on screen if the licence requires it |
| `level_db` | Gain on the track. -16 on a -18 LUFS track sat well under the voice |
| `duck_db`, `duck_ramp` | Drop during each paragraph, and its ramp. 0 = off |
| `fade_in`, `fade_out` | Fades at the start and end of the video |
