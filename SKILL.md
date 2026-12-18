---
name: faceless-shorts
description: Make a finished faceless YouTube Short (vertical 1080x1920 MP4, 30-55 s) on any topic, for free - research the facts, write a hook-first script, pick a visual for every beat (big titles, count-up numbers, bar charts, A-vs-B cards, lists, timelines, quotes, your own images), then render it with a free neural voice, word-by-word captions, synthesized music and sound effects. No API keys, no credits, no video model, no stock footage. Use when the user asks for a Short, a faceless video, a "fact Short", a TikTok/Reel, or "make a video about X".
---

# Faceless Shorts

`SKILL` = the folder this file is in. The renderer is `SKILL/scripts/make_short.py`.
It needs Python 3.10+, `pip install edge-tts pillow numpy`, and FFmpeg on PATH (see README).

## Workflow (one Short)

1. **Topic.** If the user gave none, pitch 5 ideas as hook lines ("An octopus has three hearts, and one stops when it swims"). The best topics have a surprising, checkable fact in the first sentence.
2. **Research.** Check every fact with a web search before writing it. Drop anything you can't confirm, and write "about" or "around" for estimates. Never invent numbers.
3. **Script.** Follow `references/script_formula.md`: 7-10 beats, one or two short sentences each, 90-130 words in total (30-55 s at the default pace). Beat 1 is the hook: the most surprising fact, said in the first 2 seconds. The last beat is a one-line follow CTA.
4. **Visuals.** Give every beat a `show` block (types below). Change the visual type often, and never use the same type 3 beats in a row. Text on screen is 2-5 words: it repeats the key idea, not the whole sentence.
5. **Write** `<project>/story.json` (copy `SKILL/examples/octopus/story.json` as a start).
6. **Check the look first:** `python SKILL/scripts/make_short.py <project>/story.json --stills` writes one PNG per beat to `<project>/out/`. Look at them. Fix text that is too long, numbers that read wrong, or a beat whose visual doesn't match what is said.
7. **Render:** `python SKILL/scripts/make_short.py <project>/story.json` writes `<project>/out/<slug>.mp4`. A 45 s Short takes a few minutes on a laptop.
8. **Package:** give the user a title under 60 characters (curiosity + the key noun), a 2-line description with 3 hashtags including #shorts, and 10 tags.

## story.json

```json
{
  "slug": "octopus-three-hearts",
  "headline": "OCTOPUSES ARE WEIRD",
  "voice": "en-US-AndrewMultilingualNeural",
  "rate": "+8%",
  "accent": "#22d3ee",
  "music_volume": 1.0,
  "beats": [ {"say": "...", "show": {"type": "title", "text": "3 HEARTS\nONE STOPS"}} ]
}
```

| `show.type` | Fields | Use it for |
|---|---|---|
| `title` | `text` (use `\n` for 2-3 lines; the last line is drawn in the accent colour) | the hook, twists, the CTA |
| `number` | `value`, optional `prefix`, `suffix`, `decimals`, `label` | one striking number, counted up inside a ring |
| `bars` | `items`: `[["label", value], ...]` (up to 6), optional `unit` | comparisons and rankings |
| `vs` | `left`, `right`: `["label", "BIG VALUE", "small note"]` | A versus B |
| `list` | `items`: up to 6 short strings | steps, reasons, parts |
| `timeline` | `items`: `[["when", "what"], ...]` (up to 5) | history and sequences |
| `quote` | `text`, optional `by` | a real quote (check it word for word) |
| `image` | `src` (path relative to story.json), optional `caption` | your own photo or screenshot, with a slow zoom |
| `video` | `src` (a clip or a still image), optional `start` (s), `crop` [x, y, w, h], `speed`, `caption` | real footage: your screen recordings, renders, gameplay. The panel keeps the crop's shape |

Voices: any edge-tts voice (`python -m edge_tts --list-voices`). Good English narrators: `en-US-AndrewMultilingualNeural`, `en-US-BrianMultilingualNeural`, `en-GB-RyanNeural`, `en-US-AvaMultilingualNeural`.

A beat can also set its own `"headline"` to change the top banner, for example `"COMMENT \"WORD\""` on the CTA beat.
Finished voice lines are saved in `out/.voice/`, so re-running after a dropped request only voices what is missing.

## Rules
- Facts first: if a fact can't be confirmed, cut it. Shorts audiences correct mistakes in the comments.
- Only use images the user owns or that are licensed for reuse. Don't pull random images from the web.
- Keep it under 60 s. 30-55 s is the sweet spot.
- If edge-tts fails, the script retries 8 times. If it still fails, wait a few minutes and run it again: the free service drops requests now and then.
- Fonts: it uses Impact and Segoe UI Black / Arial Bold if they're installed. Put `heavy.ttf` and `bold.ttf` in `SKILL/fonts/` to use your own (for example Anton and Inter from Google Fonts, OFL licence).
