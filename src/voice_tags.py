"""Delivery tags for the Eleven v3/v4 voice: [warmly], [whispers], [curious]...

29/12: the user compared three takes of the same script and chose Alice on
eleven_v4 WITH tags as "muito melhor" than the flat turbo read. The tags are
added after the script is approved and only for the voice: the slides, the
caption and the fact-check never see them, and the subtitles drop them.

A second model call places the tags. Its answer is accepted only when the
words, once tags and a few spoken fillers are removed, are exactly the
approved script — a tagging pass must never be able to change a fact.
"""
from __future__ import annotations

import re

from .config import Config

TAG = re.compile(r"\[[a-zA-Z ]{2,24}\]")
ALLOWED = {"curious", "excited", "warmly", "whispers", "sighs", "chuckles",
           "thoughtful", "pause"}
_FILLERS = ("olha só", "pois é", "sabe?", "sabe", "olha")


def supports_tags(cfg: Config) -> bool:
    return (cfg.get("tts.provider") == "elevenlabs"
            and str(cfg.get("tts.elevenlabs.model", "")).startswith(("eleven_v3", "eleven_v4")))


def strip_tags(text: str) -> str:
    return re.sub(r"\s{2,}", " ", TAG.sub(" ", text or "")).strip()


def _words(text: str) -> list[str]:
    low = strip_tags(text).lower()
    for f in _FILLERS:
        low = re.sub(rf"(?<!\w){re.escape(f)}(?!\w)", " ", low)
    return re.findall(r"\w+", low)


def _valid(tagged: str, original: str) -> bool:
    tags = [t.strip("[]").lower() for t in TAG.findall(tagged)]
    return (_words(tagged) == _words(original)
            and all(t in ALLOWED for t in tags)
            and tags.count("whispers") <= 1)


def add_tags(cfg: Config, narrations: list[str]) -> list[str]:
    """Tagged copies of the narrations for the voice; the originals on any doubt."""
    if not narrations or not supports_tags(cfg) or not cfg.get("tts.elevenlabs.audio_tags", True):
        return narrations
    from .llm import get_llm
    from .script_writer import _ask_json
    client = get_llm(cfg)
    if client is None:
        return narrations
    numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(narrations, 1))
    data = _ask_json(client, f"""Add voice delivery tags to this Brazilian Portuguese narration so it
sounds like a warm, curious friend telling health news, not an announcer.
- Use 4 to 6 tags in total, in English square brackets, ONLY from:
  {', '.join(f'[{t}]' for t in sorted(ALLOWED))}.
- [whispers] at most once, on one short aside.
- You may add the fillers "olha só" or "pois é" at most twice in total.
- Change NOTHING else: same words, same order, same numbers, same punctuation.
- No sensationalism: the tags add warmth and rhythm, not drama.

Paragraphs:
{numbered}

Return ONLY JSON: {{"paragraphs": ["...", "..."]}} with one entry per paragraph, in order.""")
    got = (data or {}).get("paragraphs") if isinstance(data, dict) else None
    if not isinstance(got, list) or len(got) != len(narrations):
        print("  [voice] tagging gave no usable answer — plain narration")
        return narrations
    out, kept = [], 0
    for tagged, original in zip(got, narrations):
        tagged = str(tagged or "").strip()
        if tagged and _valid(tagged, original):
            out.append(tagged)
            kept += 1
        else:
            out.append(original)
    total = sum(len(TAG.findall(t)) for t in out)
    print(f"  [voice] delivery tags: {total} in {kept}/{len(narrations)} blocks")
    return out
