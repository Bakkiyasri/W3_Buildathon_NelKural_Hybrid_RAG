import json
import re
from pathlib import Path
from typing import Literal

from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from app.config import get_settings
from app.models.schemas import ActionProperties, SchemeScope

SchemeCategory = Literal[
    "quality_seed_programs",
    "productivity_demonstrations",
    "inputs_credit_insurance",
    "general_paddy_scheme",
]


class OfficerContacts(BaseModel):
    village_level: str = "Assistant Agricultural Officer (AAO)"
    block_level: str = "ASO / DAO / AO / ADA"
    district_level: str = "Joint Director of Agriculture (JDA)"


class ParsedScheme(BaseModel):
    scheme_id: str
    title: str
    category: SchemeCategory
    scope: SchemeScope = "all"
    anchor_url: str
    summary: str
    benefits_and_subsidies: list[str] = Field(default_factory=list)
    eligibility_conditions: list[str] = Field(default_factory=list)
    officers: OfficerContacts = Field(default_factory=OfficerContacts)
    is_kerala_excluded: bool = False
    exclusion_reason: str | None = None
    action_properties: ActionProperties = Field(default_factory=ActionProperties)


def _classify_category(text: str) -> SchemeCategory:
    t = text.lower()
    if "seed village" in t or "seed multiplication" in t or "foundation" in t:
        return "quality_seed_programs"
    if "cereals development" in t or "iamwarm" in t or "sri" in t or "ipm" in t:
        return "productivity_demonstrations"
    if any(
        k in t
        for k in ("insurance", "credit", "micronutrient", "soil", "inm", "hybrid")
    ):
        return "inputs_credit_insurance"
    return "general_paddy_scheme"


def _classify_scope(text: str) -> SchemeScope:
    t = text.lower()
    has_central = any(
        k in t for k in ("central", " Centrally", "nfsm", "pmfby", "national")
    )
    has_state = any(k in t for k in ("tamil nadu", "state", "tnau", "nadu"))
    if has_central and has_state:
        return "all"
    if has_central:
        return "central"
    if has_state:
        return "state"
    return "all"


def _detect_kerala_exclusion(title: str, body: str) -> tuple[bool, str | None]:
    combined = f"{title} {body}".lower()
    if "kerala" in combined or "crop insurance scheme: kerala" in combined:
        return (
            True,
            "Excluded for Tamil Nadu farmers: cross-state/Kerala-specific entry.",
        )
    return False, None


def _extract_officers(body: str) -> OfficerContacts:
    village = (
        "Assistant Agricultural Officer (AAO)"
        if "aao" in body.lower()
        else "Assistant Agricultural Officer (AAO)"
    )
    block_tokens = [
        tok for tok in ("ASO", "DAO", "AO", "ADA") if re.search(rf"\b{tok}\b", body)
    ]
    block = " / ".join(block_tokens) if block_tokens else "ASO / DAO / AO / ADA"
    district = (
        "Joint Director of Agriculture (JDA)"
        if "jda" in body.lower()
        else "Joint Director of Agriculture (JDA)"
    )
    return OfficerContacts(
        village_level=village, block_level=block, district_level=district
    )


def _split_bullet_lines(text: str, keywords: tuple[str, ...]) -> list[str]:
    lines = [ln.strip(" -•\t") for ln in text.splitlines() if ln.strip()]
    matched = [ln for ln in lines if any(k in ln.lower() for k in keywords)]
    return matched[:6] if matched else lines[:3]


def parse_tnau_schemes_html(
    html_path: str | None = None,
    source_url: str | None = None,
    output_json: str = "data/processed/schemes.json",
) -> list[ParsedScheme]:
    """Parse raw TNAU HTML into structured schemes with Kerala exclusion flags."""
    settings = get_settings()
    src_path = Path(html_path or settings.raw_html_path)
    if not src_path.is_file():
        raise FileNotFoundError(
            f"Raw HTML not found at {src_path}. Run Step 2 scraper first."
        )

    base_url = (source_url or settings.tnau_schemes_url).split("#")[0]
    soup = BeautifulSoup(src_path.read_text(encoding="utf-8"), "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    blocks: list[tuple[str, str, str]] = []

    # Primary pass: table rows containing scheme names/descriptions
    for idx, row in enumerate(soup.find_all("tr")):
        cells = [
            c.get_text(" ", strip=True)
            for c in row.find_all(["th", "td"])
            if c.get_text(strip=True)
        ]
        if len(cells) >= 2:
            title = cells[0][:140]
            body = "\n".join(cells[1:])
            if len(body) >= 25:
                blocks.append((f"row_{idx}", title, body))

    # Secondary pass: heading-delimited blocks if tables are sparse
    if len(blocks) < 3:
        for idx, heading in enumerate(soup.find_all(["h2", "h3", "h4"])):
            title = heading.get_text(" ", strip=True)
            parts: list[str] = []
            sib = heading.find_next_sibling()
            while sib and sib.name not in ("h2", "h3", "h4"):
                txt = sib.get_text(" ", strip=True)
                if txt:
                    parts.append(txt)
                sib = sib.find_next_sibling()
            if title and parts:
                blocks.append((f"sec_{idx}", title[:140], "\n".join(parts)))

    schemes: list[ParsedScheme] = []
    for raw_id, title, body in blocks:
        excluded, reason = _detect_kerala_exclusion(title, body)
        slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:48] or raw_id
        scheme = ParsedScheme(
            scheme_id=f"{raw_id}_{slug}",
            title=title,
            category=_classify_category(f"{title} {body}"),
            scope=_classify_scope(f"{title} {body}"),
            anchor_url=f"{base_url}#cs",
            summary=body[:400],
            benefits_and_subsidies=_split_bullet_lines(
                body,
                (
                    "subsidy",
                    "50%",
                    "cost",
                    "incentive",
                    "premium",
                    "rs",
                    "₹",
                    "training",
                ),
            ),
            eligibility_conditions=_split_bullet_lines(
                body,
                (
                    "farmer",
                    "eligible",
                    "district",
                    "small",
                    "marginal",
                    "category",
                    "condition",
                ),
            ),
            officers=_extract_officers(body),
            is_kerala_excluded=excluded,
            exclusion_reason=reason,
        )
        schemes.append(scheme)

    out_path = Path(output_json)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps([s.model_dump() for s in schemes], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return schemes
