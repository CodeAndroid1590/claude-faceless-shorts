#!/usr/bin/env python3
"""
make_short.py - turn a story.json into a finished vertical YouTube Short (1080x1920 MP4).

Free and local: Microsoft Edge neural voices (edge-tts), Pillow for the visuals,
NumPy for the music and sound effects, FFmpeg for the encode. No API keys, no credits.

Usage:
    python make_short.py story.json                 # writes <story folder>/out/<slug>.mp4
    python make_short.py story.json --preview 3     # only the first 3 beats, quick look
    python make_short.py story.json --stills        # one PNG per beat instead of a video

story.json (see examples/):
{
  "headline": "YOUR BRAIN IS LYING TO YOU",      # top banner, optional
  "voice": "en-US-AndrewMultilingualNeural",      # any edge-tts voice
  "rate": "+8%",
  "accent": "#22d3ee",                            # main colour, optional
  "beats": [
    {"say": "What the narrator says.", "show": {"type": "title", "text": "BIG\\nWORDS"}},
    ...
  ]
}
Visual types: title, number, bars, vs, list, timeline, image, quote. See SKILL.md.
"""
import argparse, asyncio, json, math, os, re, shutil, subprocess, sys, tempfile, wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H, FPS, SR = 1080, 1920, 30, 48000
HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- fonts
FONT_CANDIDATES = {
    "heavy": ["fonts/heavy.ttf", "C:/Windows/Fonts/impact.ttf", "/System/Library/Fonts/Supplemental/Impact.ttf",
              "/usr/share/fonts/truetype/msttcorefonts/Impact.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    "bold": ["fonts/bold.ttf", "C:/Windows/Fonts/seguibl.ttf", "C:/Windows/Fonts/arialbd.ttf",
             "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
}
_font_path, _font_cache = {}, {}


def font(kind, size):
    if kind not in _font_path:
        for c in FONT_CANDIDATES[kind]:
            p = (HERE.parent / c) if not os.path.isabs(c) and c.startswith("fonts/") else Path(c)
            if p.exists():
                _font_path[kind] = str(p); break
        else:
            _font_path[kind] = None
    key = (kind, size)
    if key not in _font_cache:
        p = _font_path[kind]
        _font_cache[key] = ImageFont.truetype(p, size) if p else ImageFont.load_default(size)
    return _font_cache[key]


def fit(kind, text, maxw, size, minsize=40):
    while size > minsize and font(kind, size).getlength(text) > maxw:
        size -= 4
    return font(kind, size)


def hexrgb(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- easing
def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def ease_out(x): x = clamp(x); return 1 - (1 - x) ** 3
def ease_back(x):
    x = clamp(x); c1 = 1.70158; c3 = c1 + 1
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


# ---------------------------------------------------------------- text sprites
_sprite_cache = {}


def sprite(text, kind, size, color, stroke=0, stroke_color=(0, 0, 0)):
    key = (text, kind, size, color, stroke)
    if key in _sprite_cache: return _sprite_cache[key]
    f = font(kind, size)
    l, t, r, b = f.getbbox(text, stroke_width=stroke)
    im = Image.new("RGBA", (r - l + 8, b - t + 8), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4 - l, 4 - t), text, font=f, fill=color + (255,), stroke_width=stroke, stroke_fill=stroke_color)
    _sprite_cache[key] = im
    return im


def place(frame, im, cx, cy, scale=1.0, alpha=1.0):
    if alpha <= 0.01 or scale <= 0.01: return
    if abs(scale - 1) > 0.01:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    if alpha < 0.99:
        im = im.copy(); a = im.getchannel("A").point(lambda v: int(v * alpha)); im.putalpha(a)
    frame.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))


def text_at(frame, text, kind, size, color, cx, cy, maxw=960, scale=1.0, alpha=1.0, stroke=0):
    f = fit(kind, text, maxw, size)
    place(frame, sprite(text, kind, f.size, color, stroke), cx, cy, scale, alpha)


