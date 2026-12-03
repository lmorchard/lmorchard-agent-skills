# beats.md format

`beats.md` is the script and the beat sheet. It is Markdown with a few rules on top. People read all of it. The scripts read only the beat headings and the narration. `scripts/beatsheet.py` is the only code that parses the file. If a rule here changes, change it there too.

## What the scripts read

| Markup | Meaning | Read by |
|---|---|---|
| `## <n>. <title>` | A beat. A time range in parentheses at the end, such as `(0:40 - 1:35)`, is dropped from the title | all |
| `> text` | A narration line. One `>` line is one line on the teleprompter | all |
| `>` (blank) | The end of a paragraph: you pause here, and the edit can cut here | all |
| `**word**`, `*word*` | Stress. The teleprompter shows it as emphasis | prompter |

- **Paragraph ids** are `<beat>.<n>`, counted in order inside each beat. `3.2` is the second paragraph of beat 3.
- **Quote marks** at the start or end of a line are dropped. They are optional.
- **Code ticks** (`` `make check` ``) are dropped. Write a command the way you will say it.
- **Em dashes:** put a space on each side (`word — word`). The captions break lines only at spaces.
- **Everything else is for people:** front matter, the beat bullets, shot lists, notes and `---` rules.

## Conventions for people

These are not parsed. Keep them, because they make the file a working document:

```markdown
---
title: "…"
target_duration: "4:30 - 4:45"
ceiling_duration: "6:00"
audience: "…"
speaker: "…"
---

## 3. The developer inner loop (1:35 - 2:45)

- **Visual:** terminal clips with the circle camera inset
- **Intent:** what the viewer must take away
- **Direction:** how to read it

### Shot list

| Beat time | Clip | Source in → out | What is on screen |
|---|---|---|---|

### Narration

> First paragraph, line one.
> Line two of the same paragraph.
>
> Second paragraph.
```

The shot list is the plan for people. `takes/takes.json` is the edit list that the scripts use. `cues.py check` shows each paragraph next to the picture it plays over, so you can compare the two.

## Where to end a paragraph

A blank `>` line does two jobs. It is a pause for the reader, and it is a cut in the edit. Choose paragraph ends for the edit, and use single line breaks for reading comfort.

- **In a picture beat** (screen with the camera inset), end a paragraph where the picture changes: a new clip, a scroll, or a held frame. The paragraph's cue group in `takes.json` holds that picture.
- **In a talking-head beat,** each paragraph end is a dissolve on your face. Use few of them: one to three per beat.
- **Very short paragraphs** (under about 8 words) are hard for the narration split to place. If you keep one, pause clearly before and after it.
- **One paragraph** is one idea, about 10 to 20 seconds spoken.

## After a script edit

Ids are positions, so adding or removing a paragraph renumbers the ones after it. Run `make sync` (a dry run), read the plan, then run `make sync-write`. See `scripts/cues.py` for the rules. `make check` confirms that the cues match.

If you edit the script after the narration take, `make check` names the paragraphs that changed. The take does not say the new words, and the captions show the new text. Decide with Les if the change needs a new take.

## Not built yet

Candidates, if the need comes back:

- Front matter that the scripts read, for example a check of the estimated length against `target_duration`.
- Inline stage directions inside the narration, such as `> [look at the screen]`, shown on the teleprompter but not matched against the take.
- Stable paragraph names, in place of positions, if `cues.py sync` matches badly.
