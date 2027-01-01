"""Images for the price campaign ("Radar de preços").

Deliberately unlike the daily carousel (stock photo + shouting caps): the
campaign sells DATA, so it looks like a data card — brand colours, a bar
chart of real prices, plain sentences. Nothing is ever cut: every text block
is fitted by shrinking the font, and a block that still does not fit raises
NoFit instead of being truncated, so the caller can shorten the text.

Sizes: 1080x1350 (4:5) for carousel and single post, 1080x1920 for the video
frames, with the Shorts/Reels safe zone kept clear of text.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from .campaign_data import Item, brl, full_name, pct, who
from .config import Config
from .linkedin_card import GREEN, INK, MINT, MUTED, ORANGE, PAPER, _font

LINE = (222, 218, 209)
BAR = (28, 110, 80)
BAR_REF = (150, 160, 154)
WHITE = (255, 255, 255)
SEAL = "Buscador de preços. A compra é feita na farmácia."
THEME = {"canetas": ("CANETAS", (214, 110, 40)), "diabetes": ("DIABETES", (38, 112, 170)),
         "câncer": ("ONCOLOGIA", (106, 84, 160))}


class NoFit(Exception):
    """A text block does not fit even at the smallest allowed size."""


# --------------------------------------------------------------------------
# text helpers
# --------------------------------------------------------------------------
def wrap(d: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    out: list[str] = []
    for para in str(text).split("\n"):
        line = ""
        for word in para.split():
            trial = f"{line} {word}".strip()
            if d.textlength(trial, font=font) <= max_w or not line:
                line = trial
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


@dataclass
class Block:
    font: object
    lines: list[str]
    lh: int

    @property
    def h(self) -> int:
        return self.lh * len(self.lines)


def fit(d, text: str, kind: str, size: int, min_size: int, max_w: int,
        max_h: int, spacing: float = 1.22) -> Block:
    while size >= min_size:
        f = _font(kind, size)
        lines = wrap(d, text, f, max_w)
        lh = int(size * spacing)
        if lh * len(lines) <= max_h and all(d.textlength(l, font=f) <= max_w for l in lines):
            return Block(f, lines, lh)
        size -= 2
    raise NoFit(f"'{text[:40]}…' não coube em {max_w}x{max_h}")


def draw_block(d, b: Block, x: int, y: int, fill, align: str = "left", w: int = 0) -> int:
    for i, line in enumerate(b.lines):
        lx = x
        if align == "center":
            lx = x + (w - d.textlength(line, font=b.font)) // 2
        d.text((lx, y + i * b.lh), line, font=b.font, fill=fill)
    return y + b.h


def chip(d, x: int, y: int, text: str, fg, bg, size: int = 24) -> int:
    f = _font("bold", size)
    tw = d.textlength(text, font=f)
    d.rounded_rectangle([x, y, x + tw + 2 * int(size * 0.7), y + int(size * 1.75)],
                        radius=int(size * 0.5), fill=bg)
    d.text((x + int(size * 0.7), y + int(size * 0.3)), text, font=f, fill=fg)
    return int(x + tw + 2 * int(size * 0.7))


def logo(cfg: Config, height: int) -> Image.Image | None:
    p = cfg.path_of(str(cfg.get("media.watermark", "img-channel/logo/bemNamosc4_v2.png")))
    if not p.exists():
        return None
    with Image.open(p) as lg:
        lg = lg.convert("RGBA")
        return lg.resize((int(lg.width * height / lg.height), height), Image.LANCZOS)


# --------------------------------------------------------------------------
# rows: what the chart shows
# --------------------------------------------------------------------------
@dataclass
class Row:
    label: str
    sub: str
    value: float
    text: str
    tone: str = "normal"      # normal · alt · ref


def rows_for(it: Item, limit: int = 6) -> tuple[list[Row], int]:
    """(rows, how many more exist). Cheapest first; the reference always in."""
    if it.is_strips:
        sis = sorted(it.sistemas, key=lambda s: s["mes_3_testes_dia"])
        cheap_meter = min((s for s in sis if s.get("aparelho_mais_barato")),
                          key=lambda s: s["aparelho_mais_barato"], default=None)
        pick = sis[:limit - 1]
        if cheap_meter and cheap_meter not in pick:
            pick.append(cheap_meter)
        else:
            pick = sis[:limit]
        rows = []
        for s in pick:
            ap = f" · aparelho {brl(s['aparelho_mais_barato'])}" if s.get("aparelho_mais_barato") else ""
            rows.append(Row(s["sistema"], f"fita {brl(s['preco_por_fita'])}{ap}",
                            s["mes_3_testes_dia"], f"{brl(s['mes_3_testes_dia'])}/mês",
                            "alt" if s is sis[0] else "ref" if s is cheap_meter else "normal"))
        return rows, len(sis) - len(pick)
    if len(it.products) == 1 and it.siblings:
        p = it.products[0]
        doses = [(it.comparacao, p.price, p.trend)] + [
            # the row shows the reference brand's price, so only its own trend
            (s["comparacao"], s["referencia"], s.get("referencia_tendencia")) for s in it.siblings
            if s.get("referencia")]
        doses.sort(key=lambda x: x[1])
        rows = []
        for comp, price, tr in doses[:limit]:
            trend = f" · {'-' if tr < 0 else '+'}{pct(tr)}% desde out." if tr is not None and abs(tr) >= 1 else ""
            name = p.name if comp == it.comparacao else next(
                (s.get("referencia_nome") for s in it.siblings if s["comparacao"] == comp), "") or p.name
            rows.append(Row(comp.split(" — ")[0], f"{name}{trend}", price, brl(price),
                            "alt" if comp == it.comparacao else "normal"))
        return rows, max(0, len(doses) - limit)
    prods = list(it.products)
    chosen = prods[:limit]
    if it.ref and it.ref not in chosen:
        chosen = prods[:limit - 1] + [it.ref]
    chosen.sort(key=lambda p: p.price)
    rows = [Row(full_name(p), f"{who(p)} · {p.chains} redes", p.price,
                ("cerca de " if p.wide_range else "") + brl(p.price),
                "alt" if p.is_alt else "ref" if p.is_ref else "normal") for p in chosen]
    return rows, len(prods) - len(chosen)


# --------------------------------------------------------------------------
# frame
# --------------------------------------------------------------------------
class Frame:
    def __init__(self, cfg: Config, it: Item, w: int, h: int, bg, index: int, total: int,
                 date_label: str):
        self.cfg, self.it, self.w, self.h = cfg, it, w, h
        self.img = Image.new("RGB", (w, h), bg)
        self.d = ImageDraw.Draw(self.img)
        self.m = int(w * 0.067)
        vertical = h / w > 1.5
        # Shorts/Reels draw the title, buttons and caption over the edges.
        self.top = int(h * (0.11 if vertical else 0.045))
        self.bottom = h - int(h * (0.20 if vertical else 0.04))
        self.index, self.total, self.date_label = index, total, date_label
        self.dark = bg == GREEN

    @property
    def inner(self) -> int:
        return self.w - 2 * self.m

    def header(self) -> int:
        name, color = THEME.get(self.it.tema, (self.it.tema.upper(), ORANGE))
        x = chip(self.d, self.m, self.top, "RADAR DE PREÇOS",
                 GREEN if self.dark else WHITE, WHITE if self.dark else GREEN)
        chip(self.d, x + 12, self.top, name, WHITE, color)
        if self.total > 1:
            f = _font("semibold", 24)
            t = f"{self.index}/{self.total}"
            self.d.text((self.w - self.m - self.d.textlength(t, font=f), self.top + 8), t,
                        font=f, fill=MINT if self.dark else MUTED)
        return self.top + 72

    def footer(self) -> int:
        """Logo + domain + seal; returns the y where the footer starts."""
        top = self.bottom - 70
        fg = WHITE if self.dark else GREEN
        lg = logo(self.cfg, 54)
        x = self.m
        if lg is not None:
            if self.dark:
                pad = 8
                self.d.rounded_rectangle([x, top + 4, x + lg.width + 2 * pad, top + 4 + lg.height + 2 * pad],
                                         radius=12, fill=WHITE)
                self.img.paste(lg, (x + pad, top + 4 + pad), lg)
                x += lg.width + 2 * pad + 20
            else:
                self.img.paste(lg, (x, top + 8), lg)
                x += lg.width + 20
        self.d.text((x, top + 12), "bemnamosca.com", font=_font("bold", 28), fill=fg)
        f = _font("regular", 19)
        self.d.text((x, top + 46), SEAL, font=f, fill=MINT if self.dark else MUTED)
        if not self.dark:
            self.d.line([self.m, top - 14, self.w - self.m, top - 14], fill=LINE, width=2)
        return top - 24

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.img.save(path, "JPEG", quality=93, subsampling=0)
        return path


def bars(fr: Frame, rows: list[Row], more: int, y: int, y_max: int) -> int:
    """Horizontal bar chart. Each row: label line, then bar with the price."""
    d, m, inner = fr.d, fr.m, fr.inner
    n = len(rows) + (1 if more else 0)
    slot = min(205, (y_max - y) // max(1, n))
    if slot < 84:
        raise NoFit("linhas demais para o gráfico")
    top_v = max(r.value for r in rows)
    f_lab = _font("bold", max(24, min(42, int(slot * 0.24))))
    f_sub = _font("regular", max(18, min(27, int(slot * 0.15))))
    f_val = _font("bold", max(24, min(40, int(slot * 0.22))))
    for r in rows:
        color = ORANGE if r.tone == "alt" else BAR_REF if r.tone == "ref" else BAR
        lab = r.label
        while d.textlength(lab, font=f_lab) > inner * 0.62 and len(lab) > 8:
            f_lab = _font("bold", f_lab.size - 2)
        d.text((m, y), lab, font=f_lab, fill=INK)
        sub_x = m + d.textlength(lab, font=f_lab) + 14
        sub_f = f_sub
        while sub_x + d.textlength(r.sub, font=sub_f) > m + inner and sub_f.size > 14:
            sub_f = _font("regular", sub_f.size - 1)
        if sub_x + d.textlength(r.sub, font=sub_f) > m + inner:
            raise NoFit(f"rótulo longo demais: {r.label}")
        d.text((sub_x, y + (f_lab.size - sub_f.size) * 0.7), r.sub, font=sub_f, fill=MUTED)
        by = y + int(f_lab.size * 1.55)
        bh = max(22, min(46, int(slot * 0.26)))
        val_w = d.textlength(r.text, font=f_val)
        span = inner - val_w - 18
        bw = max(12, int(span * r.value / top_v))
        d.rounded_rectangle([m, by, m + bw, by + bh], radius=bh // 2, fill=color)
        d.text((m + bw + 14, by + (bh - f_val.size) // 2 - 4), r.text, font=f_val,
               fill=ORANGE if r.tone == "alt" else INK)
        y += slot
    if more:
        d.text((m, y + 4), f"+ {more} outras opções no app", font=_font("semibold", 24), fill=MUTED)
        y += 44
    return y


# --------------------------------------------------------------------------
# carousel / video slides
# --------------------------------------------------------------------------
def _stat_block(fr: Frame, number: str, meaning: str, y: int, y_max: int, big: int,
                color=ORANGE, sub_color=INK) -> int:
    d = fr.d
    nb = fit(d, number, "black", big, 60, fr.inner, int((y_max - y) * 0.55), 1.05)
    y = draw_block(d, nb, fr.m, y, color) + int(nb.font.size * 0.12)
    mb = fit(d, meaning, "semibold", 42, 22, fr.inner, y_max - y - 10, 1.28)
    return draw_block(d, mb, fr.m, y, sub_color)


def slide_cover(fr: Frame, c: dict, stat: tuple[str, str]) -> None:
    y = fr.header() + 30
    foot = fr.footer()
    d = fr.d
    avail = foot - y
    hb = fit(d, c["gancho"], "black", 88, 48, fr.inner, int(avail * 0.46), 1.12)
    y = draw_block(d, hb, fr.m, y, WHITE) + 26
    d.rectangle([fr.m, y, fr.m + 140, y + 8], fill=ORANGE)
    y += 44
    _stat_block(fr, stat[0], stat[1], y, foot - 60, 200, ORANGE, MINT)
    d.text((fr.w - fr.m - 210, foot - 46), "arraste para ver  >", font=_font("semibold", 24), fill=MINT)


def slide_text(fr: Frame, title: str, body: str, source: str = "") -> None:
    y = fr.header() + 30
    foot = fr.footer()
    d = fr.d
    tb = fit(d, title, "black", 64, 40, fr.inner, 240, 1.12)
    y = draw_block(d, tb, fr.m, y, GREEN) + 18
    d.rectangle([fr.m, y, fr.m + 110, y + 7], fill=ORANGE)
    y += 40
    src_h = 60 if source else 0
    bb = fit(d, body, "regular", 56, 26, fr.inner, foot - y - src_h - 20, 1.38)
    y = draw_block(d, bb, fr.m, y, INK)
    if source:
        sb = fit(d, f"Fonte: {source}", "semibold", 24, 16, fr.inner, 64)
        draw_block(d, sb, fr.m, foot - sb.h - 8, MUTED)


def slide_prices(fr: Frame, title: str) -> None:
    y = fr.header() + 30
    foot = fr.footer()
    d = fr.d
    tb = fit(d, title, "black", 58, 36, fr.inner, 170, 1.12)
    y = draw_block(d, tb, fr.m, y, GREEN) + 10
    note = ("custo por mês com 3 testes ao dia · mediana entre redes" if fr.it.is_strips
            else "mediana entre redes de farmácia") + f" · {fr.date_label}"
    nb = fit(d, note, "regular", 24, 17, fr.inner, 70)
    y = draw_block(d, nb, fr.m, y, MUTED) + 34
    for limit in (6, 5, 4):
        rows, more = rows_for(fr.it, limit)
        try:
            bars(fr, rows, more, y, foot - 10)
            return
        except NoFit:
            d.rectangle([0, y, fr.w, foot - 10], fill=PAPER)
    raise NoFit("gráfico de preços")


def slide_meaning(fr: Frame, number: str, number_sub: str, body: str) -> None:
    y = fr.header() + 30
    foot = fr.footer()
    d = fr.d
    y = _stat_block(fr, number, number_sub, y + 20, y + int((foot - y) * 0.46), 170, ORANGE, GREEN) + 40
    d.line([fr.m, y, fr.w - fr.m, y], fill=LINE, width=2)
    bb = fit(d, body, "regular", 56, 26, fr.inner, foot - y - 60, 1.38)
    draw_block(d, bb, fr.m, y + 40, INK)


def slide_care(fr: Frame, points: list[str]) -> None:
    y = fr.header() + 30
    foot = fr.footer()
    d = fr.d
    tb = fit(d, "Antes de qualquer troca", "black", 64, 40, fr.inner, 170, 1.12)
    y = draw_block(d, tb, fr.m, y, GREEN) + 46
    room = (foot - y - 10) // max(1, len(points))
    for p in points:
        d.ellipse([fr.m, y + 10, fr.m + 26, y + 36], fill=ORANGE)
        pb = fit(d, p, "regular", 48, 22, fr.inner - 50, room - 24, 1.32)
        y = draw_block(d, pb, fr.m + 50, y, INK) + 28


def slide_close(fr: Frame, c: dict) -> None:
    y = fr.header() + 30
    foot = fr.footer()
    d = fr.d
    avail = foot - y
    hb = fit(d, c["fecho"], "black", 84, 42, fr.inner, int(avail * 0.46), 1.14)
    y = draw_block(d, hb, fr.m, y + 20, WHITE) + 30
    d.rectangle([fr.m, y, fr.m + 140, y + 8], fill=ORANGE)
    y += 50
    qb = fit(d, c["pergunta"], "semibold", 54, 26, fr.inner, foot - y - 40, 1.3)
    draw_block(d, qb, fr.m, y, MINT)


def care_points(it: Item) -> list[str]:
    if it.is_strips:
        return ["Fita e aparelho precisam ser do mesmo sistema: uma marca não serve na outra.",
                "Quantas medições por dia quem define é a equipe de saúde.",
                "Preço é a mediana entre redes de farmácia; cada loja e cada dia podem variar."]
    pts = []
    if it.avisos.get("troca_de_marca_so_com_medico", True):
        pts.append("Mesmo princípio ativo não quer dizer troca livre: dose e indicação podem "
                   "mudar. A decisão é do médico.")
    if it.avisos.get("exige_receita"):
        pts.append("É um medicamento vendido com receita médica.")
    pts.append("Preço é a mediana entre redes de farmácia; cada loja e cada dia podem variar.")
    return pts


def meaning_stat(it: Item) -> tuple[str, str]:
    if it.is_strips:
        sis = sorted(it.sistemas, key=lambda s: s["mes_3_testes_dia"])
        cheap = min((s for s in sis if s.get("aparelho_mais_barato")),
                    key=lambda s: s["aparelho_mais_barato"], default=None)
        if cheap and cheap is not sis[0]:
            return (brl(cheap["mes_3_testes_dia"] - sis[0]["mes_3_testes_dia"]),
                    f"a mais por mês com o aparelho mais barato ({cheap['sistema']}), "
                    f"com 3 testes ao dia")
        return (brl(sis[-1]["mes_3_testes_dia"] - sis[0]["mes_3_testes_dia"]),
                "de diferença por mês entre o sistema mais caro e o mais barato")
    if it.ref and it.alt and it.alt is not it.ref:
        per = "por mês" if "mês" in it.unidade else "por caixa" if "caixa" in it.unidade else "por caneta"
        return (brl(it.ref.price - it.alt.price), f"a menos {per} com {full_name(it.alt)}, "
                                                  f"frente a {it.ref.name}")
    trends = [p for p in it.products if p.trend is not None]
    if trends:
        p = min(trends, key=lambda p: p.trend)
        return (f"-{pct(p.trend)}%", f"{p.name}, {it.comparacao}, desde 1º de outubro")
    p = it.products[0]
    return (brl(p.price), f"{full_name(p)}, {it.comparacao}")


def render_slides(cfg: Config, it: Item, c: dict, stat: tuple[str, str], out: Path,
                  w: int, h: int, date_label: str, prefix: str = "slide") -> list[Path]:
    """The six frames. Raises NoFit (with which slide) so the caller can ask
    for shorter text instead of shipping a cut sentence."""
    total = 6
    specs = [
        (GREEN, lambda fr: slide_cover(fr, c, stat)),
        (PAPER, lambda fr: slide_text(fr, c["contexto_titulo"], c["contexto"], c.get("fonte", ""))),
        (PAPER, lambda fr: slide_prices(fr, c["precos_titulo"])),
        (PAPER, lambda fr: slide_meaning(fr, *meaning_stat(it), c["significado"])),
        (PAPER, lambda fr: slide_care(fr, care_points(it))),
        (GREEN, lambda fr: slide_close(fr, c)),
    ]
    paths = []
    for i, (bg, draw) in enumerate(specs, 1):
        fr = Frame(cfg, it, w, h, bg, i, total, date_label)
        try:
            draw(fr)
        except NoFit as exc:
            raise NoFit(f"slide {i}: {exc}") from None
        paths.append(fr.save(out / f"{prefix}_{i}.jpg"))
    return paths


# --------------------------------------------------------------------------
# single post: everything on one image, nothing cut
# --------------------------------------------------------------------------
def render_single(cfg: Config, it: Item, c: dict, stat: tuple[str, str], out: Path,
                  date_label: str, w: int = 1080, h: int = 1350) -> Path:
    last: Exception | None = None
    for scale, limit in ((1.35, 7), (1.25, 7), (1.15, 7), (1.05, 7), (1.0, 7), (0.92, 7),
                         (0.86, 6), (0.8, 6), (0.8, 5), (0.74, 5), (0.74, 4)):
        try:
            return _single(cfg, it, c, stat, out, date_label, w, h, scale, limit)
        except NoFit as exc:
            last = exc
    raise NoFit(f"post único: {last}")


def _single(cfg, it, c, stat, out, date_label, w, h, s, limit) -> Path:
    fr = Frame(cfg, it, w, h, PAPER, 1, 1, date_label)
    d, m, inner = fr.d, fr.m, fr.inner
    # Header band sized to its own text, so the table gets the rest.
    y0 = fr.top + 72 + 18
    hb = fit(d, c["gancho"], "black", int(62 * s), 34, inner, int(h * 0.17), 1.1)
    sb = fit(d, f"{stat[0]} {stat[1]}", "semibold", int(30 * s), 18, inner, int(h * 0.09), 1.25)
    band_h = y0 + hb.h + 14 + sb.h + 34
    d.rectangle([0, 0, w, band_h], fill=GREEN)
    fr.dark = True
    fr.header()
    fr.dark = False
    y = draw_block(d, hb, m, y0, WHITE) + 14
    draw_block(d, sb, m, y, (255, 196, 150))
    foot = fr.footer()
    y = band_h + 30
    cb = fit(d, c["contexto_curto"], "regular", int(30 * s), 18, inner, int(150 * s) + 40, 1.32)
    y = draw_block(d, cb, m, y, INK) + 22
    rows, more = rows_for(it, limit)
    title = ("Custo por mês, 3 testes ao dia" if it.is_strips else f"Preço, {it.comparacao}") \
        + f" · mediana entre redes · {date_label}"
    tb = fit(d, title, "bold", int(24 * s), 15, inner, 64)
    y = draw_block(d, tb, m, y, GREEN) + 10
    f_lab = _font("bold", int(27 * s))
    f_sub = _font("regular", int(20 * s))
    f_val = _font("bold", int(28 * s))
    rh = int(f_lab.size * 1.15 + f_sub.size * 1.3 + 12)
    need_rows = rh * len(rows) + (34 if more else 0)
    mean = f"{meaning_stat(it)[0]} {meaning_stat(it)[1]}."
    care = care_points(it)[0]
    mb = fit(d, mean, "bold", int(27 * s), 16, inner, int(110 * s))
    kb = fit(d, care, "regular", int(22 * s), 14, inner, int(100 * s))
    if y + need_rows + 20 + mb.h + 14 + kb.h > foot:
        raise NoFit("conteúdo maior que a imagem")
    for r in rows:
        val_w = d.textlength(r.text, font=f_val)
        max_lab = inner - val_w - 24
        lab_f = f_lab
        while d.textlength(r.label, font=lab_f) > max_lab and lab_f.size > 15:
            lab_f = _font("bold", lab_f.size - 1)
        sub_f = f_sub
        while d.textlength(r.sub, font=sub_f) > max_lab and sub_f.size > 13:
            sub_f = _font("regular", sub_f.size - 1)
        if d.textlength(r.label, font=lab_f) > max_lab or d.textlength(r.sub, font=sub_f) > max_lab:
            raise NoFit(f"linha longa: {r.label}")
        if r.tone == "alt":
            d.rounded_rectangle([m - 14, y - 6, w - m + 14, y + rh - 8], radius=12, fill=(253, 232, 218))
        d.text((m, y), r.label, font=lab_f, fill=INK)
        d.text((m, y + int(lab_f.size * 1.15)), r.sub, font=sub_f, fill=MUTED)
        d.text((w - m - val_w, y + 6), r.text, font=f_val,
               fill=ORANGE if r.tone == "alt" else MUTED if r.tone == "ref" else INK)
        y += rh
        d.line([m, y - 6, w - m, y - 6], fill=LINE, width=1)
    if more:
        d.text((m, y), f"+ {more} outras opções no app", font=_font("semibold", int(21 * s)), fill=MUTED)
        y += 34
    y += 14
    y = draw_block(d, mb, m, y, GREEN) + 12
    draw_block(d, kb, m, y, MUTED)
    return fr.save(out / "post_unico.jpg")
