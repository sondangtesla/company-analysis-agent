"""Pillar 2 - Document ingestion, versioning and retrieval (ChromaDB).

Flow:
  1. MD5 hash of the PDF. Same ticker + same hash already stored -> skip (saves embedding tokens).
  2. PDF -> Markdown per page with pymupdf4llm (tables preserved, page numbers kept).
  3. Section-aware segmentation (Risk Factors, MD&A, Financial Statements, ...).
  4. Parent-child chunking: a parent is one section slice of one page (exact page citation);
     children are small chunks that get embedded. Search hits on children return parent context.
  5. New chunks are added first, then chunks of older versions for the ticker are deleted.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import chromadb
import pymupdf4llm
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

import config

logger = logging.getLogger(__name__)

CHILD_CHUNK_SIZE = 1000
CHILD_CHUNK_OVERLAP = 150
MAX_PARENT_CHARS = 4000
MIN_SEGMENT_CHARS = 40
ADD_BATCH_SIZE = 256

SEARCHABLE_SECTIONS = (
    "Business", "Risk Factors", "Cybersecurity", "Properties", "Legal Proceedings", "MD&A",
    "Market Risk", "Financial Statements", "Controls and Procedures", "Other",
)


class DocumentParsingError(Exception):
    """Raised when a PDF cannot be parsed into usable text."""


# ---------------------------------------------------------------------------
# Section detection
# ---------------------------------------------------------------------------
_SEP = r"[\s.:\-–—]*"
_ITEM_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (rf"^item\s*1a\b", "Risk Factors"),
    (rf"^item\s*1b\b", "Other"),
    (rf"^item\s*1c\b", "Cybersecurity"),
    (rf"^item\s*1\b{_SEP}legal", "Legal Proceedings"),            # 10-Q Part II Item 1
    (rf"^item\s*1\b{_SEP}(condensed\s+)?(consolidated\s+)?financial", "Financial Statements"),  # 10-Q Part I
    (rf"^item\s*1\b", "Business"),
    (rf"^item\s*2\b{_SEP}management", "MD&A"),                    # 10-Q Part I Item 2
    (rf"^item\s*2\b", "Properties"),
    (rf"^item\s*3\b{_SEP}quantitative", "Market Risk"),           # 10-Q Part I Item 3
    (rf"^item\s*3\b", "Legal Proceedings"),
    (rf"^item\s*4\b{_SEP}controls", "Controls and Procedures"),   # 10-Q Part I Item 4
    (rf"^item\s*(4|5|6)\b", "Other"),
    (rf"^item\s*7a\b", "Market Risk"),
    (rf"^item\s*7\b", "MD&A"),
    (rf"^item\s*8\b", "Financial Statements"),
    (rf"^item\s*9a\b", "Controls and Procedures"),
    (rf"^item\s*9(b|c)?\b", "Other"),
    (rf"^item\s*1[0-6]\b", "Other"),
]
_GENERIC_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (r"^risk\s+factors\b", "Risk Factors"),
    (r"^management['’]?s\s+discussion\s+and\s+analysis", "MD&A"),
    (r"^legal\s+proceedings\b", "Legal Proceedings"),
    (r"^quantitative\s+and\s+qualitative\s+disclosures?\s+about\s+market\s+risk", "Market Risk"),
    (r"^notes\s+to\s+(the\s+)?(condensed\s+)?consolidated\s+financial\s+statements", "Financial Statements"),
    (r"^(condensed\s+)?consolidated\s+(balance\s+sheets?|statements?\s+of\s+\w+)", "Financial Statements"),
    (r"^controls\s+and\s+procedures\b", "Controls and Procedures"),
]
_ITEM_PATTERNS = [(re.compile(p, re.IGNORECASE), name) for p, name in _ITEM_PATTERNS]  # type: ignore[misc]
_GENERIC_PATTERNS = [(re.compile(p, re.IGNORECASE), name) for p, name in _GENERIC_PATTERNS]  # type: ignore[misc]


def _clean_heading(line: str) -> str:
    text = line.replace("|", " ")
    text = re.sub(r"[#*_`>]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    text = re.sub(r"^part\s+[ivx]+\b[\s.,:\-–—]*", "", text)
    return text


def _looks_like_heading(line: str) -> bool:
    stripped = line.strip()
    if stripped.startswith(("#", "**", "__")):
        return True
    letters = [c for c in stripped if c.isalpha()]
    return 0 < len(stripped) < 90 and bool(letters) and stripped.upper() == stripped


def _detect_section(line: str) -> Optional[str]:
    if not line.strip() or len(line) > 220:
        return None
    cleaned = _clean_heading(line)
    if not cleaned:
        return None
    if cleaned.startswith("item"):
        for pattern, name in _ITEM_PATTERNS:
            if pattern.match(cleaned):
                return name
        return None
    if _looks_like_heading(line):
        for pattern, name in _GENERIC_PATTERNS:
            if pattern.match(cleaned):
                return name
    return None


def _is_table_of_contents(lines: list[str]) -> bool:
    item_hits = sum(1 for line in lines if _clean_heading(line).startswith("item") and _detect_section(line))
    mentions_toc = any("table of contents" in line.lower() for line in lines[:15])
    return item_hits >= 5 or (mentions_toc and item_hits >= 3)


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------
@dataclass
class Segment:
    section: str
    page_number: int
    text: str


@dataclass
class ChunkRecord:
    chunk_id: str
    text: str
    embed_text: str
    metadata: dict[str, Any]


# ---------------------------------------------------------------------------
# Chroma & embeddings (lazy singletons)
# ---------------------------------------------------------------------------
_lock = threading.Lock()
_client: Optional[Any] = None
_collection: Optional[Any] = None
_embeddings: Optional[OpenAIEmbeddings] = None


def get_collection():
    global _client, _collection
    with _lock:
        if _collection is None:
            config.CHROMA_PERSIST_DIR.mkdir(parents=True, exist_ok=True)
            _client = chromadb.PersistentClient(path=str(config.CHROMA_PERSIST_DIR))
            _collection = _client.get_or_create_collection(
                name=config.CHROMA_COLLECTION, metadata={"hnsw:space": "cosine"}
            )
            logger.info("ChromaDB ready at %s (collection=%s)", config.CHROMA_PERSIST_DIR, config.CHROMA_COLLECTION)
        return _collection


def get_embeddings() -> OpenAIEmbeddings:
    global _embeddings
    with _lock:
        if _embeddings is None:
            _embeddings = OpenAIEmbeddings(model=config.OPENAI_EMBEDDING_MODEL, api_key=config.OPENAI_API_KEY)
        return _embeddings


def collection_count() -> int:
    try:
        return get_collection().count()
    except Exception as exc:
        logger.error("Cannot read ChromaDB collection: %s", exc)
        return -1


def _ids_where(where: dict[str, Any], limit: Optional[int] = None) -> list[str]:
    result = get_collection().get(where=where, limit=limit, include=[])
    return list(result.get("ids") or [])


def count_ticker_chunks(ticker: str) -> int:
    return len(_ids_where({"ticker": ticker}))


# ---------------------------------------------------------------------------
# Parsing & chunking
# ---------------------------------------------------------------------------
def compute_md5(path: Path) -> str:
    digest = hashlib.md5()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _pdf_to_pages(path: Path) -> list[dict[str, Any]]:
    try:
        pages = pymupdf4llm.to_markdown(str(path), page_chunks=True)
    except Exception as exc:
        raise DocumentParsingError(f"Failed to parse PDF: {exc}") from exc
    if not isinstance(pages, list) or not pages:
        raise DocumentParsingError("PDF contains no pages")
    if not any((page.get("text") or "").strip() for page in pages):
        raise DocumentParsingError("PDF has no extractable text (scanned image PDF? run OCR first)")
    return pages


def _segment_pages(pages: list[dict[str, Any]]) -> list[Segment]:
    segments: list[Segment] = []
    current_section = "Front Matter"

    for index, page in enumerate(pages):
        text = page.get("text") or ""
        meta = page.get("metadata") or {}
        page_number = int(meta.get("page_number") or meta.get("page") or index + 1)
        lines = text.splitlines()

        if _is_table_of_contents(lines):
            segments.append(Segment("Table of Contents", page_number, text))
            continue

        buffer: list[str] = []
        buffer_section = current_section
        for line in lines:
            detected = _detect_section(line)
            if detected and detected != buffer_section:
                if "\n".join(buffer).strip():
                    segments.append(Segment(buffer_section, page_number, "\n".join(buffer)))
                buffer, buffer_section = [], detected
            buffer.append(line)
        if "\n".join(buffer).strip():
            segments.append(Segment(buffer_section, page_number, "\n".join(buffer)))
        current_section = buffer_section

    return [s for s in segments if len(s.text.strip()) >= MIN_SEGMENT_CHARS]


def _build_records(
    segments: list[Segment], ticker: str, file_hash: str, file_name: str, company_name: str
) -> tuple[list[ChunkRecord], int]:
    parent_splitter = RecursiveCharacterTextSplitter(chunk_size=MAX_PARENT_CHARS, chunk_overlap=200)
    child_splitter = RecursiveCharacterTextSplitter(chunk_size=CHILD_CHUNK_SIZE, chunk_overlap=CHILD_CHUNK_OVERLAP)
    ingested_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    short_hash = file_hash[:12]

    records: list[ChunkRecord] = []
    parent_count = 0
    for segment in segments:
        for parent_text in parent_splitter.split_text(segment.text):
            parent_id = f"{ticker}:{short_hash}:p{parent_count:05d}"
            parent_count += 1
            for child_text in child_splitter.split_text(parent_text):
                if len(child_text.strip()) < MIN_SEGMENT_CHARS:
                    continue
                index = len(records)
                records.append(ChunkRecord(
                    chunk_id=f"{ticker}:{short_hash}:c{index:05d}",
                    text=child_text,
                    embed_text=f"[{ticker} | {segment.section} | page {segment.page_number}]\n{child_text}",
                    metadata={
                        "ticker": ticker,
                        "company_name": company_name,
                        "file_hash": file_hash,
                        "file_name": file_name,
                        "section": segment.section,
                        "page_number": segment.page_number,
                        "parent_id": parent_id,
                        "parent_text": parent_text,
                        "chunk_index": index,
                        "ingested_at": ingested_at,
                    },
                ))
    return records, parent_count


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def ingest_pdf(path: Path, ticker: str, file_name: str, company_name: Optional[str] = None) -> dict[str, Any]:
    """Index a PDF report for `ticker` with hash-based versioning."""
    collection = get_collection()
    file_hash = compute_md5(path)

    duplicate = _ids_where({"$and": [{"ticker": ticker}, {"file_hash": file_hash}]}, limit=1)
    if duplicate:
        existing = count_ticker_chunks(ticker)
        logger.info("Ingest skipped for %s: identical file already indexed (%s)", ticker, file_hash)
        return {
            "status": "skipped_duplicate",
            "ticker": ticker,
            "file_name": file_name,
            "file_hash": file_hash,
            "chunk_count": existing,
            "message": "Identical document already indexed for this ticker; embedding skipped.",
        }

    pages = _pdf_to_pages(path)
    segments = _segment_pages(pages)
    records, parent_count = _build_records(segments, ticker, file_hash, file_name, company_name or "")
    if not records:
        raise DocumentParsingError("No text chunks could be produced from the PDF")

    logger.info("Embedding %d chunks (%d parents, %d pages) for %s", len(records), parent_count, len(pages), ticker)
    vectors = get_embeddings().embed_documents([r.embed_text for r in records])

    for start in range(0, len(records), ADD_BATCH_SIZE):
        batch = records[start:start + ADD_BATCH_SIZE]
        collection.add(
            ids=[r.chunk_id for r in batch],
            documents=[r.text for r in batch],
            metadatas=[r.metadata for r in batch],
            embeddings=vectors[start:start + ADD_BATCH_SIZE],
        )

    # Versioning: new version is stored, now remove every older version of this ticker.
    old_ids = _ids_where({"$and": [{"ticker": ticker}, {"file_hash": {"$ne": file_hash}}]})
    for start in range(0, len(old_ids), ADD_BATCH_SIZE):
        collection.delete(ids=old_ids[start:start + ADD_BATCH_SIZE])

    sections = dict(Counter(r.metadata["section"] for r in records))
    logger.info("Indexed %s: %d chunks, replaced %d old chunks, sections=%s", ticker, len(records), len(old_ids), sections)
    return {
        "status": "indexed",
        "ticker": ticker,
        "file_name": file_name,
        "file_hash": file_hash,
        "chunk_count": len(records),
        "parent_count": parent_count,
        "page_count": len(pages),
        "sections": sections,
        "replaced_chunks": len(old_ids),
        "message": "Document indexed successfully"
        + (f"; replaced previous version ({len(old_ids)} chunks)." if old_ids else "."),
    }


def document_status(ticker: str) -> dict[str, Any]:
    """Describe the document currently indexed for `ticker` (used to brief the agent)."""
    result = get_collection().get(where={"ticker": ticker}, limit=1, include=["metadatas"])
    metadatas = result.get("metadatas") or []
    if not metadatas:
        return {"indexed": False, "ticker": ticker}
    meta = metadatas[0]
    return {
        "indexed": True,
        "ticker": ticker,
        "file_name": meta.get("file_name"),
        "file_hash": meta.get("file_hash"),
        "ingested_at": meta.get("ingested_at"),
        "chunk_count": count_ticker_chunks(ticker),
    }


def search_report(ticker: str, query: str, k: int = 5, section: Optional[str] = None) -> list[dict[str, Any]]:
    """Semantic search over the ticker's report; returns parent context with exact page numbers."""
    where: dict[str, Any] = {"ticker": ticker}
    if section:
        where = {"$and": [{"ticker": ticker}, {"section": section}]}

    available = len(_ids_where(where))
    if available == 0:
        return []

    query_vector = get_embeddings().embed_query(f"{ticker} {query}")
    result = get_collection().query(
        query_embeddings=[query_vector],
        n_results=min(k * 3, available),
        where=where,
        include=["documents", "metadatas", "distances"],
    )

    hits: list[dict[str, Any]] = []
    seen_parents: set[str] = set()
    documents = (result.get("documents") or [[]])[0]
    metadatas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]
    for document, meta, distance in zip(documents, metadatas, distances):
        parent_id = meta.get("parent_id", "")
        if parent_id in seen_parents:
            continue
        seen_parents.add(parent_id)
        hits.append({
            "section": meta.get("section"),
            "page_number": meta.get("page_number"),
            "file_name": meta.get("file_name"),
            "relevance": round(1 - float(distance), 4),
            "matched_passage": document,
            "context": meta.get("parent_text", document),
        })
        if len(hits) >= k:
            break
    return hits
