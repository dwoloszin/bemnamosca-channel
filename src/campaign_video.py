"""Animated Shorts video for one "Radar de preços" package.

    python main.py campaign video <pasta-do-pacote>

Not the carousel frames (those are text cards): every beat gets its own
visual — AI photos (no text in them) with slow camera moves for the story
beats, and animated graphics for the numbers: bars that grow while the price
counts up, a ring that fills to the percentage. Word-by-word captions synced
to the voice, crossfades with a whoosh, a low music bed, the real app screen
at the end.

Voice: Alice on eleven_v4 with delivery tags placed for THIS video (up to two
whispers, curiosity, warmth), validated word-for-word against the approved
script, as voice_tags does for the daily video.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import campaign_data as cd
from .campaign_render import THEME, rows_for, meaning_stat
from .config import Config
from .linkedin_card import GREEN, INK, MINT, MUTED, ORANGE, PAPER, _font, _phone

W, H, FPS = 1080, 1920, 30
GAP, LEAD, TAIL, TR = 0.28, 0.35, 1.4, 0.40
WHITE = (255, 255, 255)
BAR, BAR_REF = (28, 110, 80), (150, 160, 154)


# --------------------------------------------------------------------------
# easing
# --------------------------------------------------------------------------
def clamp(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def ease_out(x: float) -> float:
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_back(x: float) -> float:
    x = clamp(x)
    if x <= 0:
        return 0.0
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def prog(t: float, start: float, dur: float) -> float:
    return clamp((t - start) / dur)


# --------------------------------------------------------------------------
# voice
# --------------------------------------------------------------------------
# Breaths: the user asked for the small intake of air before a sentence
# that real speech has (01/01/2027). Eleven v3/v4 reads these as sounds.
_BREATHS = {"inhales", "exhales"}


def _tag(cfg: Config, falas: list[str]) -> list[str]:
    """Natural delivery: varied tones, breaths between sentences, and at most
    ONE whisper, only where an aside calls for it. The user found two
    whispers per video forced (01/01/2027). Same guard as voice_tags: the
    words must be exactly the approved script."""
    from .llm import get_llm
    from .script_writer import _ask_json
    from .voice_tags import ALLOWED, TAG, _words, supports_tags
    if not supports_tags(cfg):
        return falas
    # no laughing over prices and treatments (a [chuckles] landed on "R$ 48,65
    # a menos por caixa" on 02/01/2027): health + money is never a joke
    allowed = (set(ALLOWED) - {"chuckles"}) | _BREATHS
    client = get_llm(cfg)
    numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(falas, 1))
    data = _ask_json(client, f"""Add voice delivery tags to this Brazilian Portuguese narration of a short,
friendly health-and-prices video. It must sound like a real person talking naturally to a friend,
not an announcer and not a performance. Never dramatic.
- 6 to 9 tags in total, English square brackets, ONLY from:
  {', '.join(f'[{t}]' for t in sorted(allowed))}.
- Breathing: put [inhales] (or, rarely, [exhales]) right before 2 to 4 sentences, the way
  people take a short breath before continuing. Put them BETWEEN sentences or after a
  comma inside a paragraph — never as the first thing of a paragraph (the start of each
  paragraph is trimmed). Not before every sentence.
- VARY the tones: use at least 4 different tags; never the same tag twice in a row.
- [whispers]: AT MOST ONE in the whole narration, and only on a short aside where it
  really fits. Zero is fine.
- [pause] may be used for rhythm, at most twice.
- You may add the fillers "olha só", "pois é" or "sabe?" at most once in total.
- Change NOTHING else: same words, same order, same numbers, same punctuation.

Paragraphs:
{numbered}

