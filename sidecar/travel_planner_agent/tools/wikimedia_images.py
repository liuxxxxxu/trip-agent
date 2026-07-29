from __future__ import annotations

import re

import requests
from pydantic import BaseModel


WIKIDATA_API_URL = "https://www.wikidata.org/w/api.php"
COMMONS_API_URL = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA_API_URLS = {
    "zh": "https://zh.wikipedia.org/w/api.php",
    "en": "https://en.wikipedia.org/w/api.php",
}
WIKIMEDIA_TIMEOUT_SECONDS = 5
WIKIPEDIA_TIMEOUT_SECONDS = 5
COMMONS_THUMB_WIDTH = 640
COMMONS_SEARCH_MAX_TERMS = 4
WIKIDATA_SEARCH_MAX_TERMS = 2
WIKIMEDIA_HEADERS = {
    "User-Agent": "travel-planner-agent/1.0 (local desktop travel planning app)"
}


class AttractionImage(BaseModel):
    image_url: str = ""
    image_source: str = "Wikimedia Commons"
    image_credit: str = ""
    image_license: str = ""
    image_page_url: str = ""


def _strip_html(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value).strip()


def _normalized_match_text(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def _candidate_text(candidate: dict[str, object]) -> str:
    values = [candidate.get("label"), candidate.get("description")]
    match = candidate.get("match")
    if isinstance(match, dict):
        values.append(match.get("text"))
    aliases = candidate.get("aliases")
    if isinstance(aliases, list):
        values.extend(aliases)
    return " ".join(value for value in values if isinstance(value, str))


def _contains_cjk(value: str) -> bool:
    return any("\u4e00" <= character <= "\u9fff" for character in value)


def _search_languages(place_name: str, city: str) -> list[str]:
    return ["zh", "en"] if _contains_cjk(f"{city}{place_name}") else ["en", "zh"]


_CITY_ENGLISH_ALIASES = {
    "南京": "Nanjing",
    "上海": "Shanghai",
    "合肥": "Hefei",
    "杭州": "Hangzhou",
    "苏州": "Suzhou",
}


_PLACE_ENGLISH_ALIASES = {
    "夫子庙": ["Nanjing Confucius Temple", "Confucius Temple Nanjing"],
    "秦淮河": ["Qinhuai River"],
    "总统府": ["Presidential Palace Nanjing"],
    "南京博物院": ["Nanjing Museum"],
    "老门东": ["Laomendong", "Old East Gate Nanjing"],
    "六朝博物馆": ["Six Dynasties Museum"],
    "牛首山": ["Niushou Mountain"],
    "高淳老街": ["Gaochun Old Street"],
    "颐和路": ["Yihe Road Nanjing"],
    "明故宫": ["Ming Palace Nanjing"],
    "玄武湖": ["Xuanwu Lake"],
    "中山陵": ["Sun Yat-sen Mausoleum"],
    "明孝陵": ["Ming Xiaoling Mausoleum"],
    "东方明珠": ["Oriental Pearl Tower"],
    "外滩": ["The Bund Shanghai"],
    "豫园": ["Yu Garden"],
    "上海博物馆": ["Shanghai Museum"],
}


_PLACE_SUFFIXES = (
    "历史文化景区",
    "文化旅游区",
    "历史文化街区",
    "旅游景区",
    "风景区",
    "景区",
    "第十一片区",
)


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    unique_values: list[str] = []
    for value in values:
        normalized = " ".join(value.split())
        if not normalized:
            continue
        key = normalized.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique_values.append(normalized)
    return unique_values


def _stripped_place_variants(place_name: str) -> list[str]:
    variants = [place_name]
    stripped = place_name
    for suffix in _PLACE_SUFFIXES:
        stripped = stripped.replace(suffix, "")
    stripped = stripped.strip(" -()（）")
    if stripped and stripped != place_name:
        variants.append(stripped)
    return _dedupe(variants)


def _known_place_aliases(place_name: str, city: str) -> list[str]:
    text = f"{city}{place_name}"
    aliases: list[str] = []
    for marker, marker_aliases in _PLACE_ENGLISH_ALIASES.items():
        if marker in text:
            aliases.extend(marker_aliases)
    return _dedupe(aliases)


def _image_search_texts(
    place_name: str, city: str, extra_search_terms: list[str] | None = None
) -> list[str]:
    city_name = city.strip()
    place = place_name.strip()
    city_alias = _CITY_ENGLISH_ALIASES.get(city_name, city_name)
    aliases = [*(extra_search_terms or []), *_known_place_aliases(place, city_name)]
    texts: list[str] = []
    for alias in aliases:
        alias_contains_city = city_alias and city_alias.casefold() in alias.casefold()
        if city_alias and not alias_contains_city:
            texts.append(f"{city_alias} {alias}")
        if alias_contains_city or not city_alias:
            texts.append(alias)
    for variant in _stripped_place_variants(place):
        if city_name:
            texts.append(f"{city_name} {variant}")
        texts.append(variant)
    return _dedupe(texts)


def _wikidata_entity_ids(
    payload: dict[str, object], place_name: str, city: str
) -> list[str]:
    raw_search = payload.get("search")
    if not isinstance(raw_search, list):
        return []
    place_match = _normalized_match_text(place_name)
    city_match = _normalized_match_text(city)
    strong_matches: list[str] = []
    place_only_matches: list[str] = []
    for item in raw_search:
        if not isinstance(item, dict):
            continue
        entity_id = item.get("id")
        if not isinstance(entity_id, str) or not entity_id.startswith("Q"):
            continue
        candidate_match = _normalized_match_text(_candidate_text(item))
        if place_match and place_match not in candidate_match:
            continue
        if not city_match or city_match in candidate_match:
            strong_matches.append(entity_id)
        else:
            place_only_matches.append(entity_id)
    return strong_matches + place_only_matches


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


def _commons_search_image(search_text: str) -> AttractionImage | None:
    response = requests.get(
        COMMONS_API_URL,
        params={
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": 6,
            "gsrsearch": search_text,
            "gsrlimit": 1,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
            "iiurlwidth": COMMONS_THUMB_WIDTH,
        },
        headers=WIKIMEDIA_HEADERS,
        timeout=WIKIMEDIA_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return _commons_image_from_payload(response.json())


def _commons_search_first_image(
    search_texts: list[str], *, max_terms: int = COMMONS_SEARCH_MAX_TERMS
) -> AttractionImage | None:
    for search_text in search_texts[:max_terms]:
        try:
            image = _commons_search_image(search_text)
        except Exception:
            continue
        if image is not None:
            return image
    return None


def _matching_title(title: str, match_terms: list[str]) -> bool:
    normalized_title = _normalized_match_text(title)
    if not normalized_title:
        return False
    for term in match_terms:
        normalized_term = _normalized_match_text(term)
        if len(normalized_term) >= 3 and (
            normalized_term in normalized_title or normalized_title in normalized_term
        ):
            return True
    return False


def _wikipedia_image_from_payload(
    payload: dict[str, object], match_terms: list[str]
) -> AttractionImage | None:
    query = payload.get("query")
    if not isinstance(query, dict):
        return None
    pages = query.get("pages")
    if not isinstance(pages, dict):
        return None
    for page in pages.values():
        if not isinstance(page, dict):
            continue
        title = page.get("title")
        if not isinstance(title, str) or not _matching_title(title, match_terms):
            continue
        thumbnail = page.get("thumbnail")
        original = page.get("original")
        image_url = ""
        if isinstance(thumbnail, dict) and isinstance(thumbnail.get("source"), str):
            image_url = thumbnail["source"].strip()
        elif isinstance(original, dict) and isinstance(original.get("source"), str):
            image_url = original["source"].strip()
        if not image_url:
            continue
        page_url = page.get("fullurl")
        return AttractionImage(
            image_url=image_url,
            image_source="Wikipedia",
            image_page_url=page_url.strip() if isinstance(page_url, str) else "",
        )
    return None


def _wikipedia_page_image(
    search_text: str, language: str, match_terms: list[str]
) -> AttractionImage | None:
    response = requests.get(
        WIKIPEDIA_API_URLS[language],
        params={
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": search_text,
            "gsrlimit": 1,
            "prop": "pageimages|info",
            "piprop": "thumbnail|original",
            "pithumbsize": COMMONS_THUMB_WIDTH,
            "inprop": "url",
        },
        headers=WIKIMEDIA_HEADERS,
        timeout=WIKIPEDIA_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return _wikipedia_image_from_payload(response.json(), match_terms)


def _wikipedia_first_page_image(
    search_texts: list[str], match_terms: list[str]
) -> AttractionImage | None:
    for search_text in search_texts[:COMMONS_SEARCH_MAX_TERMS]:
        for language in ("zh", "en"):
            try:
                image = _wikipedia_page_image(search_text, language, match_terms)
            except Exception:
                continue
            if image is not None:
                return image
    return None


def fetch_wikimedia_image(
    place_name: str,
    city: str,
    extra_search_terms: list[str] | None = None,
) -> AttractionImage | None:
    """Return Wikimedia image metadata for a place, or None when unavailable."""
    search_texts = _image_search_texts(place_name, city, extra_search_terms)
    if not search_texts:
        return None
    match_terms = _dedupe([place_name, *(extra_search_terms or []), *_stripped_place_variants(place_name)])
    if _contains_cjk(f"{city}{place_name}") or _known_place_aliases(
        place_name.strip(), city.strip()
    ) or extra_search_terms:
        image = _wikipedia_first_page_image(search_texts, match_terms)
        if image is not None:
            return image
        image = _commons_search_first_image(search_texts)
        if image is not None:
            return image
        if extra_search_terms and _contains_cjk(f"{city}{place_name}"):
            return None
    try:
        entity_ids = []
        for search_text in search_texts[:WIKIDATA_SEARCH_MAX_TERMS]:
            for language in _search_languages(place_name, city):
                try:
                    search_response = requests.get(
                        WIKIDATA_API_URL,
                        params={
                            "action": "wbsearchentities",
                            "format": "json",
                            "language": language,
                            "search": search_text,
                            "limit": 3,
                        },
                        headers=WIKIMEDIA_HEADERS,
                        timeout=WIKIMEDIA_TIMEOUT_SECONDS,
                    )
                    search_response.raise_for_status()
                    entity_ids = _wikidata_entity_ids(
                        search_response.json(), place_name=place_name, city=city
                    )
                except Exception:
                    continue
                if entity_ids:
                    break
            if entity_ids:
                break
        if not entity_ids:
            return _commons_search_first_image(search_texts)

        entity_response = requests.get(
            WIKIDATA_API_URL,
            params={
                "action": "wbgetentities",
                "format": "json",
                "ids": "|".join(entity_ids),
                "props": "claims",
            },
            headers=WIKIMEDIA_HEADERS,
            timeout=WIKIMEDIA_TIMEOUT_SECONDS,
        )
        entity_response.raise_for_status()
        entity_payload = entity_response.json()
        filename = next(
            (
                candidate_filename
                for entity_id in entity_ids
                if (candidate_filename := _p18_filename(entity_payload, entity_id))
            ),
            "",
        )
        if not filename:
            return _commons_search_first_image(search_texts)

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
            headers=WIKIMEDIA_HEADERS,
            timeout=WIKIMEDIA_TIMEOUT_SECONDS,
        )
        commons_response.raise_for_status()
        return _commons_image_from_payload(commons_response.json())
    except Exception:
        return None
