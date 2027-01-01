"""Data for the price campaign, read from the PRIVATE repo bemnamosca-campaign-data.

This channel's repo is PUBLIC, so nothing read here is ever written inside
the repo tree: the local copy lives in output/campanha/ (git-ignored) and no
product list is printed in full (the data README asks the same of CI logs).

Everything a post says about a price comes from this module, formatted by
code. The LLM never computes or copies a price on its own: it gets these
strings, and the checks in campaign.py reject any number that is not here.
"""
from __future__ import annotations

import html
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config

REPO = "dwoloszin/bemnamosca-campaign-data"


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------
def campaign_dir(cfg: Config) -> Path:
    d = cfg.output_dir / "campanha"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _fetch(path: str) -> dict | None:
    import requests
    token = os.getenv("CAMPAIGN_DATA_TOKEN", "").strip()
    if not token:
        print("  [campanha] CAMPAIGN_DATA_TOKEN ausente — usando a cópia local")
        return None
    try:
        r = requests.get(f"https://api.github.com/repos/{REPO}/contents/{path}",
                         headers={"Authorization": f"Bearer {token}",
                                  "Accept": "application/vnd.github.raw+json"},
                         timeout=30)
        r.raise_for_status()
        return r.json()
    except Exception as exc:  # noqa: BLE001 — never echo the request (token)
        print(f"  [campanha] falha ao baixar {path}: {type(exc).__name__}")
        return None


def load(cfg: Config, path: str = "semana/latest.json", refresh: bool = True) -> dict:
    """Fresh copy from GitHub when possible, the last local copy otherwise."""
    cache = campaign_dir(cfg) / "dados" / path
    data = _fetch(path) if refresh else None
    if data is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return data
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    raise RuntimeError(f"sem dados da campanha ({path}): nem GitHub nem cópia local")


# --------------------------------------------------------------------------
# model
# --------------------------------------------------------------------------
def fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s).lower())
                   if not unicodedata.combining(c))


def brl(v: float, cents: bool = True) -> str:
    """R$ 1.234,56 — the one and only way a price is written."""
    s = f"{v:,.2f}" if cents else f"{round(v):,}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def pct(v: float) -> str:
    s = f"{abs(v):.1f}".replace(".", ",")
    return s[:-2] if s.endswith(",0") else s


_MAKERS = ["EMS", "Eurofarma", "Medley", "Aché", "Cristália", "Sun Pharma", "Germed",
           "Medquímica", "Nova Química", "Natcofarma", "Dr. Reddy's", "Accord", "Blau",
           "Bergamo", "Althaia", "Bracepharma", "Neo Química", "Sandoz", "Teva",
           "Libbs", "Biomm", "Novo Nordisk", "Eli Lilly", "AstraZeneca", "Novartis",
           "Boehringer", "Takeda", "Merck", "Roche", "Pfizer", "Zydus", "Hypera"]
_MAKER_ALIASES = {"ems": "EMS", "dr reddys": "Dr. Reddy's", "dr. reddys": "Dr. Reddy's",
                  "doctor reddy": "Dr. Reddy's", "medquimica": "Medquímica",
                  "cristalia": "Cristália", "ache": "Aché", "nova quimica": "Nova Química",
                  "suprabio": "Althaia", "astrazeneca": "AstraZeneca",
                  "schering-plough": "MSD", "schering plough": "MSD"}


def _maker(raw_maker: str, produto: str) -> str:
    text = fold(f"{produto} {raw_maker}").replace("’", "'")
    for alias, name in _MAKER_ALIASES.items():
        if alias in text:
            return name
    for m in _MAKERS:
        if fold(m).replace("’", "'") in text:
            return m
    m = (raw_maker or "").strip()
    return m.upper() if len(m) <= 3 else m.title()


@dataclass
class Product:
    name: str                 # what the post prints: "Jardiance", "Genérico EMS", "Ozivy"
    maker: str
    kind: str                 # referência · genérico · genérico/similar · outra marca
    price: float
    p25: float | None
    p75: float | None
    chains: int
    var90: float | None
    chains90: int
    since: str
    ean: str
    is_ref: bool = False
    is_alt: bool = False
    pack: str = ""            # "(2 canetas)" and the like, kept from the data

    @property
    def kind_label(self) -> str:
        return {"referência": "marca original", "genérico": "genérico",
                "genérico/similar": "similar", "outra marca": "outra marca"}.get(self.kind, self.kind)

    @property
    def wide_range(self) -> bool:
        """p75 more than 1.6x p25: say "cerca de", never the exact figure."""
        return bool(self.p25 and self.p75 and self.p75 > 1.6 * self.p25)

    @property
    def trend(self) -> float | None:
        """Only a trend with 3+ chains behind it (data README rule)."""
        return self.var90 if self.var90 is not None and self.chains90 >= 3 else None


