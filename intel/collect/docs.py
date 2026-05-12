"""Local PDF / document ingestion via pymupdf."""
from __future__ import annotations
from pathlib import Path

from intel.collect.base import BaseCollector


class DocCollector(BaseCollector):
    """Extracts text from local PDF files. source.url is a local file path."""

    def collect(self, source) -> list[dict]:
        try:
            import fitz  # pymupdf
        except ImportError:
            self.errors.append({
                "source": source.name,
                "error": "pymupdf not installed — run: pip install pymupdf",
            })
            return []

        file_path = Path(source.url)
        if not file_path.exists():
            self.errors.append({"source": source.name, "error": f"File not found: {source.url}"})
            return []

        try:
            doc = fitz.open(str(file_path))
        except Exception as exc:
            self.errors.append({"source": source.name, "error": f"Cannot open PDF: {exc}"})
            return []

        pages: list[str] = []
        for page in doc:
            text = page.get_text().strip()
            if text:
                pages.append(text)
        doc.close()

        full_text = "\n\n".join(pages)
        if not full_text.strip():
            return []

        title = file_path.stem.replace("_", " ").replace("-", " ").title()

        return [{
            "title": title[:500],
            "content": full_text[:50000],
            "url": str(file_path.resolve()),
            "published_at": None,
            "source_id": source.id,
            "source_type": "doc",
            "priority_flag": False,
        }]