# ---------------------------------------------------------------- background
def make_background(accent):
    big = Image.new("RGB", (W + 80, H + 80))
    top, bot = np.array([10, 14, 30]), np.array([2, 3, 8])
    g = np.linspace(0, 1, H + 80)[:, None, None]
    arr = (top * (1 - g) + bot * g).repeat(W + 80, axis=1).astype(np.uint8)
    big = Image.fromarray(arr)
    d = ImageDraw.Draw(big)
    dot = tuple(int(c * 0.22) + 18 for c in accent)
    for y in range(0, H + 80, 40):
        for x in range(0, W + 80, 40):
            d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=dot)
    return big


def vignette():
    y, x = np.mgrid[0:H // 4, 0:W // 4]
    r = np.sqrt(((x - W / 8) / (W / 8)) ** 2 + ((y - H / 8) / (H / 8)) ** 2)
    v = (np.clip(1 - (r - 0.55) * 0.9, 0.35, 1) * 255).astype(np.uint8)
    return Image.fromarray(v).resize((W, H), Image.BILINEAR)


def bloom(frame_rgb):
    small = frame_rgb.resize((W // 4, H // 4), Image.BILINEAR)
    bright = small.point(lambda v: 0 if v < 175 else int((v - 175) * 1.5))
    glow = bright.filter(ImageFilter.GaussianBlur(7)).resize((W, H), Image.BILINEAR)
    return ImageChops.add(frame_rgb, glow)


# ---------------------------------------------------------------- visuals
PALETTE = [(34, 211, 238), (251, 191, 36), (244, 114, 182), (163, 230, 53), (167, 139, 250)]


def draw_title(fr, s, t, dur, ac):
    lines = s["text"].upper().split("\n")
    n = len(lines); y0 = 760 - (n - 1) * 95
    for i, ln in enumerate(lines):
        k = ease_back((t - i * 0.22) / 0.45)
        col = ac if i == n - 1 and n > 1 else (255, 255, 255)
        text_at(fr, ln, "heavy", 170, col, W / 2, y0 + i * 190, maxw=980, scale=0.6 + 0.4 * k, alpha=clamp((t - i * 0.22) / 0.2), stroke=6)


def draw_number(fr, s, t, dur, ac):
    v = float(s["value"]); k = ease_out(t / min(1.4, dur * 0.6))
    shown = v * k
    dec = int(s.get("decimals", 0 if float(v).is_integer() else 1))
    txt = s.get("prefix", "") + (f"{shown:,.{dec}f}") + s.get("suffix", "")
    d = ImageDraw.Draw(fr)
    r = 330; cx, cy = W / 2, 760
    d.arc((cx - r, cy - r, cx + r, cy + r), 0, 360, fill=(40, 48, 70), width=20)
    d.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * k, fill=ac, width=20)
    text_at(fr, txt, "heavy", 250, (255, 255, 255), cx, cy - 10, maxw=560, scale=0.8 + 0.2 * ease_back(t / 0.4), stroke=4)
    if s.get("label"):
        text_at(fr, s["label"].upper(), "bold", 70, ac, cx, cy + r + 110, maxw=960, alpha=clamp((t - 0.4) / 0.3))


def draw_bars(fr, s, t, dur, ac):
    items = s["items"][:6]; n = len(items); mx = max(float(v) for _, v in items) or 1
    d = ImageDraw.Draw(fr); top = 800 - n * 115; unit = s.get("unit", "")
    for i, (lab, val) in enumerate(items):
        k = ease_out((t - 0.15 - i * 0.3) / 0.8)
        if k <= 0: continue
        y = top + i * 230; col = PALETTE[i % len(PALETTE)] if s.get("colors", True) else ac
        text_at(fr, str(lab).upper(), "heavy", 76, (230, 235, 245), 90 + fit("heavy", str(lab).upper(), 800, 76).getlength(str(lab).upper()) / 2, y, maxw=800, alpha=k)
        bw = 900 * (float(val) / mx) * k
        d.rounded_rectangle((90, y + 55, 90 + max(bw, 24), y + 155), radius=24, fill=col)
        num = f"{float(val) * k:,.{0 if float(val).is_integer() else 1}f}{unit}"
        nf = font("heavy", 78); nx = min(90 + bw + 20, W - 40 - nf.getlength(num))
        inside = nx < 90 + bw
        d.text((nx if not inside else 90 + bw - nf.getlength(num) - 20, y + 62), num, font=nf, fill=(10, 12, 20) if inside else (255, 255, 255))


def draw_vs(fr, s, t, dur, ac):
    d = ImageDraw.Draw(fr)
    for side, data, col in ((-1, s["left"], (34, 211, 238)), (1, s["right"], (244, 114, 182))):
        k = ease_out((t - (0 if side < 0 else 0.25)) / 0.5)
        cx = W / 2 + side * (255 + (1 - k) * 500)
        x0, y0, x1, y1 = cx - 235, 440, cx + 235, 1200
        d.rounded_rectangle((x0, y0, x1, y1), radius=36, fill=(16, 22, 40), outline=col, width=6)
        text_at(fr, str(data[0]).upper(), "bold", 54, (220, 228, 240), cx, 520, maxw=400)
        text_at(fr, str(data[1]).upper(), "heavy", 150, col, cx, 770, maxw=400, stroke=3)
        if len(data) > 2: text_at(fr, str(data[2]), "bold", 46, (170, 180, 200), cx, 1010, maxw=400)
    k = ease_back((t - 0.5) / 0.4)
    if k > 0:
        d.ellipse((W / 2 - 75 * k, 770 - 75 * k, W / 2 + 75 * k, 770 + 75 * k), fill=(255, 255, 255))
        text_at(fr, "VS", "heavy", 80, (10, 12, 20), W / 2, 768, scale=max(k, 0.01))


def draw_list(fr, s, t, dur, ac):
    items = s["items"][:6]; n = len(items)
    step = min(0.9, max(0.35, (dur - 0.4) / (n + 0.3)))
    d = ImageDraw.Draw(fr); top = 800 - (n - 1) * 105
    for i, it in enumerate(items):
        k = ease_out((t - 0.1 - i * step) / 0.4)
        if k <= 0: continue
        y = top + i * 210; x = 130 - (1 - k) * 200
        col = PALETTE[i % len(PALETTE)]
        d.ellipse((x - 62, y - 62, x + 62, y + 62), fill=col)
        text_at(fr, str(i + 1), "heavy", 80, (10, 12, 20), x, y - 2, alpha=k)
        lab = str(it).upper(); f = fit("heavy", lab, 780, 100)
        place(fr, sprite(lab, "heavy", f.size, (255, 255, 255), 3), x + 100 + f.getlength(lab) / 2, y, alpha=k)


def draw_timeline(fr, s, t, dur, ac):
    items = s["items"][:5]; n = len(items)
    d = ImageDraw.Draw(fr); top, bot = 380, 1180
    k = ease_out(t / 0.9)
    d.line((200, top, 200, top + (bot - top) * k), fill=(70, 80, 110), width=8)
    for i, (when, what) in enumerate(items):
        kk = ease_back((t - 0.2 - i * min(0.7, dur / (n + 1))) / 0.4)
        if kk <= 0: continue
        y = top + (bot - top) * (i / max(n - 1, 1)); col = PALETTE[i % len(PALETTE)]
        d.ellipse((200 - 28 * kk, y - 28 * kk, 200 + 28 * kk, y + 28 * kk), fill=col)
        a = clamp(kk)
        wh = str(when).upper(); f1 = fit("heavy", wh, 700, 76)
        place(fr, sprite(wh, "heavy", f1.size, col), 270 + f1.getlength(wh) / 2, y - 36, alpha=a)
        f2 = fit("bold", str(what), 760, 48)
        place(fr, sprite(str(what), "bold", f2.size, (225, 230, 240)), 270 + f2.getlength(str(what)) / 2, y + 34, alpha=a)


_img_cache = {}


def draw_image(fr, s, t, dur, ac, base):
    src = s["src"]; p = Path(src) if os.path.isabs(src) else base / src
    if src not in _img_cache:
        im = Image.open(p).convert("RGB"); bw, bh = 940, 1060
        sc = max(bw * 1.12 / im.width, bh * 1.12 / im.height)
        _img_cache[src] = im.resize((int(im.width * sc), int(im.height * sc)), Image.LANCZOS)
    im = _img_cache[src]; bw, bh = 940, 1060
    z = 1 + 0.1 * clamp(t / max(dur, 0.1))
    cw, ch = int(bw / z * (im.width / (bw * 1.12))), int(bh / z * (im.height / (bh * 1.12)))
    cw, ch = min(cw, im.width), min(ch, im.height)
    crop = im.crop(((im.width - cw) // 2, (im.height - ch) // 2, (im.width + cw) // 2, (im.height + ch) // 2)).resize((bw, bh), Image.BILINEAR)
    mask = Image.new("L", (bw, bh), 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw, bh), radius=40, fill=255)
    k = ease_out(t / 0.4); y = 230 + (1 - k) * 60
    ImageDraw.Draw(fr).rounded_rectangle((W / 2 - bw / 2 - 8, y - 8, W / 2 + bw / 2 + 8, y + bh + 8), radius=46, fill=ac)
    fr.paste(crop, (int(W / 2 - bw / 2), int(y)), mask)
    if s.get("caption"):
        text_at(fr, s["caption"].upper(), "bold", 58, (255, 255, 255), W / 2, y + bh + 70, alpha=k)


class _Video:
    """Reads a clip's frames in order through an FFmpeg pipe, already cropped and scaled to the panel."""
    def __init__(self, path, start, crop, pw, ph, speed):
        self.args = (str(path), start, crop, pw, ph, speed); self.pw, self.ph = pw, ph
        self.proc = None; self.idx = -1; self.last = None

    def _open(self):
        path, start, crop, pw, ph, speed = self.args
        vf = (f"crop={crop[2]}:{crop[3]}:{crop[0]}:{crop[1]}," if crop else "") + f"setpts=PTS/{speed},scale={pw}:{ph},fps={FPS}"
        if self.proc: self.proc.kill()
        self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(start), "-i", path, "-vf", vf, "-an",
                                      "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        self.idx = -1

    def frame(self, k):
        if self.proc is None or k < self.idx: self._open()
        n = self.pw * self.ph * 3
        while self.idx < k:
            buf = self.proc.stdout.read(n)
            if len(buf) < n: break  # past the end of the clip: hold the last frame
            self.last = Image.frombytes("RGB", (self.pw, self.ph), buf); self.idx += 1
        return self.last or Image.new("RGB", (self.pw, self.ph))


_vid_cache = {}


def draw_video(fr, s, t, dur, ac, base):
    """A real clip (screen recording, render, game footage) in a rounded panel. Fields: src, optional start (s),
    crop [x, y, w, h] in source pixels, speed (default 1), caption. The panel keeps the crop's shape, up to 960x1060."""
    src = s["src"]; p = Path(src) if os.path.isabs(src) else base / src
    key = (src, s.get("start", 0), tuple(s.get("crop") or ()))
    if key not in _vid_cache:
        crop = s.get("crop")
        if crop: cw, ch = crop[2], crop[3]
        else:
            o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                                "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout.strip().split(",")
            cw, ch = int(o[0]), int(o[1])
        sc = min(960 / cw, 1060 / ch); pw, ph = int(cw * sc) // 2 * 2, int(ch * sc) // 2 * 2
        _vid_cache[key] = _Video(p, s.get("start", 0), crop, pw, ph, s.get("speed", 1))
    v = _vid_cache[key]; im = v.frame(int(t * FPS)); bw, bh = v.pw, v.ph
    k = ease_out(t / 0.35); y = 300 + (1060 - bh) / 2 + (1 - k) * 60
    mask = Image.new("L", (bw, bh), 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw, bh), radius=34, fill=255)
    ImageDraw.Draw(fr).rounded_rectangle((W / 2 - bw / 2 - 7, y - 7, W / 2 + bw / 2 + 7, y + bh + 7), radius=40, fill=ac)
    fr.paste(im, (int(W / 2 - bw / 2), int(y)), mask)
    if s.get("caption"):
        text_at(fr, s["caption"].upper(), "bold", 54, (255, 255, 255), W / 2, min(y + bh + 64, 1330), alpha=k)


def draw_quote(fr, s, t, dur, ac):
    words = s["text"].split(); lines, cur = [], ""
    f = font("bold", 84)
    for w_ in words:
        if f.getlength((cur + " " + w_).strip()) > 900: lines.append(cur); cur = w_
        else: cur = (cur + " " + w_).strip()
    lines.append(cur)
    text_at(fr, "\u201c", "heavy", 260, ac, 150, 380, alpha=clamp(t / 0.3))
    y0 = 760 - (len(lines) - 1) * 55
    for i, ln in enumerate(lines):
        k = clamp((t - 0.15 - i * 0.18) / 0.3)
        text_at(fr, ln, "bold", 84, (255, 255, 255), W / 2, y0 + i * 110 + (1 - k) * 30, alpha=k)
    if s.get("by"):
        text_at(fr, "\u2014 " + s["by"], "bold", 54, ac, W / 2, y0 + len(lines) * 110 + 60, alpha=clamp((t - 0.6) / 0.3))


DRAW = {"title": draw_title, "number": draw_number, "bars": draw_bars, "vs": draw_vs, "list": draw_list,
        "timeline": draw_timeline, "quote": draw_quote}


# ---------------------------------------------------------------- voice
async def _tts(text, voice, rate, mp3):
    import edge_tts
    words = []
    c = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    with open(mp3, "wb") as f:
        async for ch in c.stream():
            if ch["type"] == "audio": f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
    return words


def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def build_voice(story, tmp, cache=None):
    """Voice every beat. Finished lines are kept in `cache` (out/.voice), so a re-run after a dropped request
    only voices the lines that are missing or changed."""
    import hashlib
    if cache: cache.mkdir(parents=True, exist_ok=True)
    voice, rate = story.get("voice", "en-US-AndrewMultilingualNeural"), story.get("rate", "+8%")
    gap = float(story.get("gap", 0.18)); chunks, words, beats, t = [], [], [], 0.25
    chunks.append(np.zeros(int(SR * t), np.float32))
    for i, b in enumerate(story["beats"]):
        mp3 = tmp / f"v{i:02d}.mp3"
        h = hashlib.sha1(f"{voice}|{rate}|{b['say']}".encode()).hexdigest()[:16]
        cm, cw = (cache / f"{h}.mp3", cache / f"{h}.json") if cache else (None, None)
        if cm and cm.exists() and cw.exists():
            shutil.copy(cm, mp3); ws = [tuple(x) for x in json.loads(cw.read_text(encoding="utf-8"))]
        else:
            for attempt in range(8):  # the free Edge voice service drops requests now and then: retry
                try:
                    ws = asyncio.run(asyncio.wait_for(_tts(b["say"], voice, rate, mp3), 45))  # a stalled request is retried
                    if not ws or mp3.stat().st_size < 1000: raise RuntimeError("empty audio")
                    break
                except Exception as e:
                    if attempt == 7: raise SystemExit(f"edge-tts failed on beat {i + 1} after 8 tries: {e}. "
                                                      "Finished lines are saved: wait a few minutes and run it again.")
                    import time; time.sleep(1.5 + attempt)
            if cm: shutil.copy(mp3, cm); cw.write_text(json.dumps(ws), encoding="utf-8")
        a = decode(mp3)
        nz = np.nonzero(np.abs(a) > 0.01)[0]
        if len(nz): a = a[: nz[-1] + int(0.05 * SR)]
        dur = len(a) / SR
        beats.append((t, t + dur + gap))
        words += [(t + s0, t + s1, w) for s0, s1, w in ws]
        chunks += [a, np.zeros(int(SR * gap), np.float32)]
        t += dur + gap
    tail = float(story.get("tail", 0.6))
    chunks.append(np.zeros(int(SR * tail), np.float32))
    beats[-1] = (beats[-1][0], beats[-1][1] + tail)
    return np.concatenate(chunks), words, beats


# ---------------------------------------------------------------- music + sfx (all synthesized, nothing downloaded)
def note(m): return 440 * 2 ** ((m - 69) / 12)


def make_music(total, seed=7):
    rng = np.random.default_rng(seed); n = int(total * SR); out = np.zeros(n, np.float32)
    bpm = 100; beat = 60 / bpm; tt = np.arange(n) / SR
    prog = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]  # Am F C G
    bar = beat * 4
    for ci in range(int(total / (bar * 2)) + 1):
        ch = prog[ci % 4]; s0 = ci * bar * 2; i0, i1 = int(s0 * SR), min(n, int((s0 + bar * 2) * SR))
        if i0 >= n: break
        seg = tt[i0:i1] - s0; env = np.minimum(1, seg / 0.6) * np.minimum(1, (bar * 2 - seg) / 0.6)
        for m in ch:
            f = note(m - 12)
            out[i0:i1] += 0.05 * env * (np.sin(2 * np.pi * f * seg) + 0.3 * np.sin(2 * np.pi * f * 2.003 * seg))
        for k in range(16):  # eighth-note pluck arpeggio
            ts = s0 + k * beat / 2; j0 = int(ts * SR)
            if j0 >= n: break
            m = ch[[0, 1, 2, 1][k % 4]] + (12 if k % 8 >= 4 else 0)
            L = min(int(0.35 * SR), n - j0); sg = np.arange(L) / SR
            out[j0:j0 + L] += 0.06 * np.exp(-sg * 9) * np.sin(2 * np.pi * note(m) * sg)
    for k in range(int(total / beat)):  # soft kick + offbeat hat
        j0 = int(k * beat * SR); L = min(int(0.25 * SR), n - j0)
        if L <= 0: break
        sg = np.arange(L) / SR
        out[j0:j0 + L] += 0.22 * np.exp(-sg * 14) * np.sin(2 * np.pi * (45 + 70 * np.exp(-sg * 30)) * sg)
        h0 = int((k + 0.5) * beat * SR); Lh = min(int(0.05 * SR), n - h0)
        if Lh > 0:
            hn = rng.standard_normal(Lh); hn = hn - np.convolve(hn, np.ones(4) / 4, "same")
            out[h0:h0 + Lh] += 0.035 * hn * np.exp(-np.arange(Lh) / SR * 70)
    fade = int(1.2 * SR); out[-fade:] *= np.linspace(1, 0, fade)
    return out


def sfx_whoosh(rng):
    L = int(0.45 * SR); x = rng.standard_normal(L); t = np.arange(L) / L
    lo = np.convolve(x, np.ones(24) / 24, "same"); mid = np.convolve(x, np.ones(6) / 6, "same")
    y = lo * (1 - t) + mid * t
    return (0.5 * y * np.sin(np.pi * t) ** 2).astype(np.float32)


def sfx_tick():
    L = int(0.06 * SR); s = np.arange(L) / SR
    return (0.35 * np.exp(-s * 80) * np.sin(2 * np.pi * 1700 * s)).astype(np.float32)


def sfx_pop():
    L = int(0.12 * SR); s = np.arange(L) / SR
    return (0.45 * np.exp(-s * 30) * np.sin(2 * np.pi * (220 + 500 * np.exp(-s * 40)) * s)).astype(np.float32)


def add(buf, clip, at):
    i = int(at * SR)
    if i >= len(buf): return
    L = min(len(clip), len(buf) - i); buf[i:i + L] += clip[:L]


def mix_audio(voice, story, beats):
    total = len(voice) / SR; rng = np.random.default_rng(3)
    music = make_music(total) * float(story.get("music_volume", 1.0))
    music = np.pad(music, (0, max(0, len(voice) - len(music))))[: len(voice)]  # same length as the voice
    sfx = np.zeros_like(voice)
    for i, (b0, b1) in enumerate(beats):
        s = story["beats"][i]["show"]; ty = s.get("type")
        add(sfx, sfx_whoosh(rng), max(0, b0 - 0.12))
        if ty == "title": add(sfx, sfx_pop(), b0 + 0.3)
        if ty in ("list", "timeline", "bars"):
            n = len(s.get("items", []))
            step = min(0.9, max(0.35, (b1 - b0 - 0.4) / (n + 0.3))) if ty == "list" else 0.3
            for k in range(n): add(sfx, sfx_tick(), b0 + 0.15 + k * step)
        if ty in ("number", "vs"): add(sfx, sfx_pop(), b0 + 0.5)
    k = int(0.25 * SR); c = np.concatenate([[0.0], np.cumsum(np.abs(voice), dtype=np.float64)])
    idx = np.arange(len(voice)); lo, hi = np.clip(idx - k // 2, 0, len(voice)), np.clip(idx + k // 2, 0, len(voice))
    env = ((c[hi] - c[lo]) / k).astype(np.float32)  # fast moving average of the voice level
    duck = 1 - 0.45 * np.clip(env / 0.04, 0, 1)
    out = voice * 1.0 + music * 0.55 * duck + sfx * 0.5
    return out / max(1.0, np.abs(out).max() / 0.95)


def write_wav(path, x):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


# ---------------------------------------------------------------- captions
def caption_groups(words, beats):
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) == 3 or w[0] - cur[-1][1] > 0.28 or any(cur[-1][0] < b[0] <= w[0] for b in beats)):
            groups.append(cur); cur = []
        cur.append(w)
    if cur: groups.append(cur)
    return groups