@dataclass
class Item:
    id: str
    tema: str
    principio: str
    comparacao: str
    unidade: str
    products: list[Product]
    ref: Product | None
    alt: Product | None
    economia: float | None
    destaques: list[str]
    avisos: dict
    sistemas: list[dict] = field(default_factory=list)
    siblings: list[dict] = field(default_factory=list)   # other doses, same ingredient
    week: str = ""

    @property
    def label(self) -> str:
        p = self.principio
        return p if p[:1].isupper() else p.capitalize()

    @property
    def is_strips(self) -> bool:
        return bool(self.sistemas)

    @property
    def sensitive(self) -> bool:
        """Weight-loss pens: the topic Meta and TikTok watch most closely."""
        return self.tema == "canetas"


def _display_name(p: dict, principio: str, tema: str) -> tuple[str, str]:
    produto = html.unescape(str(p.get("produto") or p.get("marca") or "")).strip()
    maker = _maker(str(p.get("fabricante") or ""), produto)
    if p.get("marca"):                                  # pens carry a clean brand
        m = re.match(r"^(.*?)\s*(\(.+\))\s*$", p["marca"])
        return (m[1], m[2]) if m else (p["marca"], "")
    first = re.split(r"[\s(]", produto, 1)[0].strip(" -–")
    tipo = p.get("tipo", "")
    if tipo == "referência":
        return first.title() if first.isupper() else first, ""
    fp = fold(first)
    if fp and not fold(principio).startswith(fp) and fp not in ("mesilato", "citrato", "emp",
                                                        "cloridrato", "imatinibe"):
        return (first.title() if first.isupper() else first), ""
    return (f"Genérico {maker}" if tipo == "genérico" else f"{principio.capitalize()} {maker}"), ""


def _product(p: dict, g: dict) -> Product:
    name, pack = _display_name(p, g["principio_ativo"], g["tema"])
    return Product(
        name=name, maker=_maker(str(p.get("fabricante") or ""), str(p.get("produto") or "")),
        kind=p.get("tipo", ""), price=float(p["preco_mediano"]),
        p25=p.get("faixa_p25"), p75=p.get("faixa_p75"), chains=int(p.get("redes") or 0),
        var90=p.get("var_90d_pct"), chains90=int(p.get("redes_90d") or 0),
        since=p.get("visto_desde", ""), ean=str(p.get("ean") or ""),
        is_ref=str(p.get("ean")) == str(g.get("referencia_ean")),
        is_alt=str(p.get("ean")) == str(g.get("alternativa_ean")), pack=pack)


def _ean_ok(e: str) -> bool:
    if not e.isdigit() or len(e) not in (8, 13):
        return False
    d = [int(c) for c in e]
    body = d[:-1][::-1]
    return (10 - sum(x * (3 if i % 2 == 0 else 1) for i, x in enumerate(body)) % 10) % 10 == d[-1]


