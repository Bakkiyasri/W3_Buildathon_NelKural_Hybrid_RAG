import json
from datetime import datetime, timezone
from pathlib import Path
from bs4 import BeautifulSoup

from app.config import get_settings
from app.models.schemas import ScrapedDocument
from app.services.scraper import (
    AuthenticationRequiredError,
    _assert_not_auth_wall,
    scrape_tnau_paddy_schemes,
)


def _snapshot_meta_path(html_path: Path) -> Path:
    return html_path.with_suffix(".meta.json")


def save_atomic_snapshot(html: str, source_url: str, http_status: int) -> Path:
    settings = get_settings()
    html_path = Path(settings.raw_html_path)
    html_path.parent.mkdir(parents=True, exist_ok=True)

    tmp_path = html_path.with_suffix(".html.tmp")
    tmp_path.write_text(html, encoding="utf-8")
    tmp_path.replace(html_path)

    meta = {
        "source_url": source_url,
        "http_status": http_status,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "bytes": len(html.encode("utf-8")),
    }
    _snapshot_meta_path(html_path).write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )
    return html_path


def load_offline_snapshot(source_url: str | None = None) -> ScrapedDocument:
    settings = get_settings()
    html_path = Path(settings.raw_html_path)
    if not html_path.is_file():
        raise FileNotFoundError(f"No offline snapshot found at {html_path}")

    html = html_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    class _CachedResponse:
        status_code = 200
        url = source_url or settings.tnau_schemes_url

    _assert_not_auth_wall(_CachedResponse(), soup)  # type: ignore[arg-type]

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    title = (
        soup.title.get_text(strip=True)
        if soup.title
        else "TNAU Paddy Schemes (Snapshot)"
    )
    headings = soup.find_all(["h1", "h2", "h3", "h4", "strong", "b"])
    clean_text = soup.get_text(separator="\n", strip=True)

    doc = ScrapedDocument(
        source_url=source_url or settings.tnau_schemes_url,
        anchor="cs",
        http_status=200,
        page_title=title,
        raw_text=clean_text,
        section_count=len(headings),
    )
    doc.action_properties.deepeval_scores["offline_snapshot_used"] = 1.0
    return doc


def scrape_with_snapshot_fallback(
    url: str | None = None,
) -> tuple[ScrapedDocument, str]:
    """Try live scrape first; fall back to verified offline HTML snapshot on network failure."""
    try:
        doc = scrape_tnau_paddy_schemes(url=url, save_snapshot=True)
        raw_path = Path(get_settings().raw_html_path)
        if raw_path.is_file():
            save_atomic_snapshot(
                raw_path.read_text(encoding="utf-8"),
                doc.source_url,
                doc.http_status,
            )
        return doc, "live_fetch"
    except AuthenticationRequiredError:
        raise
    except Exception:
        doc = load_offline_snapshot(source_url=url)
        return doc, "offline_snapshot"
