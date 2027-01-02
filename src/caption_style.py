"""Shared look for the daily text deliverables (carousel, post, LinkedIn,
TikTok, Facebook): emoji as section markers, one idea per paragraph and the
question of the day on its own line. Same recipe that lifted the campaign's
LinkedIn reach on 01/01/2027. Plain text only: no markdown renders there."""
from __future__ import annotations

import re
from datetime import date

# the first line (shown before "ver mais") gets a marker by format
HOOK = {"noticia": "📰", "mito": "🤔", "pergunta": "❓", "lista": "📋", "estudo": "🔬"}
# one marker per slide beat; unknown roles fall back to a neutral arrow
ROLE = {"noticia": "📰", "impacto": "📌", "solucao": "💡", "conclusao": "✅",
        "aparencia": "👀", "fato": "🔬", "pratica": "💡", "fecho": "✅",
        "resposta": "✅", "detalhe": "🔎", "pesquisa": "🔬", "achado": "📊",
        "limite": "🧭", "ponto1": "1️⃣", "ponto2": "2️⃣", "ponto3": "3️⃣"}


def hook(fmt: str | None, text: str) -> str:
    text = text.strip()
    return f"{HOOK.get(fmt or 'noticia', '📰')} {text}" if text else ""


def beat(role: str, text: str) -> str:
    text = (text or "").strip()
    return f"{ROLE.get(role, '▪️')} {text}" if text else ""


# narration spells numbers out for the voice ("quarenta e cinco por cento"):
# fine spoken, wrong in a caption
_SPOKEN_NUM = re.compile(r"(?i)\b(por cento|reais|centavos|mil|milh[õo]es|(?:um|dois|duas|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|quinze|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento)(?= e | por| mil| reais|%))")


def question(narrations: list[str], fallback: list[str] | None = None,
             when: date | None = None) -> str:
    """The question the video itself asks at the end (last slide first), so
    every day's caption closes differently; a rotating pool only as backup."""
    for n in reversed(narrations[-2:]):          # the close, never the hook's riddle
        for q in reversed(re.findall(r"[^.!?]*\?", n or "")):
            q = re.sub(r"\[[^\]]*\]\s*", "", q).strip().lstrip("—-– ").strip()
            if not 12 <= len(q) <= 200 or len(q.split()) < 4:
                continue
            if _SPOKEN_NUM.search(q) or re.match(r"(?i)(voc[eê] )?sabia\b", q):
                continue                       # written for the voice / rhetorical
            return q[0].upper() + q[1:]
    pool = [str(q) for q in (fallback or []) if str(q).strip()]
    if pool:
        return pool[(when or date.today()).toordinal() % len(pool)]
    return ""


def same_start(a: str, b: str, words: int = 3) -> bool:
    f = lambda s: re.sub(r"[^\w ]", "", s.lower()).split()[:words]
    return bool(a and b) and f(a) == f(b)