def to_item(g: dict, pool: dict | None = None, week: str = "") -> Item:
    """One group as the posts see it: comparable products only, cheapest first.

    Dropped here, whatever the source says: products with comparavel=false
    (fewer than 3 chains after the outlier cut) and EANs that fail the check
    digit. Both are unfit for a headline (data README)."""
    prods = [_product(p, g) for p in g.get("produtos", [])
             if p.get("comparavel", True) and _ean_ok(str(p.get("ean") or ""))
             and p.get("preco_mediano")]
    prods.sort(key=lambda p: p.price)
    # One line per name: two Forxiga boxes side by side read as a typo. Keep
    # the reference/alternative box, else the one sold in the most chains.
    best: dict[str, Product] = {}
    for p in prods:
        key = fold(p.name + p.pack)
        cur = best.get(key)
        if cur is None or (p.is_ref or p.is_alt, p.chains) > (cur.is_ref or cur.is_alt, cur.chains):
            best[key] = p
    prods = sorted(best.values(), key=lambda p: p.price)
    ref = next((p for p in prods if p.is_ref), None)
    alt = next((p for p in prods if p.is_alt), None)
    siblings = []
    for og in (pool or {}).get("grupos", []):
        if og.get("principio_ativo") == g["principio_ativo"] and og.get("id") != g.get("id"):
            sp = [_product(p, og) for p in og.get("produtos", []) if p.get("comparavel", True)]
            # a trend belongs to one product, never to the whole group
            ref_p = next((p for p in sp if p.is_ref), None)
            moved = min((p for p in sp if p.trend is not None), key=lambda p: p.trend, default=None)
            siblings.append({"comparacao": pretty_comparison(og["comparacao"]),
                             "referencia": og.get("preco_referencia"),
                             "referencia_nome": ref_p.name if ref_p else "",
                             "referencia_tendencia": ref_p.trend if ref_p else None,
                             "tendencia": moved.trend if moved else None,
                             "tendencia_produto": moved.name if moved else ""})
    return Item(id=g.get("id") or fold(g["principio_ativo"]).replace(" ", "-"),
                tema=g["tema"], principio=g["principio_ativo"], comparacao=pretty_comparison(g["comparacao"]),
                unidade=g.get("unidade_de_preco", ""), products=prods, ref=ref, alt=alt,
                economia=g.get("economia_pct"), destaques=list(g.get("destaques") or []),
                avisos=dict(g.get("avisos") or {}), sistemas=list(g.get("sistemas") or []),
                siblings=siblings, week=week)


def week_items(cfg: Config, refresh: bool = True) -> tuple[dict, list[Item]]:
    week = load(cfg, "semana/latest.json", refresh)
    try:
        pool = load(cfg, "pool/latest.json", refresh)
    except RuntimeError:
        pool = None
    items = [to_item(g, pool, week.get("semana", "")) for g in week.get("itens", [])]
    return week, [i for i in items if i.is_strips or len(i.products) >= 1]


# --------------------------------------------------------------------------
# the facts a post may state
# --------------------------------------------------------------------------
def _strips_facts(it: Item) -> list[str]:
    rows = sorted(it.sistemas, key=lambda s: s["mes_3_testes_dia"])
    lines = ["Custo das fitas de glicose, por sistema (fita + aparelho da mesma marca), "
             "mediana entre redes:"]
    for s in rows:
        ap = f"; aparelho a partir de {brl(s['aparelho_mais_barato'])}" if s.get("aparelho_mais_barato") else ""
        lines.append(f"- {s['sistema']} ({s['fabricante']}): {brl(s['preco_por_fita'])} por fita; "
                     f"{brl(s['mes_1_teste_dia'])} por mês com 1 teste ao dia; "
                     f"{brl(s['mes_3_testes_dia'])} por mês com 3 testes ao dia{ap}")
    cheap_meter = min((s for s in rows if s.get("aparelho_mais_barato")),
                      key=lambda s: s["aparelho_mais_barato"], default=None)
    if cheap_meter and rows:
        best = rows[0]
        diff = cheap_meter["mes_3_testes_dia"] - best["mes_3_testes_dia"]
        if diff > 0 and cheap_meter is not best:
            lines.append(f"- O aparelho mais barato ({cheap_meter['sistema']}, "
                         f"{brl(cheap_meter['aparelho_mais_barato'])}) tem fita de "
                         f"{brl(cheap_meter['preco_por_fita'])}: com 3 testes ao dia, custa "
                         f"{brl(diff)} a mais por mês que o sistema de fita mais barata "
                         f"({best['sistema']}, {brl(best['mes_3_testes_dia'])} por mês).")
    return lines


def full_name(p: Product) -> str:
    return f"{p.name} {p.pack}".strip()


def who(p: Product) -> str:
    """'similar, EMS' — the kind and, when the name does not say it, the maker."""
    extra = p.maker if p.maker and fold(p.maker) not in fold(p.name) else ""
    return ", ".join(x for x in (p.kind_label, extra) if x)


def price_line(p: Product) -> str:
    approx = "cerca de " if p.wide_range else ""
    return f"{full_name(p)} ({who(p)}): {approx}{brl(p.price)}, em {p.chains} redes"


def pretty_comparison(c: str) -> str:
    """'3.5mg x 1' -> '3,5 mg, caixa com 1'; pen strings pass through."""
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*mg\s*x\s*(\d+)\s*", c)
    if not m:
        return c
    dose = m[1].replace(".", ",")
    return f"{dose} mg, caixa com {m[2]}"


