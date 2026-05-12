"""Named entity recognition via spaCy."""
from __future__ import annotations
import json

_nlp = None
_nlp_model_loaded: str | None = None


def _get_nlp(model_name: str = "en_core_web_sm"):
    global _nlp, _nlp_model_loaded
    if _nlp is None or _nlp_model_loaded != model_name:
        try:
            import spacy
            _nlp = spacy.load(model_name)
            _nlp_model_loaded = model_name
        except OSError:
            raise RuntimeError(
                f"spaCy model '{model_name}' not found. "
                f"Run: python -m spacy download {model_name}"
            )
    return _nlp


def extract_entities(text: str, model_name: str = "en_core_web_sm") -> dict:
    """Extract named entities. Returns {persons, orgs, gpes, events} each capped at 20."""
    nlp = _get_nlp(model_name)
    doc = nlp(text[:5000])

    persons: list[str] = []
    orgs: list[str] = []
    gpes: list[str] = []
    events: list[str] = []
    seen: set[tuple[str, str]] = set()

    for ent in doc.ents:
        key = (ent.label_, ent.text.strip().lower())
        if key in seen:
            continue
        seen.add(key)
        cleaned = ent.text.strip()
        if ent.label_ == "PERSON":
            persons.append(cleaned)
        elif ent.label_ == "ORG":
            orgs.append(cleaned)
        elif ent.label_ in ("GPE", "LOC"):
            gpes.append(cleaned)
        elif ent.label_ == "EVENT":
            events.append(cleaned)

    return {
        "persons": persons[:20],
        "orgs": orgs[:20],
        "gpes": gpes[:20],
        "events": events[:20],
    }


def run_ner_on_articles(articles: list) -> None:
    """Run NER on Article model objects; update entities in DB. Skips already populated."""
    from intel.db import Article

    for art in articles:
        try:
            if art.entities:
                continue
            text = f"{art.title} {art.content}"
            ents = extract_entities(text)
            Article.update(entities=json.dumps(ents)).where(Article.id == art.id).execute()
        except Exception:
            pass
