"""Rotating video formats and openings for the daily carousel.

21/12: every video had the same five beats, the same chips and the same close,
so the channel looked mass-produced. Each story now gets a FORMAT (which beats,
in which order, and whether the app appears at all) and an OPENING (the shape
of the first sentence), both picked least-recently-used in code. Asking the
model to "vary" was not enough: it settled on one shape.

output/format_history.json keeps what each video used, with its YouTube id, so
retention can be compared per format later.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from .config import Config
from .news import NewsItem

# Beats that show the app: they use screenshots, and stay out of the title.
APP_ROLES = ("solucao", "aplicacao", "conclusao")

_APP = """"solucao"   — present Bem na Mosca in one breath: what it is (a price finder
                 for medicines) and the ONE feature that answers this story.
                 Plain and confident. No hype words, no urgency, no superlatives.
                 NEVER call the app "gratuito", "grátis" or "de graça": the free
                 tier shows the SIZE of the saving, the subscription shows WHERE.
                 If pricing comes up, state that split; otherwise omit it.
                 If the treatment in the story is not on sale yet, never suggest
                 looking up its price: tie the app to what the viewer already
                 buys in that area (a supplement, a medicine they use)."""
_HOW = """"conclusao" — how to use that feature (what the person taps, in order), then a
                 calm invitation to try it. Never refer to an earlier promise."""
_CLOSE = """End with ONE natural question the viewer can answer from their own
                 life about this subject (for example whether they already use
                 it or what they want to know about it). Never ask them to send,
                 share, tag, like, subscribe or "comentar agora". The question
                 must not suggest a benefit or a claim the video did not support."""
_CHECK = """Safe, general advice is allowed here: read the label, look the
                 product up on Anvisa's site, ask the pharmacist or doctor."""


@dataclass(frozen=True)
class Format:
    name: str
    beats: tuple[tuple[str, str], ...]     # (role, instruction), after the hook
    openings: tuple[str, ...]
    price_only: bool = False
    skip_price: bool = False
    study_only: bool = False

    @property
    def roles(self) -> list[str]:
        return ["hook"] + [r for r, _ in self.beats]

    @property
    def has_app(self) -> bool:
        return any(r in APP_ROLES for r in self.roles)

    def plan(self) -> str:
        lines = [' 1 "hook"      — the scroll-stopper. See HOOK RULES below.']
        lines += [f" {i} {text}" for i, (_, text) in enumerate(self.beats, 2)]
        app = [str(i) for i, r in enumerate(self.roles, 1) if r in APP_ROLES]
        if app:
            head = (f"The app may appear ONLY in slide(s) {', '.join(app)}; every other "
                    "slide is the story and mentions no app or product of ours.")
        else:
            head = ("This is a pure information video: NO slide may mention an app, "
                    "a price finder or a call to action to install anything.")
        return (f"Slide roles — follow this order exactly. {head}\n" + "\n".join(lines))


