from __future__ import annotations

import re

import requests
from pydantic import BaseModel


WIKIDATA_API_URL = "https://www.wikidata.org/w/api.php"
COMMONS_API_URL = "https://commons.wikimedia.org/w/api.php"
WIKIMEDIA_TIMEOUT_SECONDS = 10
COMMONS_THUMB_WIDTH = 640


class AttractionImage(BaseModel):
    image_url: str = ""
    image_source: str = "Wikimedia Commons"
    image_credit: str = ""
    image_license: str = ""
    image_page_url: str = ""


def _strip_html(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value).strip()


def _first_wikidata_entity_id(payload: dict[str, object]) -> str:
    raw_search = payload.get("search")
    if not isinstance(raw_search, list):
        return ""
    for item in raw_search:
        if not isinstance(item, dict):
            continue
        entity_id = item.get("id")
        if isinstance(entity_id, str) and entity_id.startswith("Q"):
            return entity_id
    return ""


def _p18_filename(payload: dict[str, object], entity_id: str) -> str:
    entities = payload.get("entities")
    if not isinstance(entities, dict):
        return ""
    entity = entities.get(entity_id)
    if not isinstance(entity, dict):
        return ""
    claims = entity.get("claims")
    if not isinstance(claims, dict):
        return ""
    p18_claims = claims.get("P18")
    if not isinstance(p18_claims, list):
        return ""
    for claim in p18_claims:
        if not isinstance(claim, dict):
            continue
        mainsnak = claim.get("mainsnak")
        if not isinstance(mainsnak, dict):
            continue
        datavalue = mainsnak.get("datavalue")
        if not isinstance(datavalue, dict):
            continue
        value = datavalue.get("value")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _commons_image_from_payload(payload: dict[str, object]) -> AttractionImage | None:
    query = payload.get("query")
    if not isinstance(query, dict):
        return None
    pages = query.get("pages")
    if not isinstance(pages, dict):
        return None
    for page in pages.values():
        if not isinstance(page, dict):
            continue
        imageinfo = page.get("imageinfo")
        if not isinstance(imageinfo, list) or not imageinfo:
            continue
        first_info = imageinfo[0]
        if not isinstance(first_info, dict):
            continue
        image_url = first_info.get("thumburl") or first_info.get("url")
        if not isinstance(image_url, str) or not image_url.strip():
            return None
        description_url = first_info.get("descriptionurl")
        extmetadata = first_info.get("extmetadata")
        credit = ""
        license_name = ""
        if isinstance(extmetadata, dict):
            artist = extmetadata.get("Artist")
            if isinstance(artist, dict) and isinstance(artist.get("value"), str):
                credit = _strip_html(artist["value"])
            license_info = extmetadata.get("LicenseShortName") or extmetadata.get("UsageTerms")
            if isinstance(license_info, dict) and isinstance(license_info.get("value"), str):
                license_name = _strip_html(license_info["value"])
        return AttractionImage(
            image_url=image_url.strip(),
            image_credit=credit,
            image_license=license_name,
            image_page_url=description_url.strip() if isinstance(description_url, str) else "",
        )
    return None


def fetch_wikimedia_image(place_name: str, city: str) -> AttractionImage | None:
    """Return Wikimedia image metadata for a place, or None when unavailable."""
    search_text = " ".join(part.strip() for part in (city, place_name) if part.strip())
    if not search_text:
        return None
    try:
        search_response = requests.get(
            WIKIDATA_API_URL,
            params={
                "action": "wbsearchentities",
                "format": "json",
                "language": "en",
                "search": search_text,
                "limit": 3,
            },
            timeout=WIKIMEDIA_TIMEOUT_SECONDS,
        )
        search_response.raise_for_status()
        entity_id = _first_wikidata_entity_id(search_response.json())
        if not entity_id:
            return None

        entity_response = requests.get(
            WIKIDATA_API_URL,
            params={
                "action": "wbgetentities",
                "format": "json",
                "ids": entity_id,
                "props": "claims",
            },
            timeout=WIKIMEDIA_TIMEOUT_SECONDS,
        )
        entity_response.raise_for_status()
        filename = _p18_filename(entity_response.json(), entity_id)
        if not filename:
            return None

        commons_response = requests.get(
            COMMONS_API_URL,
            params={
                "action": "query",
                "format": "json",
                "prop": "imageinfo",
                "titles": f"File:{filename}",
                "iiprop": "url|extmetadata",
                "iiurlwidth": COMMONS_THUMB_WIDTH,
            },
            timeout=WIKIMEDIA_TIMEOUT_SECONDS,
        )
        commons_response.raise_for_status()
        return _commons_image_from_payload(commons_response.json())
    except Exception:
        return None
