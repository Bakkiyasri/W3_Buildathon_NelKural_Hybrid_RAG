from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from app.config import get_settings
from app.models.schemas import ScrapedDocument


class AuthenticationRequiredError(PermissionError):
    """Raised when the target portal requires login/authentication."""


AUTH_STATUS_CODES = {401, 403, 407}
AUTH_URL_HINTS = ("login", "signin", "sign-in", "auth", "sso", "session_expired")
AUTH_TEXT_HINTS = (
    "please log in",
    "sign in to continue",
    "unauthorized access",
    "access denied",
    "enter your password",
    "authentication required",
)


def _assert_not_auth_wall(response: requests.Response, soup: BeautifulSoup) -> None:
    """Explicitly fail if the response looks like a login page or auth error."""
    if response.status_code in AUTH_STATUS_CODES:
        raise AuthenticationRequiredError(
            f"Authentication required (HTTP {response.status_code}) for {response.url}"
        )

    final_url = response.url.lower()
    if any(hint in final_url for hint in AUTH_URL_HINTS):
        raise AuthenticationRequiredError(
            f"Redirected to an authentication URL: {response.url}"
        )

    # Silent HTTP 200 login form check
    has_password_input = soup.find("input", {"type": "password"}) is not None
    page_text_sample = soup.get_text(" ", strip=True)[:3000].lower()
    has_auth_phrase = any(hint in page_text_sample for hint in AUTH_TEXT_HINTS)

    if has_password_input or (has_auth_phrase and len(page_text_sample) < 1200):
        raise AuthenticationRequiredError(
            f"Detected a login/auth wall in HTML returned from {response.url}"
        )


def scrape_tnau_paddy_schemes(
    url: str | None = None,
    save_snapshot: bool = True,
    timeout: int = 20,
) -> ScrapedDocument:
    """Fetch and cleanly parse the TNAU Paddy Schemes page using BeautifulSoup."""
    settings = get_settings()
    target_url = url or settings.tnau_schemes_url
    parsed = urlparse(target_url)
    anchor = parsed.fragment or "cs"

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
    }

    response = requests.get(target_url, headers=headers, timeout=timeout)
    response.encoding = response.apparent_encoding or "utf-8"

    soup = BeautifulSoup(response.text, "html.parser")
    _assert_not_auth_wall(response, soup)
    response.raise_for_status()

    # Remove non-content noise before extracting text
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    if save_snapshot:
        out_path = Path(settings.raw_html_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(response.text, encoding="utf-8")

    title = soup.title.get_text(strip=True) if soup.title else "TNAU Paddy Schemes"
    headings = soup.find_all(["h1", "h2", "h3", "h4", "strong", "b"])
    clean_text = soup.get_text(separator="\n", strip=True)

    return ScrapedDocument(
        source_url=target_url,
        anchor=anchor,
        http_status=response.status_code,
        page_title=title,
        raw_text=clean_text,
        section_count=len(headings),
    )
