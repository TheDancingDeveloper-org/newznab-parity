"""HTTP fetch and Newznab XML parsing."""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional

import requests

from .config import Indexer

NEWZNAB_NS = "http://www.newznab.com/DTD/2010/feeds/attributes/"
NS = {"newznab": NEWZNAB_NS}

REQUEST_TIMEOUT = 30

# Seconds to wait before every request; set from --request-delay.
_request_delay = 1.0
_last_request = 0.0


def set_request_delay(seconds: float) -> None:
    global _request_delay
    _request_delay = max(0.0, seconds)


def http_get(url: str) -> requests.Response:
    """GET with a polite minimum spacing between requests."""
    global _last_request
    wait = _request_delay - (time.monotonic() - _last_request)
    if wait > 0:
        time.sleep(wait)
    try:
        return requests.get(url, timeout=REQUEST_TIMEOUT)
    finally:
        _last_request = time.monotonic()


@dataclass
class ParsedResponse:
    """Parsed Newznab RSS response."""

    raw_xml: str
    root: Optional[ET.Element] = None
    is_error: bool = False
    error_code: Optional[int] = None
    error_desc: Optional[str] = None
    offset: Optional[int] = None
    total: Optional[int] = None
    items: list = field(default_factory=list)
    channel_title: Optional[str] = None


@dataclass
class ParsedItem:
    """Parsed Newznab RSS item."""

    title: Optional[str] = None
    guid: Optional[str] = None
    link: Optional[str] = None
    pub_date: Optional[str] = None
    category_text: Optional[str] = None
    description: Optional[str] = None
    enclosure_url: Optional[str] = None
    enclosure_length: Optional[int] = None
    enclosure_type: Optional[str] = None
    attrs: dict = field(default_factory=dict)  # name -> list of values


def fetch_api(indexer: Indexer, params: dict) -> ParsedResponse:
    """Fetch and parse a Newznab API response."""
    resp = http_get(indexer.api_url(params))
    resp.raise_for_status()
    return parse_response(resp.text)


def error_response(exc: Exception) -> ParsedResponse:
    # Exception text from requests can include the URL, and so the key.
    return ParsedResponse(raw_xml="", is_error=True, error_desc=type(exc).__name__)


def _int(value: Optional[str]) -> Optional[int]:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def parse_response(xml_text: str) -> ParsedResponse:
    """Parse a Newznab XML response into structured data."""
    result = ParsedResponse(raw_xml=xml_text)

    try:
        root = ET.fromstring(xml_text)
        result.root = root
    except ET.ParseError:
        return result

    if root.tag == "error":
        result.is_error = True
        result.error_code = _int(root.get("code", "0"))
        result.error_desc = root.get("description", "")
        return result

    channel = root.find("channel")
    if channel is None:
        return result

    title_el = channel.find("title")
    if title_el is not None:
        result.channel_title = title_el.text

    resp_el = channel.find("newznab:response", NS)
    if resp_el is not None:
        result.offset = _int(resp_el.get("offset"))
        result.total = _int(resp_el.get("total"))

    for item_el in channel.findall("item"):
        item = ParsedItem()
        for attr, tag in (
            ("title", "title"),
            ("guid", "guid"),
            ("link", "link"),
            ("pub_date", "pubDate"),
            ("category_text", "category"),
            ("description", "description"),
        ):
            el = item_el.find(tag)
            if el is not None:
                setattr(item, attr, el.text)

        enc = item_el.find("enclosure")
        if enc is not None:
            item.enclosure_url = enc.get("url")
            item.enclosure_length = _int(enc.get("length") or None)
            item.enclosure_type = enc.get("type")

        for attr_el in item_el.findall("newznab:attr", NS):
            name = attr_el.get("name")
            if name:
                item.attrs.setdefault(name, []).append(attr_el.get("value"))

        result.items.append(item)

    return result


def get_attr(item: ParsedItem, name: str) -> Optional[str]:
    """Get first value of a newznab attribute."""
    vals = item.attrs.get(name, [])
    return vals[0] if vals else None


def get_attrs(item: ParsedItem, name: str) -> list:
    """Get all values of a newznab attribute."""
    return item.attrs.get(name, [])
