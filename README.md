# Faceless Shorts: a free Claude Code skill

Type **"make a Short about why octopuses have three hearts"** and Claude Code researches the facts, writes a hook-first script, picks a visual for every beat and renders a finished vertical MP4, with:

- a natural neural voice (Microsoft Edge voices via `edge-tts`, free)
- word-by-word captions synced to the voice
- animated titles, count-up numbers, bar charts, A-vs-B cards, lists, timelines and quotes
- music and sound effects synthesized in code, so there's nothing to license

**No API keys, no credits, no video model, no stock footage.** Everything runs on your own computer.

![Six frames from the example Short](docs/preview.jpg)

Example output: [`examples/octopus/octopus-three-hearts.mp4`](examples/octopus/octopus-three-hearts.mp4) (36 s, rendered on a laptop with no GPU).

Made for the AI Wired YouTube channel. The tutorial video is on the channel.

## Install (5 minutes)

1. Install **Python 3.10+** and **FFmpeg**:
   - Windows: `winget install Python.Python.3.12` and `winget install Gyan.FFmpeg`
   - macOS: `brew install python ffmpeg`
   - Linux: `sudo apt install python3-pip ffmpeg`
2. Install the Python packages:
   ```
   pip install edge-tts pillow numpy
   ```
3. Copy this folder into your Claude Code skills folder as `faceless-shorts`:
   - Windows: `%USERPROFILE%\.claude\skills\faceless-shorts`
   - macOS / Linux: `~/.claude/skills/faceless-shorts`

   With git: `git clone https://github.com/CodeAndroid1590/claude-faceless-shorts ~/.claude/skills/faceless-shorts`
4. Start Claude Code and ask: **"Make a faceless Short about [any topic]."**

It also works without Claude: write a `story.json` yourself (see `examples/octopus/story.json`) and run

```
python scripts/make_short.py examples/octopus/story.json --stills   # one picture per beat, quick check
python scripts/make_short.py examples/octopus/story.json            # the finished MP4 in examples/octopus/out/
```

It works with any agent that reads skills or follows instructions (Claude Code, OpenCode, Codex, Gemini CLI): point it at `SKILL.md`.

## What's in here

| Path | What it is |
|---|---|
| `SKILL.md` | The instructions Claude follows: research, script, visuals, render, title |
| `scripts/make_short.py` | The renderer: voice, captions, visuals, music, SFX, encode |
| `references/script_formula.md` | The hook-first 9-beat script formula |
| `examples/octopus/story.json` | A complete example Short |

## Tips

- Run `--stills` first and look at every beat before the full render.
- Use your own photos or screenshots with the `image` visual. Only use images you have the rights to.
- Change `accent` for your channel's colour and `voice` for a different narrator (`python -m edge_tts --list-voices`).
- If the voice step fails, wait a minute and run it again: the free voice service drops requests sometimes.

## License

MIT. Use it for your own channel, commercially too. The voices come from Microsoft's Edge read-aloud service through the open-source `edge-tts` library: check its terms for your use.