def facts(it: Item) -> list[str]:
    """Plain-language facts, numbers already formatted. The whole truth a post
    can tell about prices — the LLM copies from here and nothing else."""
    if it.is_strips:
        return _strips_facts(it)
    out = [f"Princípio ativo: {it.label}. Comparação: {it.comparacao} ({it.unidade}). "
           f"Preço = mediana entre redes de farmácia."]
    for p in it.products:
        out.append("- " + price_line(p))
    if it.ref and it.alt and it.economia and it.alt is not it.ref:
        out.append(f"- Diferença: {it.alt.name} custa {pct(it.economia)}% menos que "
                   f"{it.ref.name} ({brl(it.alt.price)} contra {brl(it.ref.price)}; "
                   f"{brl(it.ref.price - it.alt.price)} a menos {_per(it)}).")
        if "mês" in it.unidade:
            out.append(f"- Em 12 meses nessa dose, a diferença soma {brl(12 * (it.ref.price - it.alt.price), cents=False)}.")
    # Variation is per PRODUCT (var_90d_pct). The group label ("queda"/"alta")
    # may hold both directions at once, so a post never says the ingredient
    # rose or fell — it names the brand and contrasts with the stable ones.
    moved = [p for p in it.products if p.trend is not None and abs(p.trend) >= 5]
    for p in moved:
        word = "caiu" if p.trend < 0 else "subiu"
        out.append(f"- {p.name} {word} {pct(p.trend)}% desde 1º de outubro de 2026 "
                   f"(mediana de {p.chains90} redes).")
    if moved:
        stable = [p.name for p in it.products if p.trend is not None and abs(p.trend) < 5]
        if stable:
            names = stable[0] if len(stable) == 1 else ", ".join(stable[:-1]) + " e " + stable[-1]
            verb = "ficou estável" if len(stable) == 1 else "ficaram estáveis"
            out.append(f"- No mesmo período, {names} {verb} (variação menor que 5%).")
        if {p.trend < 0 for p in moved} == {True, False}:
            out.append(f"- Atenção: houve marcas que caíram e marcas que subiram; não diga que "
                       f"'{it.label}' subiu ou caiu — diga qual marca.")
    news = [p for p in it.products if p.since >= "2026-10-01"]
    for p in news:
        d = p.since.split("-")
        out.append(f"- {p.name} apareceu nos nossos dados em {d[2]}/{d[1]}/{d[0]} "
                   f"(marca recente nas farmácias; não é data oficial de lançamento).")
    for s in it.siblings:
        if s.get("tendencia") is not None and s["tendencia"] <= -5 and s.get("tendencia_produto"):
            out.append(f"- Na dose {s['comparacao']}, {s['tendencia_produto']} caiu "
                       f"{pct(s['tendencia'])}% no mesmo período.")
    if it.avisos.get("exige_receita"):
        out.append("- Exige receita médica.")
    if it.avisos.get("troca_de_marca_so_com_medico"):
        out.append("- Trocar de marca só com orientação do médico (doses e indicações podem diferir).")
    return out


def _per(it: Item) -> str:
    return "por mês" if "mês" in it.unidade else "por caixa" if "caixa" in it.unidade else "por unidade"


def headline_stat(it: Item) -> tuple[str, str]:
    """The big number on the cover: (number, what it means)."""
    if it.is_strips:
        rows = sorted(it.sistemas, key=lambda s: s["mes_3_testes_dia"])
        return (brl(rows[-1]["mes_3_testes_dia"] - rows[0]["mes_3_testes_dia"], cents=False),
                "de diferença por mês entre sistemas de fita, com 3 testes ao dia")
    trends = [p for p in it.products if p.trend is not None and p.trend <= -5]
    if it.ref and it.alt and it.economia and it.alt is not it.ref:
        return (f"{pct(it.economia)}%", f"de diferença entre {it.alt.name} e {it.ref.name}, {it.comparacao}")
    if trends:
        p = min(trends, key=lambda p: p.trend)
        return (f"-{pct(p.trend)}%", f"no preço de {p.name} ({it.comparacao}) desde outubro")
    p = it.products[0]
    return (brl(p.price, cents=False), f"{p.name}, {it.comparacao}")


def score(it: Item) -> float:
    s = float(it.economia or 0)
    s += 20 * ("novidade" in it.destaques) + 15 * ("queda_de_preco" in it.destaques)
    s += 10 * ("custo_mensal" in it.destaques)
    if any(p.trend is not None and p.trend <= -8 for p in it.products):
        s += 20
    return s
