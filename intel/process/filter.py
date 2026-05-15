"""Relevance filter — Phase 5: semantic embedding + keyword scoring with keyword fallback."""
from __future__ import annotations
import json

_model = None
_model_name_loaded: str | None = None
_wl_embedding_cache: dict[str, list[float]] = {}


def _get_model(model_name: str = "all-MiniLM-L6-v2"):
    global _model, _model_name_loaded
    if _model is None or _model_name_loaded != model_name:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            raise RuntimeError(
                "sentence-transformers not installed. "
                "Run: pip install sentence-transformers"
            )
        _model = SentenceTransformer(model_name)
        _model_name_loaded = model_name
    return _model


def embed_texts(texts: list[str], model_name: str = "all-MiniLM-L6-v2") -> list[list[float]]:
    """Embed a batch of texts. Model loaded once and cached as a module-level singleton."""
    model = _get_model(model_name)
    vectors = model.encode(texts, show_progress_bar=False)
    return [v.tolist() for v in vectors]


def semantic_score(
    article_embedding: list[float],
    watch_list_embeddings: list[list[float]],
) -> float:
    """Return max cosine similarity between the article and any watch list embedding."""
    if not watch_list_embeddings:
        return 0.0
    import numpy as np
    a = np.array(article_embedding)
    norm_a = float(np.linalg.norm(a)) + 1e-10
    best = 0.0
    for wl_emb in watch_list_embeddings:
        b = np.array(wl_emb)
        sim = float(np.dot(a, b) / (norm_a * (float(np.linalg.norm(b)) + 1e-10)))
        if sim > best:
            best = sim
    return best


def keyword_score(article: dict, watch_lists: list) -> tuple[float, list[int]]:
    """Return (best_match_ratio 0-1, matched_watch_list_ids). Case-insensitive partial match.

    Score is the best per-watch-list hit ratio (matched_kw / wl_kw_count) across all
    watch lists, so adding more watch lists never dilutes relevance for existing topics.
    """
    text = (article.get("title", "") + " " + article.get("content", "")).lower()

    best_score = 0.0
    matched_ids: list[int] = []

    for wl in watch_lists:
        if not getattr(wl, "active", True):
            continue
        keywords: list[str] = json.loads(wl.keywords) if wl.keywords else []
        if not keywords:
            continue
        wl_matched = sum(1 for kw in keywords if kw.lower() in text)
        if wl_matched:
            matched_ids.append(wl.id)
            ratio = wl_matched / len(keywords)
            if ratio > best_score:
                best_score = ratio

    return best_score, matched_ids


def _wl_cache_key(wl) -> str:
    return f"{wl.id}|{wl.keywords}|{wl.entity_names}"


def filter_articles(articles: list[dict], threshold: float = 0.1) -> list[dict]:
    """Score every article using semantic + keyword signals; return those above threshold."""
    from intel.db import WatchList

    watch_lists = list(WatchList.select().where(WatchList.active == True))  # noqa: E712
    if not watch_lists:
        return []

    # Read tuning params from config if available
    kw_boost = 0.15
    semantic_threshold = threshold
    model_name = "all-MiniLM-L6-v2"
    try:
        from intel.config import load_config
        cfg = load_config()
        semantic_threshold = cfg.get("relevance_threshold", threshold)
        kw_boost = cfg.get("keyword_boost", 0.15)
        model_name = cfg.get("embedding_model", "all-MiniLM-L6-v2")
    except Exception:
        pass

    # Attempt semantic scoring; fall back to keyword-only if model unavailable
    use_semantic = True
    art_embeddings: list[list[float]] = []
    wl_embeddings: list[list[float]] = []

    try:
        for wl in watch_lists:
            key = _wl_cache_key(wl)
            if key not in _wl_embedding_cache:
                kws = json.loads(wl.keywords) if wl.keywords else []
                ents = json.loads(wl.entity_names) if wl.entity_names else []
                wl_text = " ".join(kws + ents) or wl.name
                _wl_embedding_cache[key] = embed_texts([wl_text], model_name)[0]
            wl_embeddings.append(_wl_embedding_cache[key])

        texts = [
            f"{a.get('title', '')} {a.get('content', '')[:512]}"
            for a in articles
        ]
        if texts:
            art_embeddings = embed_texts(texts, model_name)
    except Exception:
        use_semantic = False

    scored: list[dict] = []
    for i, art in enumerate(articles):
        kw_s, wl_ids = keyword_score(art, watch_lists)

        if use_semantic and i < len(art_embeddings):
            sem_s = semantic_score(art_embeddings[i], wl_embeddings)
            final = sem_s + (kw_boost if kw_s > 0 else 0.0)
            threshold_used = semantic_threshold
        else:
            final = kw_s
            threshold_used = threshold

        art["relevance_score"] = round(final, 4)
        art["watch_list_ids"] = json.dumps(wl_ids)

        if final >= threshold_used:
            scored.append(art)

    return sorted(scored, key=lambda a: a.get("relevance_score", 0.0), reverse=True)
