"""On-demand RAG query against the article archive."""
from __future__ import annotations

import anthropic

RAG_SYSTEM_PROMPT = """You are an intelligence analyst answering a research question from a personal article archive.
Answer based only on the provided article excerpts.
Cite sources inline using [Source Name, date] format after each claim.
If the archive does not contain enough information, say so explicitly.
Be specific and concise. Maximum 400 words."""


def _chroma_client(config: dict):
    import chromadb
    from pathlib import Path
    from intel import config as cfg

    p = Path(config.get("chromadb_path", "data/chromadb"))
    if not p.is_absolute():
        p = cfg.PROJECT_ROOT / p
    p.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(p))


def index_articles(articles: list[dict], config: dict) -> int:
    """Upsert article embeddings into ChromaDB. Returns count upserted (0 on failure)."""
    if not articles:
        return 0
    try:
        from intel.process.filter import embed_texts

        client = _chroma_client(config)
        collection = client.get_or_create_collection(
            name="articles",
            metadata={"hnsw:space": "cosine"},
        )

        texts = [
            f"{a.get('title', '')} {a.get('content', '')[:512]}"
            for a in articles
        ]
        raw_embs = embed_texts(texts)
        embeddings = [[float(v) for v in emb] for emb in raw_embs]

        ids = [str(a["id"]) for a in articles]
        documents = [t[:2000] for t in texts]
        metadatas = [
            {
                "article_id": int(a.get("id", 0)),
                "title": (a.get("title") or "")[:200],
                "source_name": (a.get("source_name") or "Unknown")[:100],
                "published_at": str(a.get("published_at") or ""),
            }
            for a in articles
        ]

        batch = 100
        for i in range(0, len(ids), batch):
            collection.upsert(
                ids=ids[i : i + batch],
                embeddings=embeddings[i : i + batch],
                documents=documents[i : i + batch],
                metadatas=metadatas[i : i + batch],
            )

        return len(articles)
    except Exception:
        return 0


def query_archive(question: str, config: dict, top_k: int = 10) -> str:
    """Run a RAG query and return a cited answer string."""
    api_key = config.get("anthropic_api_key", "")
    if not api_key:
        raise RuntimeError("anthropic_api_key is not set in config.yaml")

    excerpts: list[str] = []

    # Try ChromaDB first, fall back to keyword DB search
    try:
        from intel.process.filter import embed_texts

        client = _chroma_client(config)
        collection = client.get_collection("articles")
        total = collection.count()
        if total == 0:
            raise ValueError("ChromaDB collection is empty")

        q_emb = embed_texts([question])
        results = collection.query(
            query_embeddings=[[float(v) for v in q_emb[0]]],
            n_results=min(top_k, total),
            include=["documents", "metadatas"],
        )

        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        for doc, meta in zip(docs, metas):
            source = meta.get("source_name", "Unknown")
            pub = (meta.get("published_at") or "")[:10]
            title = meta.get("title", "")
            excerpts.append(f"[{source}, {pub}] {title}\n{doc[:600]}")

    except Exception:
        excerpts = _keyword_fallback(question, config, top_k)

    if not excerpts:
        return "No relevant articles found in the archive for this query."

    user_message = f"Question: {question}\n\n" + "\n\n---\n\n".join(excerpts[:top_k])
    model = config.get("bluf_model", "claude-haiku-4-5-20251001")

    llm = anthropic.Anthropic(api_key=api_key)
    response = llm.messages.create(
        model=model,
        max_tokens=600,
        system=RAG_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )
    return response.content[0].text.strip()


def _keyword_fallback(question: str, config: dict, top_k: int) -> list[str]:
    """Fallback: keyword search against the SQLite Article table."""
    try:
        from intel.db import Article, Source

        words = [w.lower() for w in question.split() if len(w) > 3]
        if words:
            arts = list(
                Article.select()
                .where(
                    Article.title.contains(words[0])
                    | Article.content.contains(words[0])
                )
                .order_by(Article.fetched_at.desc())
                .limit(top_k)
            )
        else:
            arts = list(
                Article.select().order_by(Article.fetched_at.desc()).limit(top_k)
            )

        source_map = {s.id: s.name for s in Source.select()}
        excerpts = []
        for art in arts:
            source = source_map.get(art.source_id, "Unknown")
            pub = str(art.published_at or art.fetched_at or "")[:10]
            excerpts.append(f"[{source}, {pub}] {art.title}\n{art.content[:600]}")
        return excerpts
    except Exception:
        return []