def draw_captions(fr, groups, t, ac):
    g = next((g for g in groups if g[0][0] - 0.05 <= t < g[-1][1] + 0.12), None)
    if not g: return
    f = font("heavy", 96); txts = [re.sub(r"[^\w'%$.,!?-]", "", w[2]).upper() for w in g]
    widths = [f.getlength(x) for x in txts]; space = 38; total = sum(widths) + space * (len(txts) - 1)
    if total > 980: f = font("heavy", int(96 * 980 / total)); widths = [f.getlength(x) for x in txts]; total = sum(widths) + space * (len(txts) - 1)
    x = W / 2 - total / 2; y = 1430
    pop = ease_back((t - g[0][0]) / 0.18)
    for (s0, s1, _), tx, wd in zip(g, txts, widths):
        active = s0 - 0.03 <= t < s1 + 0.05
        col = ac if active else (255, 255, 255)
        place(fr, sprite(tx, "heavy", f.size, col, 7), x + wd / 2, y, scale=(1.08 if active else 1.0) * (0.85 + 0.15 * pop))
        x += wd + space


# ---------------------------------------------------------------- main render
def render(story_path, preview=0, stills=False):
    story_path = Path(story_path).resolve(); base = story_path.parent
    story = json.loads(story_path.read_text(encoding="utf-8"))
    if preview: story["beats"] = story["beats"][:preview]
    if not shutil.which("ffmpeg"): raise SystemExit("FFmpeg is not on PATH. Install it first (see README).")
    ac = hexrgb(story.get("accent", "#22d3ee"))
    slug = re.sub(r"[^a-z0-9]+", "-", (story.get("slug") or story_path.stem).lower()).strip("-")
    outdir = base / "out"; outdir.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="short_"))
    print("1/3 voice..."); voice, words, beats = build_voice(story, tmp, outdir / ".voice")
    total = len(voice) / SR
    print(f"    {len(story['beats'])} beats, {total:.1f} s, {len(words)} words")
    if total > 60: print("    WARNING: over 60 s. YouTube counts Shorts up to 3 min, but 30-55 s performs best.")
    print("2/3 audio..."); write_wav(tmp / "mix.wav", mix_audio(voice, story, beats))
    groups = caption_groups(words, beats)
    bg_big = make_background(ac); vig = vignette(); black = Image.new("RGB", (W, H))
    headline = story.get("headline", "").upper()

    def frame_at(t):
        bi = next((i for i, (b0, b1) in enumerate(beats) if b0 <= t < b1), len(beats) - 1)
        b0, b1 = beats[bi]; s = story["beats"][bi]["show"]; lt = t - b0
        off = int(t * 18) % 40
        fr = bg_big.crop((off, off, off + W, off + H)).convert("RGBA")
        ty = s.get("type", "title")
        if ty == "image": draw_image(fr, s, lt, b1 - b0, ac, base)
        elif ty == "video": draw_video(fr, s, lt, b1 - b0, ac, base)
        else: DRAW.get(ty, draw_title)(fr, s, lt, b1 - b0, ac)
        rgb = bloom(fr.convert("RGB"))
        rgb = Image.composite(rgb, black, vig).convert("RGBA")
        d = ImageDraw.Draw(rgb)
        hl = story["beats"][bi].get("headline", headline).upper()  # a beat can change the banner, e.g. for the CTA
        if hl:
            hf = fit("heavy", hl, 900, 78); hw = hf.getlength(hl)
            d.rounded_rectangle((W / 2 - hw / 2 - 34, 150, W / 2 + hw / 2 + 34, 270), radius=26, fill=ac)
            place(rgb, sprite(hl, "heavy", hf.size, (8, 10, 18)), W / 2, 210)
        d.rectangle((0, 0, W * clamp(t / total), 12), fill=ac)
        draw_captions(rgb, groups, t, ac)
        return rgb.convert("RGB")

    if stills:
        for i, (b0, b1) in enumerate(beats):
            frame_at(min(b1 - 0.05, b0 + 1.6)).save(outdir / f"{slug}_beat{i + 1:02d}.png")
        print(f"stills in {outdir}"); return
    out = outdir / f"{slug}{'_preview' if preview else ''}.mp4"
    print("3/3 frames...")
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-i", str(tmp / "mix.wav"), "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                           "-pix_fmt", "yuv420p", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)],
                          stdin=subprocess.PIPE)
    nf = int(total * FPS)
    for i in range(nf):
        ff.stdin.write(frame_at(i / FPS).tobytes())
        if i % 150 == 0: print(f"    frame {i}/{nf}", flush=True)
    ff.stdin.close(); ff.wait()
    shutil.rmtree(tmp, ignore_errors=True)
    (outdir / f"{slug}_captions.json").write_text(json.dumps([[round(a, 2), round(b, 2), w] for a, b, w in words]), encoding="utf-8")
    print(f"done: {out}  ({total:.1f} s)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("story"); ap.add_argument("--preview", type=int, default=0); ap.add_argument("--stills", action="store_true")
    a = ap.parse_args(); render(a.story, a.preview, a.stills)