FORMATS: tuple[Format, ...] = (
    Format("estudo", (
        ("pesquisa", '"pesquisa"  — who studied what, and how: the people or material involved and\n                 the stage (lab, animals, a group of patients, phase 1/2/3).'),
        ("achado", '"achado"    — what they found, with the numbers from the material.'),
        ("limite", '"limite"    — what the study does NOT show yet and what comes next: more\n                 tests, approval, how long. Honest, not discouraging.'),
        ("fecho", f'"fecho"     — what this means for the viewer TODAY, in one or two sentences.\n                 {_CLOSE}'),
    ), ("numero", "mudanca", "pergunta", "publico"), study_only=True),
    Format("lista", (
        ("ponto1", '"ponto1"    — first thing to know: the central fact. Start with "Primeiro".'),
        ("ponto2", '"ponto2"    — second thing: another fact from the story. Start with "Segundo".'),
        ("ponto3", f'"ponto3"    — third thing: what to do about it. Start with "Terceiro".\n                 {_CHECK}'),
        ("fecho", f'"fecho"     — close on the one thing worth remembering.\n                 {_CLOSE}'),
    ), ("numero", "publico", "mudanca"), skip_price=True),
    Format("pergunta", (
        ("resposta", '"resposta"  — answer the hook\'s question in the very first sentence, plainly.'),
        ("detalhe", '"detalhe"   — the fact from the story that explains that answer.'),
        ("pratica", f'"pratica"   — what the viewer can do with this information.\n                 {_CHECK}'),
        ("solucao", _APP + "\n                 End with a calm invitation to try it."),
    ), ("pergunta",)),
    Format("mito", (
        ("aparencia", '"aparencia" — the hasty reading of this headline: what someone could wrongly\n                 conclude from it, such as taking one brand for the whole product. The\n                 headline itself is TRUE: never deny or soften it. Present it as a possible misreading, never as\n                 something people are proven to believe.'),
        ("fato", '"fato"      — what the story actually says, exactly: what is and is not affected.'),
        ("pratica", f'"pratica"   — what that changes for the viewer.\n                 {_CHECK}'),
        ("fecho", f'"fecho"     — the correct version in one sentence, easy to remember.\n                 {_CLOSE}'),
    ), ("contraste", "pergunta"), skip_price=True),
    Format("conta", (
        ("diferenca", '"diferenca" — the price difference or change itself, told with the story\'s own\n                 numbers. Invent no example price.'),
        ("motivo", '"motivo"    — why it happens, ONLY if the story says so. Otherwise: each pharmacy\n                 sets its own price below a legal ceiling, so the same box can vary.'),
        ("solucao", _APP),
        ("conclusao", _HOW),
    ), ("numero", "pergunta", "publico"), price_only=True),
    Format("noticia", (
        ("noticia", '"noticia"   — what actually happened, told straight. Who, what, when.'),
        ("impacto", '"impacto"   — ONE short line that re-raises the tension, then what this means\n                 for the viewer: pocket or routine, in concrete terms.'),
        ("solucao", _APP),
        ("conclusao", _HOW),
    ), ("mudanca", "numero", "contraste", "publico")),
)

LABELS = {                                  # badge on the image, chip on the video
    "resposta": "A RESPOSTA", "detalhe": "POR QUÊ", "pratica": "NA PRÁTICA",
    "aparencia": "O QUE PARECE", "fato": "O QUE É DE FATO", "fecho": "PRA GUARDAR",
    "ponto1": "1 DE 3", "ponto2": "2 DE 3", "ponto3": "3 DE 3",
    "pesquisa": "A PESQUISA", "achado": "O QUE ACHARAM", "limite": "O QUE FALTA",
    "diferenca": "A DIFERENÇA", "motivo": "POR QUE VARIA",
}

OPENINGS = {
    "numero": "the most striking NUMBER of the story, tied to its subject. A statement, not a question.",
    "pergunta": "a real QUESTION, ending in \"?\", that names the subject and that only this story answers.",
    "mudanca": "what CHANGED, as a statement with an active verb (proibiu, aprovou, mudou, passou a...). Not a question.",
    "publico": "address who is AFFECTED, starting with \"Quem\", \"Se você\" or \"Pra quem\", and name the subject. Not a question.",
    "contraste": "a CONTRAST that corrects a hasty reading, using \"não\", \"mas\" or \"só\" (what it is versus what it is not). Not a question.",
}

_NUMBER = re.compile(
    r"\d|por cento|\b(dois|duas|três|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|quinze|"
    r"vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|\w+centos|"
    r"mil|milhão|milhões|bilhão|bilhões|metade|dobro|triplo)\b", re.I)
_STUDY = re.compile(r"\b(estud|pesquis|ensaio|cientist|descobr|fase [123i])", re.I)
_PRICE = re.compile(r"\bpre[çc]o|reajust|mais car|mais barat|desconto|encarec|barate|custam?\b", re.I)


def opening_issue(kind: str, sentence: str) -> str:
    """Why this first sentence is not the assigned opening — "" when it is."""
    asks = "?" in sentence
    ok = {
        "pergunta": asks,
        "numero": not asks and bool(_NUMBER.search(sentence)),
        "publico": not asks and bool(re.match(r"(quem|se você|pra quem|para quem)\b", sentence, re.I)),
        "contraste": not asks and bool(re.search(r"\b(não|mas|só|nem)\b", sentence, re.I)),
        "mudanca": not asks,
    }.get(kind, True)
    return "" if ok else f"the first sentence must be {OPENINGS[kind]} Got: {sentence!r}"


