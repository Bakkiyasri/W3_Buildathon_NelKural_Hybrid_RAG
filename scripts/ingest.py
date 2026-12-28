import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import get_settings
from app.services.hybrid_rag import HybridRAGService
from app.services.kg_builder import Neo4jSchemeGraphBuilder
from app.services.scheme_parser import parse_tnau_schemes_html

try:
    from app.services.scraper_snapshot import scrape_with_snapshot_fallback
except ImportError:
    from app.services.scraper import scrape_tnau_paddy_schemes

    def scrape_with_snapshot_fallback(url: str | None = None):
        return scrape_tnau_paddy_schemes(url=url, save_snapshot=True), "live_fetch"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="NelKural ingestion CLI: scrape -> parse -> FAISS/BM25 -> Neo4j"
    )
    parser.add_argument(
        "--skip-neo4j",
        action="store_true",
        help="Build FAISS/BM25 index without writing to Neo4j.",
    )
    parser.add_argument(
        "--url",
        type=str,
        default=None,
        help="Override TNAU schemes URL from config.",
    )
    args = parser.parse_args()

    settings = get_settings()
    print(f"[{settings.app_name} — {settings.app_caption}] Starting ingestion...")

    # 1. Scrape (with offline snapshot fallback)
    doc, fetch_mode = scrape_with_snapshot_fallback(url=args.url)
    print(
        f"[1/4] Scraped ({fetch_mode}): {doc.page_title} "
        f"(HTTP {doc.http_status}, {len(doc.raw_text)} chars)"
    )

    # 2. Parse schemes & flag Kerala-specific entries
    schemes = parse_tnau_schemes_html(
        html_path=settings.raw_html_path,
        source_url=doc.source_url,
        output_json="data/processed/schemes.json",
    )
    excluded_count = sum(1 for s in schemes if s.is_kerala_excluded)
    tn_count = len(schemes) - excluded_count
    print(
        f"[2/4] Parsed {len(schemes)} rows -> "
        f"{tn_count} TN-applicable, {excluded_count} Kerala-excluded"
    )

    # 3. Build FAISS + BM25 index
    rag = HybridRAGService(index_dir=settings.faiss_index_dir)
    chunk_count = rag.build_index(schemes)
    print(
        f"[3/4] Built FAISS + BM25 index with {chunk_count} chunks at {settings.faiss_index_dir}"
    )

    # 4. Ingest into Neo4j Knowledge Graph (optional)
    if args.skip_neo4j:
        print("[4/4] Skipped Neo4j ingestion (--skip-neo4j).")
        return

    builder = None
    try:
        builder = Neo4jSchemeGraphBuilder()
        stats = builder.ingest_schemes(schemes)
        print(f"[4/4] Neo4j ingestion complete: {stats}")
    except Exception as exc:
        print(f"[4/4] Neo4j ingestion skipped/failed: {str(exc)[:200]}")
    finally:
        if builder is not None:
            builder.close()


if __name__ == "__main__":
    main()