Return ONLY JSON: {{"paragraphs": ["...", "..."]}} one entry per paragraph, in order.""")
    got = (data or {}).get("paragraphs") if isinstance(data, dict) else None
    if not isinstance(got, list) or len(got) != len(falas):
        print("  [video] marcação de voz falhou — fala sem marcações")
        return falas
    out = []
    for tagged, orig in zip(got, falas):
        tagged = str(tagged or "").strip()
        tags = [x.strip("[]").lower() for x in TAG.findall(tagged)]
        ok = _words(tagged) == _words(orig) and all(x in allowed for x in tags)
        out.append(tagged if ok else orig)
    # one whisper per video, whatever the model did: keep the first only
    seen = False
    for i, t in enumerate(out):
        def _one(m):
            nonlocal seen
            if seen:
                return ""
            seen = True
            return m.group(0)
        out[i] = re.sub(r"\s*\[whispers\]", _one, t, flags=re.I).strip()
    all_tags = [x.lower() for t in out for x in TAG.findall(t)]
    print(f"  [video] marcações: {len(all_tags)} ({', '.join(all_tags)})")
    return out


@dataclass
class Seg:
    start: float
    dur: float
    audio: Path
    words: list          # (text, abs_start, abs_end)


def voice(cfg: Config, falas: list[str], work: Path) -> list[Seg]:
    """Cached in voz.json: a failed render must not bill the voice twice."""
    from .tts import synthesize_auto
    cache = work / "voz.json"
    if cache.exists():
        saved = json.loads(cache.read_text(encoding="utf-8"))
        if saved.get("falas") == falas and all(Path(x["audio"]).exists() for x in saved["segs"]):
            print("  [video] voz reaproveitada do cache")
            return [Seg(x["start"], x["dur"], Path(x["audio"]), [tuple(w) for w in x["words"]])
                    for x in saved["segs"]]
    tagged = _tag(cfg, falas)
    (work / "falas_marcadas.txt").write_text("\n\n".join(tagged), encoding="utf-8")
    segs: list[Seg] = []
    t = LEAD
    for i, text in enumerate(tagged):
        out = work / f"voz_{i + 1}.mp3"
        clip = synthesize_auto(text, out, cfg,
                               previous_text=tagged[i - 1] if i else "",
                               next_text=tagged[i + 1] if i + 1 < len(tagged) else "")
        words = [(w.text, t + w.start, t + w.end) for w in clip.words if w.text.strip()]
        segs.append(Seg(t, clip.duration, out, words))
        print(f"  [video] fala {i + 1}: {clip.duration:.1f}s")
        t += clip.duration + GAP
    cache.write_text(json.dumps({"falas": falas, "segs": [
        {"start": x.start, "dur": x.dur, "audio": str(x.audio), "words": x.words} for x in segs]},
        ensure_ascii=False), encoding="utf-8")
    return segs


# --------------------------------------------------------------------------
# images
# --------------------------------------------------------------------------
_FALLBACK_SCENES = [
    "a bright Brazilian pharmacy aisle with shelves full of colorful medicine boxes, a hand reaching for one box",
    "a middle-aged Brazilian person at a kitchen table in the morning checking blood glucose with a meter, calm",
    "a person at home organizing monthly medicine boxes next to a notebook and calculator, relieved smile",
    "a friendly doctor talking with a patient in a bright clinic office, doctor holding a prescription",
]


def scene_prompts(cfg: Config, it: cd.Item, c: dict) -> list[str]:
    from .llm import get_llm
    from .script_writer import _ask_json
    client = get_llm(cfg)
    data = _ask_json(client, f"""Write 4 short English image descriptions (one scene each) for a vertical