def _path(cfg: Config):
    return cfg.output_dir / "format_history.json"


def _history(cfg: Config) -> list[dict]:
    try:
        data = json.loads(_path(cfg).read_text(encoding="utf-8"))
        return [d for d in data if isinstance(d, dict)]
    except (OSError, ValueError, TypeError):
        return []


def _oldest(options: list[str], used: list[str]) -> str:
    """Least recently used; never-used first, in the order given."""
    last = {name: i for i, name in enumerate(used)}
    return min(options, key=lambda o: last.get(o, -1))


def choose(cfg: Config, item: NewsItem) -> tuple[Format, str]:
    """The format and opening for this story."""
    story = f"{item.clean_title} {item.clean_summary or ''}"
    price = bool(_PRICE.search(story))
    enabled = cfg.get("carousel.formats", None) or [f.name for f in FORMATS]
    fits = {f.name: f for f in FORMATS if f.name in enabled
            and not (f.price_only and not price) and not (f.skip_price and price)
            and not (f.study_only and not _STUDY.search(story))}
    if not fits:
        fits = {"noticia": FORMATS[-1]}
    past = _history(cfg)
    # 28/12: the app may skip a video or two, never longer. After
    # carousel.max_videos_without_app in a row, only formats with the app.
    gap = int(cfg.get("carousel.max_videos_without_app", 2))
    names = {f.name: f for f in FORMATS}
    recent = [names.get(str(d.get("format"))) for d in past[-gap:]] if gap > 0 else []
    if len(recent) == gap and all(f is not None and not f.has_app for f in recent):
        with_app = {n: f for n, f in fits.items() if f.has_app}
        if with_app:
            print(f"  [carousel] {gap} videos in a row without the app — choosing a format with it")
            fits = with_app
    fmt = fits[_oldest(list(fits), [str(d.get("format")) for d in past])]
    kinds = [k for k in fmt.openings if k != "numero" or _NUMBER.search(story)]
    # Rotate the openings WITHIN the format (a global rotation locked each
    # format to one opening), never repeating yesterday's when there is a choice.
    if past and len(kinds) > 1:
        kinds = [k for k in kinds if k != past[-1].get("opening")]
    return fmt, _oldest(kinds, [str(d.get("opening")) for d in past
                                if d.get("format") == fmt.name])


# 29/12: after the closing question, SOME videos invite a comment. The user
# asked for it "quando possível", and warned that doing it every time turns
# into a routine YouTube may treat as engagement bait — so it is rationed,
# worded differently each time, and only follows a real question.
INVITES = (
    "Me conta aqui nos comentários.",
    "Conta pra gente aqui embaixo.",
    "Quero saber a sua resposta nos comentários.",
    "Se quiser, responde aqui nos comentários.",
    "Deixa a sua experiência nos comentários.",
)


def choose_invite(cfg: Config, last_narration: str) -> str:
    """The invitation for this video, or "" (no question, or one was used recently)."""
    every = int(cfg.get("carousel.comment_invite_every", 2))
    if every <= 0 or not (last_narration or "").rstrip().endswith("?"):
        return ""
    past = _history(cfg)
    if any(d.get("invite") for d in past[-(every - 1):]) if every > 1 else False:
        return ""
    return _oldest(list(INVITES), [str(d.get("invite")) for d in past])


def remember(cfg: Config, fmt: str, opening: str, headline: str,
             youtube_id: str | None = None, invite: str = "") -> None:
    entry = {"date": time.strftime("%Y-%m-%d"), "format": fmt, "opening": opening,
             "headline": headline, "youtube_id": youtube_id or "", "invite": invite}
    _path(cfg).write_text(json.dumps((_history(cfg) + [entry])[-400:],
                                     ensure_ascii=False, indent=1), encoding="utf-8")
