"""Read-only NDMA Sachet public RSS/CAP reader; never generates warnings."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import threading
import xml.etree.ElementTree as ET

FEED = "https://sachet.ndma.gov.in/cap_public_website/rss/rss_india.xml"
SOURCE = "https://sachet.ndma.gov.in/CapFeed"
NS = {"c": "urn:oasis:names:tc:emergency:cap:1.2"}
_XML_CACHE = {}
_XML_LOCK = threading.Lock()


def _root(raw):
    if len(raw) > 1_000_000 or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("Unsupported XML document")
    return ET.fromstring(raw)


def fetch_xml(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "sachet.ndma.gov.in":
        raise ValueError("Only official Sachet HTTPS sources are permitted")
    with _XML_LOCK:
        old = _XML_CACHE.get(url)
    headers = {"User-Agent": "civic-climate-app/1.0", "Accept": "application/xml"}
    if old and old.get("etag"):
        headers["If-None-Match"] = old["etag"]
    try:
        with urlopen(Request(url, headers=headers), timeout=8) as response:
            if urlparse(response.url).netloc != "sachet.ndma.gov.in":
                raise ValueError("Unexpected source redirect")
            raw = response.read(1_000_001)
            etag = response.headers.get("ETag")
    except HTTPError as exc:
        if exc.code != 304 or not old:
            raise
        # Reuse the original payload and its retrieval date, never an empty feed.
        return old["raw"]
    _root(raw)
    with _XML_LOCK:
        if len(_XML_CACHE) >= 64 and url not in _XML_CACHE:
            _XML_CACHE.pop(next(iter(_XML_CACHE)))
        _XML_CACHE[url] = {"raw": raw, "etag": etag,
            "content_retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return raw


def _time(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else None
    except (ValueError, TypeError, AttributeError):
        return None


def parse_cap(raw, source, now=None):
    root = _root(raw)
    if root.tag != "{" + NS["c"] + "}alert":
        raise ValueError("Expected CAP 1.2 alert")
    def text(node, field):
        return node.findtext("c:" + field, default="", namespaces=NS).strip()
    if text(root, "status") != "Actual" or text(root, "scope") != "Public":
        return []
    now = now or datetime.now(timezone.utc)
    result = []
    for info in root.findall("c:info", NS):
        expires, effective = text(info, "expires"), text(info, "effective")
        end, start = _time(expires), _time(effective)
        kind = text(root, "msgType")
        validity = "cancelled" if kind == "Cancel" else "expired" if end and end <= now else "not-yet-effective" if start and start > now else "within-validity-period" if end and start else "validity-unknown"
        result.append({"id": text(root, "identifier"), "agency": text(root, "sender"),
            "sender_name": text(info, "senderName"), "issued_at": text(root, "sent"),
            "message_type": kind, "references": text(root, "references"),
            "language": text(info, "language"), "event": text(info, "event"),
            "severity": text(info, "severity"), "urgency": text(info, "urgency"), "certainty": text(info, "certainty"),
            "effective_at": effective, "onset_at": text(info, "onset"), "expires_at": expires,
            "headline": text(info, "headline"), "description": text(info, "description"), "instruction": text(info, "instruction"),
            "areas": [text(area, "areaDesc") for area in info.findall("c:area", NS)],
            "area_geometry": [{"description":text(area,"areaDesc"),
                "polygons":[x.text or '' for x in area.findall('c:polygon',NS)],
                "circles":[x.text or '' for x in area.findall('c:circle',NS)]}
                for area in info.findall('c:area',NS)],
            "validity": validity, "source": source})
    return result


def official_alerts(fetch=fetch_xml, limit=8, now=None):
    """Bounded national feed preview; no location matching or all-clear claim."""
    checked = now or datetime.now(timezone.utc)
    result = {"available": False, "source": SOURCE, "feed": FEED,
        "retrieved_at": checked.isoformat(timespec="seconds"), "alerts": [],
        "coverage": "National feed preview; not filtered to your location. Bounded latest-item sample, not a complete warning service.",
        "notice": "Read agency instructions and the official source. Missing, expired, cancelled or unavailable alerts never mean an all-clear. Updates may supersede earlier messages; consult the official portal for the current situation."}
    try:
        root = _root(fetch(FEED))
        if root.tag != "rss":
            raise ValueError("Expected RSS")
        items = root.findall("./channel/item")
        links = []
        for item in items:
            link = item.findtext("link", "").strip()
            parsed = urlparse(link)
            ids = parse_qs(parsed.query).get("identifier", [])
            if parsed.scheme == "https" and parsed.netloc == "sachet.ndma.gov.in" and parsed.path == "/cap_public_website/FetchXMLFile" and len(ids) == 1 and re.fullmatch(r"[0-9]{1,30}", ids[0]):
                if link not in links:
                    links.append(link)
        selected = links[:max(1, min(limit, 12))]
        def one(link):
            try:
                return parse_cap(fetch(link), link, checked), False
            except (OSError, ValueError, ET.ParseError):
                return [], True
        with ThreadPoolExecutor(max_workers=3) as pool:
            responses = list(pool.map(one, selected))
        result.update(available=True, alerts=[alert for rows, _ in responses for alert in rows],
            feed_item_count=len(items), sampled_items=len(selected), failed_items=sum(failed for _, failed in responses),
            feed_published_at=root.findtext("./channel/pubDate"))
        if fetch is fetch_xml:
            with _XML_LOCK:
                result["feed_content_retrieved_at"] = _XML_CACHE.get(FEED, {}).get("content_retrieved_at")
    except (OSError, ValueError, ET.ParseError):
        result["error"] = "Official feed unavailable. Open Sachet directly; no alert or all-clear is inferred."
    return result