health video about {it.label} ({it.tema}). Context: {c.get('contexto', '')}
Scenes: 1) hook: medicines and the pharmacy; 2) who uses it / what it is for (calm, everyday life);
3) the money side: someone organizing monthly medicines at home; 4) a doctor and patient talking.
Realistic Brazilian people and places. No text, no brands, no screens with text, no needles,
no hospital beds, nothing scary. Return ONLY JSON: {{"scenes": ["...", "...", "...", "..."]}}""")
    got = (data or {}).get("scenes") if isinstance(data, dict) else None
    if isinstance(got, list) and len(got) == 4 and all(isinstance(x, str) and x for x in got):
        return got
    return _FALLBACK_SCENES


def images(cfg: Config, it: cd.Item, c: dict, work: Path) -> list[Path | None]:
    from datetime import date
    from .ai_image import _STYLE, _generate, _keep, _key, from_library
    paths: list[Path | None] = []
    prompts = None
    for i in range(4):
        p = work / f"cena_{i + 1}.png"
        if not p.exists():
            if prompts is None:
                prompts = scene_prompts(cfg, it, c)
                (work / "cenas.txt").write_text("\n".join(prompts), encoding="utf-8")
            if _key() and _generate(cfg, f"{prompts[i]}. Vertical 9:16 composition. {_STYLE}", p):
                _keep(cfg, p, prompts[i], date.today())          # reusable later
        if not p.exists():
            # Credits gone (user, 01/01/2027: "pode usar as img da pasta"):
            # the closest image from the AI library stands in.
            used = {x.name for x in paths if x is not None}
            lib = from_library(cfg, (prompts or _FALLBACK_SCENES)[i], used)
            paths.append(lib)
            continue
        paths.append(p)
    return paths


class KenBurns:
    """Slow zoom/pan over a photo; the photo is pre-scaled once."""

    def __init__(self, path: Path | None, zoom_in: bool = True, pan: float = 0.0):
        if path is None:
            self.base = Image.new("RGB", (W, H), GREEN)
        else:
            with Image.open(path) as im:
                im = im.convert("RGB")
            s = max(W * 1.18 / im.width, H * 1.18 / im.height)
            self.base = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
        self.zoom_in, self.pan = zoom_in, pan

    def frame(self, p: float) -> Image.Image:
        p = clamp(p)
        z = 1.0 + 0.16 * (p if self.zoom_in else 1 - p)          # visible fraction 1/z
        bw, bh = self.base.size
        cw, ch = min(bw, bw / z), min(bh, bh / z)
        cx = bw / 2 + self.pan * (p - 0.5) * (bw - cw)
        cy = bh / 2
        box = (int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2))
        return self.base.crop(box).resize((W, H), Image.BILINEAR)


def shade(img: Image.Image, top: int = 170, bottom: int = 210) -> Image.Image:
    """Dark gradients top and bottom so text and captions read on any photo."""
    grad = Image.new("L", (1, H))
    for y in range(H):
        a = max(top * (1 - y / (H * 0.42)), bottom * (y - H * 0.50) / (H * 0.50), 0)
        grad.putpixel((0, y), int(min(235, a)))
    black = Image.new("RGB", (W, H), (0, 0, 0))
    return Image.composite(black, img, grad.resize((W, H)))


# --------------------------------------------------------------------------
# drawing helpers
# --------------------------------------------------------------------------
def text_w(d, s, f) -> float:
    return d.textlength(s, font=f)


def wrap(d, text: str, f, max_w: int) -> list[str]:
    lines, line = [], ""
    for w in text.split():
        t = f"{line} {w}".strip()
        if text_w(d, t, f) <= max_w or not line:
            line = t
        else:
            lines.append(line)
            line = w
    return lines + ([line] if line else [])


def pill(d, x, y, text, f, fg, bg, pad=18) -> int:
    tw = text_w(d, text, f)
    d.rounded_rectangle([x, y, x + tw + 2 * pad, y + f.size + pad], radius=(f.size + pad) // 2, fill=bg)
    d.text((x + pad, y + pad // 2 - 2), text, font=f, fill=fg)
    return int(x + tw + 2 * pad)


def layer() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def paste_alpha(base: Image.Image, top: Image.Image, alpha: float, dx: int = 0, dy: int = 0) -> None:
    if alpha <= 0:
        return
    if alpha < 1:
        a = top.split()[3].point(lambda v: int(v * alpha))
        top = top.copy()
        top.putalpha(a)
    base.paste(top, (dx, dy), top)


def money(v: float) -> str:
    return cd.brl(v)


# --------------------------------------------------------------------------
# scenes: each is f(t_local) -> RGB frame
# --------------------------------------------------------------------------
class Scenes:
    def __init__(self, cfg: Config, it: cd.Item, c: dict, imgs: list[Path | None], date_label: str,
                 segs: list | None = None):
        self.cfg, self.it, self.c, self.date_label = cfg, it, c, date_label
        self.words = [[(w[0], w[1] - s.start, w[2] - s.start) for w in s.words] for s in (segs or [])]
        self.kb = [KenBurns(imgs[0], True, 0.3), KenBurns(imgs[1], False, -0.4),
                   KenBurns(imgs[2], True, 0.2), KenBurns(imgs[3], True, -0.3)]
        self.rows, _ = rows_for(it, 4)
        self.stat = cd.headline_stat(it)
        self.mean = meaning_stat(it)
        self.theme = THEME.get(it.tema, (it.tema.upper(), ORANGE))
        self.phone = self._phone()
        self.row_times = self._row_times()
        self.logo = self._logo()

    def _phone(self):
        # A fixed, neutral app screen (home: search + compare). The daily
        # rotation can land on an injectable (Prolia), which the channel
        # keeps out of its material.
        root = self.cfg.path_of(str(self.cfg.get("media.screenshots_dir", "img-channel/vertical")))
        shot = root / str(self.cfg.get("campaign.app_screen", "Screenshot_20260814_203430_Chrome.jpg"))
        if not shot.exists():
            return None
        return _phone(shot, 560, 1040, float(self.cfg.get("carousel.screenshot_crop_top", 0.05)))

    def _row_times(self) -> list[float]:
        """When each bar starts: the moment the voice names that product.
        Rows the voice skips are spread between the named ones."""
        words = self.words[2] if len(self.words) > 2 else []
        skip = {"generico", "similar", "original", "marca", cd.fold(self.it.principio)}
        hits: list[float | None] = []
        for r in self.rows:
            toks = [t for t in re.findall(r"[a-z]+", cd.fold(r.label)) if len(t) > 3 and t not in skip]
            hit = next((w[1] for w in words if toks and cd.fold(w[0]).strip(".,") in toks), None)
            hits.append(hit)
        n = len(hits)
        first = next((h for h in hits if h is not None), 0.5)
        last = max([h for h in hits if h is not None] + [first + 0.5 * n])
        out = []
        for k, h in enumerate(hits):
            if h is None:
                prev = max([x for x in hits[:k] if x is not None] + [0.5])
                nxt = min([x for x in hits[k + 1:] if x is not None] + [last + 1.5])
                gaps = [j for j in range(k) if hits[j] is None and (max([x for x in hits[:j] if x is not None] + [0.5]) == prev)]
                cnt = sum(1 for j in range(n) if hits[j] is None and
                          max([x for x in hits[:j] if x is not None] + [0.5]) == prev)
                h = prev + (nxt - prev) * (len(gaps) + 1) / (cnt + 1)
            out.append(max(0.4, h - 0.25))
        return out

    def _logo(self):
        p = self.cfg.path_of(str(self.cfg.get("media.watermark", "img-channel/logo/bemNamosc4_v2.png")))
        if not p.exists():
            return None
        with Image.open(p) as lg:
            lg = lg.convert("RGBA")
            return lg.resize((int(lg.width * 110 / lg.height), 110), Image.LANCZOS)

    # ---- 1: hook -----------------------------------------------------------
    def hook(self, t: float, dur: float) -> Image.Image:
        img = shade(self.kb[0].frame(t / max(dur, 1)), 200, 190)
        ov, d = layer()
        f = _font("bold", 30)
        x0 = int(-400 + 470 * ease_out(prog(t, 0.05, 0.45)))
        x = pill(d, x0, 210, "RADAR DE PREÇOS", f, GREEN, WHITE)
        pill(d, x + 12, 210, self.theme[0], f, WHITE, self.theme[1])
        words = self.c["gancho"].split()
        fb = _font("black", 84)
        lines = wrap(d, " ".join(words), fb, W - 150)
        y, k = 300, 0
        for line in lines:
            xx = 70
            for wd in line.split():
                p = ease_back(prog(t, 0.35 + 0.09 * k, 0.35))
                if p > 0:
                    dy = int(40 * (1 - p))
                    col = WHITE
                    d.text((xx, y + dy), wd, font=fb, fill=col + (int(255 * clamp(p * 1.4)),),
                           stroke_width=3, stroke_fill=(0, 0, 0, int(160 * clamp(p))))
                xx += int(text_w(d, wd + " ", fb))
                k += 1
            y += int(84 * 1.14)
        # the number, popping in once the title is read
        p = ease_back(prog(t, 0.6 + 0.09 * k, 0.5))
        if p > 0:
            fn = _font("black", int(150 * max(0.2, p)))
            y2 = y + 50
            d.rounded_rectangle([60, y2, 60 + text_w(d, self.stat[0], fn) + 60, y2 + fn.size + 40],
                                radius=30, fill=ORANGE + (int(235 * clamp(p)),))
            d.text((90, y2 + 8), self.stat[0], font=fn, fill=WHITE)
            fm = _font("semibold", 38)
            ls = wrap(d, self.stat[1], fm, W - 190)[:2]
            ty = y2 + fn.size + 62
            d.rounded_rectangle([60, ty - 14, W - 60, ty + len(ls) * 48 + 14], radius=22,
                                fill=(0, 0, 0, int(170 * clamp(p))))
            for j, line in enumerate(ls):
                d.text((84, ty + j * 48), line, font=fm, fill=WHITE + (int(255 * clamp(p)),))
        paste_alpha(img, ov, 1.0)
        return img

    # ---- 2: context (photo + card) ----------------------------------------
    def context(self, t: float, dur: float) -> Image.Image:
        img = shade(self.kb[1].frame(t / max(dur, 1)), 190, 200)
        ov, d = layer()
        p = ease_out(prog(t, 0.1, 0.55))
        y = int(-380 + 560 * p)
        ft = _font("black", 62)
        fs = _font("semibold", 30)
        title = self.c["contexto_titulo"]
        lines = wrap(d, title, ft, W - 200)
        h = 70 + len(lines) * 74 + 70
        d.rounded_rectangle([60, y, W - 60, y + h], radius=36, fill=WHITE + (245,))
        d.rectangle([60, y + 24, 72, y + h - 24], fill=ORANGE)
        for j, line in enumerate(lines):
            d.text((100, y + 36 + j * 74), line, font=ft, fill=GREEN)
        src = self.c.get("fonte", "")
        if src:
            d.text((100, y + 44 + len(lines) * 74), f"Fonte: {src}", font=fs, fill=MUTED)
        paste_alpha(img, ov, 1.0)
        return img

    # ---- 3: prices (animated bars) ----------------------------------------
    def prices(self, t: float, dur: float) -> Image.Image:
        img = Image.new("RGB", (W, H), PAPER)
        d = ImageDraw.Draw(img)
        for gx in range(70, W, 90):                       # faint grid
            d.line([gx, 420, gx, 1230], fill=(236, 233, 226), width=1)
        p = ease_out(prog(t, 0.0, 0.4))
        ft = _font("black", 66)
        y = 200 + int(30 * (1 - p))
        for j, line in enumerate(wrap(d, self.c["precos_titulo"], ft, W - 150)[:2]):
            d.text((70, y + j * 76), line, font=ft, fill=GREEN)
        d.text((72, y + 2 * 76 + 6), f"mediana entre redes de farmácia · {self.date_label}",
               font=_font("regular", 30), fill=MUTED)
        rows = self.rows
        top_v = max(r.value for r in rows)
        y0, slot = 470, min(205, 740 // max(1, len(rows)))
        f_lab, f_sub, f_val = _font("bold", 50), _font("regular", 30), _font("black", 54)
        done_at = 0.0
        for k, r in enumerate(rows):
            st = self.row_times[k]
            done_at = max(done_at, st + 1.0)
            a = ease_out(prog(t, st, 0.3))
            if a <= 0:
                continue
            yy = y0 + k * slot
            col = ORANGE if r.tone == "alt" else BAR_REF if r.tone == "ref" else BAR
            d.text((70, yy), r.label, font=f_lab, fill=INK)
            d.text((70 + text_w(d, r.label, f_lab) + 16, yy + 14), r.sub.split(" · ")[0],
                   font=f_sub, fill=MUTED)
            g = ease_out(prog(t, st + 0.1, 0.8))
            val = r.value * g
            txt = ("cerca de " if r.text.startswith("cerca") else "") + money(val)
            span = W - 140 - text_w(d, money(r.value), f_val) - 30
            bw = max(16, int(span * r.value / top_v * g))
            bh = 72
            d.rounded_rectangle([70, yy + 70, 70 + bw, yy + 70 + bh], radius=bh // 2, fill=col)
            if r.tone == "alt" and g >= 1:
                pulse = 0.5 + 0.5 * math.sin((t - st) * 6)
                d.rounded_rectangle([66 - 5 * pulse, yy + 66 - 5 * pulse, 74 + bw + 5 * pulse,
                                     yy + 74 + bh + 5 * pulse], radius=bh // 2 + 6,
                                    outline=ORANGE, width=4)
            d.text((70 + bw + 20, yy + 70 + (bh - 54) // 2 - 8), txt, font=f_val,
                   fill=ORANGE if r.tone == "alt" else INK)
        # the difference badge, once every bar is drawn
        if self.it.economia and not self.it.is_strips:
            b = ease_back(prog(t, done_at + 0.1, 0.5))
            if b > 0:
                label = f"-{cd.pct(self.it.economia)}%"
                fb = _font("black", int(110 * max(0.3, b)))
                bw = text_w(d, label, fb) + 70
                x, yb = W - 70 - bw, min(y0 + len(rows) * slot + 10, 1200)
                d.rounded_rectangle([x, yb, x + bw, yb + fb.size + 40], radius=34, fill=ORANGE)
                d.text((x + 35, yb + 8), label, font=fb, fill=WHITE)
                d.text((70, yb + 30), "entre a opção mais\nbarata e a original", font=_font("semibold", 34),
                       fill=GREEN, spacing=8)
        return img

    # ---- 4: meaning (ring + counter) --------------------------------------
    def meaning(self, t: float, dur: float) -> Image.Image:
        img = Image.new("RGB", (W, H), GREEN)
        d = ImageDraw.Draw(img)
        pct_v = abs(self.it.economia or 0) if not self.it.is_strips else 0
        cx, cy, r = W // 2, 640, 280
        g = ease_out(prog(t, 0.2, 1.6))
        if pct_v:
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(20, 78, 56), width=44)
            d.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * pct_v / 100 * g,
                  fill=ORANGE, width=44)
            s = f"{cd.pct(pct_v * g)}%"
            fp = _font("black", 130)
            d.text((cx - text_w(d, s, fp) / 2, cy - 90), s, font=fp, fill=WHITE)
            fl = _font("semibold", 34)
            lab = "de diferença"
            d.text((cx - text_w(d, lab, fl) / 2, cy + 60), lab, font=fl, fill=MINT)
        # counter: R$ 0 -> the saving
        num = float(re.sub(r"[^\d,]", "", self.mean[0]).replace(",", ".") or 0)
        c = ease_out(prog(t, 0.6, 1.8))
        fm = _font("black", 118)
        txt = money(num * c) if self.mean[0].startswith("R$") else self.mean[0]
        y = cy + r + 110 if pct_v else 560
        d.text((cx - text_w(d, txt, fm) / 2, y), txt, font=fm, fill=ORANGE)
        fs = _font("semibold", 40)
        a = prog(t, 1.2, 0.6)
        for j, line in enumerate(wrap(d, self.mean[1], fs, W - 180)[:3]):
            col = tuple(int(GREEN[i] + (MINT[i] - GREEN[i]) * a) for i in range(3))
            d.text((cx - text_w(d, line, fs) / 2, y + 150 + j * 52), line, font=fs, fill=col)
        return img

    # ---- 5: care (photo + card) -------------------------------------------
    def care(self, t: float, dur: float) -> Image.Image:
        img = shade(self.kb[3].frame(t / max(dur, 1)), 150, 210)
        ov, d = layer()
        p = ease_back(prog(t, 0.15, 0.6))
        y = int(260 + 60 * (1 - p))
        al = int(245 * clamp(p * 1.5))
        d.rounded_rectangle([60, y, W - 60, y + 330], radius=36, fill=WHITE + (al,))
        cx, cy = 150, y + 110                              # medical cross icon
        d.ellipse([cx - 60, cy - 60, cx + 60, cy + 60], fill=ORANGE + (al,))
        d.rectangle([cx - 14, cy - 38, cx + 14, cy + 38], fill=WHITE + (al,))
        d.rectangle([cx - 38, cy - 14, cx + 38, cy + 14], fill=WHITE + (al,))
        ft = _font("black", 54)
        title = "Fita e aparelho: do mesmo sistema" if self.it.is_strips else "Trocar de marca?"
        d.text((240, y + 60), title, font=ft, fill=GREEN + (al,))
        fs = _font("semibold", 36)
        body = ("Quantas medições por dia, quem define é a equipe de saúde." if self.it.is_strips
                else "A decisão é sempre do médico.")
        for j, line in enumerate(wrap(d, body, fs, W - 330)[:2]):
            d.text((240, y + 140 + j * 46), line, font=fs, fill=INK + (al,))
        if self.it.avisos.get("exige_receita"):
            d.text((100, y + 250), "Vendido com receita médica", font=_font("regular", 30), fill=MUTED + (al,))
        paste_alpha(img, ov, 1.0)
        return img

    # ---- 6: close (app) -----------------------------------------------------
    def close(self, t: float, dur: float) -> Image.Image:
        img = Image.new("RGB", (W, H), GREEN)
        d = ImageDraw.Draw(img)
        # soft spotlight
        glow = Image.new("L", (W, H), 0)
        ImageDraw.Draw(glow).ellipse([W // 2 - 520, 300, W // 2 + 520, 1400], fill=70)
        glow = glow.filter(ImageFilter.GaussianBlur(120))
        img.paste(Image.new("RGB", (W, H), (20, 90, 62)), (0, 0), glow)
        d = ImageDraw.Draw(img)
        p = ease_out(prog(t, 0.0, 0.5))
        fh = _font("black", 62)
        head = "Veja todas as opções no app"
        d.text(((W - text_w(d, head, fh)) / 2, 180 + int(30 * (1 - p))), head, font=fh, fill=WHITE)
        if self.phone is not None:
            ph = self.phone
            scale = 0.82
            phs = ph.resize((int(ph.width * scale), int(ph.height * scale)), Image.LANCZOS)
            q = ease_back(prog(t, 0.25, 0.8))
            y = int(H + 50 - (H + 50 - 300) * q + (8 * math.sin(t * 2.2) if q >= 1 else 0))
            img.paste(phs, ((W - phs.width) // 2, y), phs)
        q2 = ease_out(prog(t, 0.9, 0.5))
        if q2 > 0:
            band_y = 1150
            d.rounded_rectangle([90, band_y, W - 90, band_y + 150], radius=40, fill=WHITE)
            x = 130
            if self.logo is not None:
                lg = self.logo.resize((int(self.logo.width * 0.8), int(self.logo.height * 0.8)), Image.LANCZOS)
                img.paste(lg, (x, band_y + 31), lg)
                x += lg.width + 24
            d.text((x, band_y + 38), "bemnamosca.com", font=_font("black", 52), fill=GREEN)
            d.text((130, band_y + 170), "Buscador de preços. A compra é feita na farmácia.",
                   font=_font("regular", 28), fill=MINT)
        return img


# --------------------------------------------------------------------------
# captions
# --------------------------------------------------------------------------
def caption_chunks(segs: list[Seg]) -> list[list[tuple[str, float, float]]]:
    chunks = []
    for s in segs:
        cur: list = []
        for w in s.words:
            if cur and (len(cur) >= 4 or w[1] - cur[-1][2] > 0.35
                        or re.search(r"[.,;:?!]$", cur[-1][0])):
                chunks.append(cur)
                cur = []
            cur.append(w)
        if cur:
            chunks.append(cur)
    return chunks


def draw_caption(img: Image.Image, chunks, t: float) -> None:
    cur = next((c for c in chunks if c[0][1] - 0.05 <= t <= c[-1][2] + 0.18), None)
    if not cur:
        return
    d = ImageDraw.Draw(img)
    f = _font("black", 66)
    words = [w[0] for w in cur]
    total = sum(text_w(d, w + " ", f) for w in words)
    while total > W - 120 and f.size > 40:
        f = _font("black", f.size - 4)
        total = sum(text_w(d, w + " ", f) for w in words)
    x = (W - total) / 2
    y = 1390
    pop = ease_back(prog(t, cur[0][1] - 0.05, 0.18))
    y += int(18 * (1 - pop))
    for w, s, e in cur:
        active = s - 0.03 <= t <= e + 0.05
        d.text((x, y), w, font=f, fill=ORANGE if active else WHITE, stroke_width=7,
               stroke_fill=(0, 0, 0))
        x += text_w(d, w + " ", f)


def comment_invite(cfg: Config, pkg: Path, meta: dict, last: str) -> str:
    """'Me conta nos comentários' after the closing question — but not on
    every video (user, 01/01/2027: a fixed formula reads as engagement bait
    to the platforms). At most one in every `campaign.comment_invite_every`
    videos, phrase rotated. Decided once per package and stored in meta."""
    if "convite" in meta:
        return meta["convite"]
    from .campaign import _history
    from .formats import INVITES
    hist = _history(cfg)
    every = int(cfg.get("campaign.comment_invite_every", 2))
    recent = [h.get("convite") for h in hist[-(every - 1):]] if every > 1 else []
    inv = ""
    if every > 0 and last.rstrip().endswith("?") and not any(recent):
        used = [h.get("convite") for h in hist if h.get("convite")]
        # least recently used: never used first, then the oldest use
        never = [x for x in INVITES if x not in used]
        inv = never[0] if never else min(INVITES, key=lambda x: max(i for i, u in enumerate(used) if u == x))
    meta["convite"] = inv
    (pkg / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  [video] convite para comentar: {inv or '(não neste vídeo)'}")
    return inv


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------
def build_audio(cfg: Config, segs: list[Seg], total: float, bounds: list[float], out: Path) -> Path:
    from .ffmpeg import ffmpeg_exe
    inputs, filters, mix = [], [], []
    for i, s in enumerate(segs):
        inputs += ["-i", str(s.audio)]
        filters.append(f"[{i}:a]adelay={int(s.start * 1000)}|{int(s.start * 1000)},volume=1.0[v{i}]")
        mix.append(f"[v{i}]")
    n = len(segs)
    music = cfg.path_of("assets/music/bed_upbeat_acoustic.mp3")
    if music.exists():
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        filters.append(f"[{n}:a]atrim=0:{total:.2f},volume=0.07,afade=t=in:d=1,"
                       f"afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5[m]")
        mix.append("[m]")
        n += 1
    wh = cfg.path_of("assets/sfx/whoosh.mp3")
    if wh.exists():
        for b in bounds:
            inputs += ["-i", str(wh)]
            ms = int(max(0, b - 0.25) * 1000)
            filters.append(f"[{n}:a]volume=0.28,adelay={ms}|{ms}[w{n}]")
            mix.append(f"[w{n}]")
            n += 1
    filters.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=longest,"
                   f"atrim=0:{total:.2f},alimiter=limit=0.95[a]")
    cmd = [ffmpeg_exe(), "-y", *inputs, "-filter_complex", ";".join(filters),
           "-map", "[a]", "-c:a", "aac", "-b:a", "192k", str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


def render(cfg: Config, pkg: Path) -> Path:
    from dotenv import load_dotenv
    from .ffmpeg import ffmpeg_exe
    load_dotenv()
    meta = json.loads((pkg / "meta.json").read_text(encoding="utf-8"))
    c = meta["conteudo"]
    data, items = cd.week_items(cfg, refresh=False)
    it = next(i for i in items if i.id == meta["id"])
    d = str(data.get("gerado_em") or "")[:10].split("-")
    date_label = f"{d[2]}/{d[1]}/{d[0]}" if len(d) == 3 else ""
    work = pkg / "video"
    work.mkdir(exist_ok=True)

    imgs = images(cfg, it, c, work)
    print(f"  [video] imagens: {sum(1 for x in imgs if x)}/4 geradas")
    falas = list(c["roteiro"])
    inv = comment_invite(cfg, pkg, meta, falas[-1])
    if inv:
        falas[-1] = falas[-1].rstrip() + " " + inv
    segs = voice(cfg, falas, work)
    total = segs[-1].start + segs[-1].dur + TAIL
    # scene i runs from its speech start (minus half the gap) to the next one
    starts = [0.0] + [s.start - GAP / 2 for s in segs[1:]]
    ends = starts[1:] + [total]
    bounds = starts[1:]
    sc = Scenes(cfg, it, c, imgs, date_label, segs)
    draw = [sc.hook, sc.context, sc.prices, sc.meaning, sc.care, sc.close]
    chunks = caption_chunks(segs)

    def scene_frame(i: int, t: float) -> Image.Image:
        return draw[i](t - segs[i].start + (0.0 if i else segs[0].start),
                       ends[i] - starts[i])

    audio = build_audio(cfg, segs, total, bounds, work / "audio.m4a")
    out = pkg / "video.mp4"
    cmd = [ffmpeg_exe(), "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", str(audio), "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    n = int(total * FPS)
    for f in range(n):
        t = f / FPS
        i = max(k for k in range(len(starts)) if starts[k] <= t)
        frame = scene_frame(i, t)
        # crossfade into the next scene around each boundary
        if i + 1 < len(starts) and t > ends[i] - TR / 2:
            a = ease_out((t - (ends[i] - TR / 2)) / (TR / 2)) * 0.5
            frame = Image.blend(frame, scene_frame(i + 1, t), a)
        elif i > 0 and t < starts[i] + TR / 2:
            a = 0.5 + 0.5 * ease_out((t - starts[i]) / (TR / 2))
            frame = Image.blend(scene_frame(i - 1, t), frame, a)
        draw_caption(frame, chunks, t)
        dd = ImageDraw.Draw(frame)
        dd.rectangle([0, 0, int(W * t / total), 8], fill=ORANGE)       # progress
        proc.stdin.write(frame.tobytes())
        if f % (FPS * 10) == 0:
            print(f"  [video] {t:.0f}s / {total:.0f}s")
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg falhou ao codificar o vídeo")
    print(f"  [video] pronto: {out} ({total:.1f}s)")
    return out
