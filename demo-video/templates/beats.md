# Demo title: beat sheet

Target length: about N minutes. Lock this file, and every capture it names, before the narration take.

Format rules (narration.py reads them):
- Each beat is a heading `## <number>. <name>`.
- Each narration paragraph is one block of `>` lines. A blank `>` line ends a paragraph.
- Paragraph ids are `<beat>.<n>`: 2.3 is the third paragraph of beat 2.
- Everything else (direction, shot lists) is for people. narration.py ignores it.

## 1. The problem (talking head, full frame)

> First narration paragraph. One idea per paragraph, about 10 to 20 seconds spoken.
>
> Second paragraph.

## 2. The tool (screen, with camera inset)

Shot list:
| Paragraph | Clip | Source in–out | On screen |
|---|---|---|---|
| 2.1 | captures/screen-02a.mp4 | 0–8 | the command starts |

> Narration for 2.1.

## 3. Wrap-up (talking head, full frame)

> Closing paragraph. Thanks.
