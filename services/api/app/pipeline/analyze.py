"""Core multilingual analysis: our routing classifier plus deterministic safety and priority rules.

Original text is preserved by the caller; this module receives the PII-masked text only.
Output follows Spec B §5.1 `Analysis` plus an `analysis_source` field."""
import re
import time
import uuid

from pydantic import BaseModel, Field

from ..ai.localize import localize
from ..ml import classifier, embeddings
from ..refdata import DEPARTMENT_IDS, department, ward_by_mention, ward_for_point
from . import multi, safety, scoring

URGENCY = ["critical", "high", "medium", "low"]
HAZARD_DEPARTMENT = {"live_wire": "power", "open_manhole": "drainage"}   # keyword hazards with one obvious owner
DISTRESS_WORDS = ["please help", "urgent", "immediately", "dying", "scared", "fed up", "nobody is responding", "sick",
                  "कृपया", "तुरंत", "जल्दी", "help karo", "jaldi"]
VULNERABLE_WORDS = {"children": ["child", "children", "kids", "school", "बच्च", "bachon", "bacche"],
                    "elderly": ["old age", "elderly", "senior citizen", "बुज़ुर्ग", "buzurg"],
                    "pregnant": ["pregnant", "गर्भवती"]}


class Issue(BaseModel):
    summary_en: str = ""
    category: str = "other"
    text: str = ""          # the citizen's own words for this problem (several problems in one message)


class Analysis(BaseModel):
    language: str = "en"
    script: str = "native"
    is_code_mixed: bool = False
    cleaned_original: str = ""
    text_en: str = ""
    title: dict = Field(default_factory=dict)
    summary_en: str = ""
    formal_text: dict = Field(default_factory=dict)
    issues: list[Issue] = Field(default_factory=list)
    category: str = "other"
    sub_department: str = ""
    secondary_categories: list[str] = Field(default_factory=list)
    category_evidence: list[str] = Field(default_factory=list)
    location_mentions: list[str] = Field(default_factory=list)
    fields: dict = Field(default_factory=dict)
    urgency: str = "medium"
    hazards: list[str] = Field(default_factory=list)
    vulnerable: list[str] = Field(default_factory=list)
    sentiment: str = "concerned"
    distress_score: float = 0.0
    is_emergency: bool = False
    spam_likelihood: float = 0.0


def _clean_cat(c):
    return c if c in DEPARTMENT_IDS else "other"


def fallback_analysis(masked: str, lid: dict, cls: dict, emergency: dict) -> dict:
    """Deterministic analysis from the classifier, safety keywords and the department reference data."""
    t = masked.lower()
    cat = cls["department"]
    hazards = list(emergency["hazards"])
    urgency = "critical" if emergency["is_emergency"] else "high" if hazards else "medium"
    vulnerable = [k for k, ws in VULNERABLE_WORDS.items() if any(w in t for w in ws)]
    if "children" in vulnerable and "school" in t and "near_school" not in hazards:
        hazards.append("near_school")
    distress = min(1.0, 0.25 * sum(w in t for w in DISTRESS_WORDS))
    words = masked.split()
    title = " ".join(words[:8]) + ("…" if len(words) > 8 else "")
    dep_en = department(cat)["name"]["en"]
    w = ward_by_mention(masked)
    is_en = lid["language"] == "en"
    return {
        "language": lid["language"], "script": lid["script"], "is_code_mixed": lid["is_code_mixed"],
        "cleaned_original": masked, "text_en": masked if is_en else "",
        "title": {"original": title, "en": title if is_en else f"{dep_en} complaint"},
        "summary_en": (masked[:240] if is_en else f"{dep_en} complaint (original in {lid['language']})"),
        "formal_text": {"original": masked, "en": masked if is_en else ""},
        "issues": [{"summary_en": dep_en, "category": cat}], "category": cat, "sub_department": "",
        "secondary_categories": [], "category_evidence": [], "location_mentions": [w["name"]] if w else [],
        "fields": {}, "urgency": urgency, "hazards": sorted(set(hazards)), "vulnerable": vulnerable,
        "sentiment": "distressed" if distress >= 0.5 else "concerned", "distress_score": round(distress, 2),
        "is_emergency": emergency["is_emergency"], "spam_likelihood": safety.spam_score(masked)[0],
    }


def analyze(original_text: str, location: dict | None = None, images=None) -> dict:
    """Full per-complaint analysis. Returns a dict with analysis, routing, priority, geo, embedding."""
    t0 = time.perf_counter()
    text = safety.normalize(original_text)
    masked = safety.mask_pii(text)
    lid = safety.identify_language(masked)
    emergency = safety.detect_emergency(masked)

    cls = classifier.predict(masked)
    rule = next((d for h, d in HAZARD_DEPARTMENT.items() if h in emergency["hazards"]), None)
    routing = scoring.route(cls, rule)
    a = fallback_analysis(masked, lid, {**cls, "department": routing["department"]}, emergency)
    a["analysis_source"] = "model"
    parts = multi.detect(masked, cls) if not rule else []      # several problems in one message -> one draft each
    if parts:
        a["issues"] = [{"summary_en": p["text"] if lid["language"] == "en" else department(p["category"])["name"]["en"],
                        "category": p["category"], "text": p["text"]} for p in parts]
    routing["sub_department"] = None
    routing["secondary_departments"] = [c for c in a.get("secondary_categories", []) if c in DEPARTMENT_IDS and c != routing["department"]]

    prio = scoring.priority(a["urgency"], a["hazards"], emergency["is_emergency"], a.get("distress_score", 0),
                            a.get("vulnerable", []), 1)
    geo = resolve_location(location, a.get("location_mentions", []), masked)
    emb_text = a.get("text_en") or a.get("cleaned_original") or masked
    return {
        "text": text, "masked": masked, "analysis": a, "classifier": cls, "routing": routing, "priority": prio,
        "emergency": emergency, "location": geo, "embedding": embeddings.embed(emb_text),
        "embedding_kind": embeddings.mode(),
        "pipeline_ms": int((time.perf_counter() - t0) * 1000),
    }


def split_issue(res: dict, issue: dict) -> dict:
    """One analysis result per issue of a multi-issue complaint (Spec B §6 step 8). Hazards and priority stay shared."""
    a = res["analysis"]
    summary = issue.get("summary_en") or a.get("summary_en", "")
    cat = _clean_cat(issue.get("category"))
    own = (issue.get("text") or "").strip()
    original = own or localize(summary, a["language"])["original"]
    routing = scoring.route(classifier.predict(own or summary))
    if routing["department"] != cat:   # a disagreeing classifier goes to a human
        routing.update(department=cat, method="auto_flagged", needs_review=True,
                       explanation_en=f"Split from a multi-issue complaint and routed to {department(cat)['name']['en']}; "
                                      f"our model suggested {routing['department']}, so a human reviews it.")
    routing.update(sub_department=None, secondary_departments=[])
    words = original.split()
    title = " ".join(words[:8]) + ("…" if len(words) > 8 else "")
    title_en = title if a["language"] == "en" else summary
    return {**res, "routing": routing, "embedding": embeddings.embed(own or summary),
            "analysis": {**a, "category": cat, "summary_en": summary, "text_en": summary if a["language"] == "en" else "",
                         "cleaned_original": original, "issues": [issue], "secondary_categories": [],
                         "sub_department": "", "title": {"original": title, "en": title_en},
                         "formal_text": {"original": original, "en": summary if a["language"] == "en" else ""}}}


def resolve_location(loc: dict | None, mentions: list[str], text: str) -> dict | None:
    """GPS/pin -> ward (nearest-centroid Voronoi). Text mention -> ward centroid (source 'text').
    Never fabricates coordinates: no evidence -> None."""
    if loc and loc.get("lat") is not None and loc.get("lng") is not None:
        w = ward_for_point(loc["lat"], loc["lng"])
        out = {**loc, "source": loc.get("source", "gps")}
        if w:
            out.update(ward_id=w["id"], ward_name=w["name"], zone=w["zone"])
        return out
    for m in mentions + [text]:
        w = ward_by_mention(m or "")
        if w:
            return {"lat": w["lat"], "lng": w["lng"], "ward_id": w["id"], "ward_name": w["name"], "zone": w["zone"],
                    "source": "text", "address": m if m != text else w["name"], "accuracy_m": 1500}
    return None


def to_draft(res: dict, media_ids: list[str] | None = None, officer: dict | None = None) -> dict:
    a, r, p = res["analysis"], res["routing"], res["priority"]
    lang = a["language"]
    req = [f["key"] for f in department(r["department"])["required_fields"]]
    missing = [k for k in req if k not in (a.get("fields") or {}) and not (k in ("location_detail", "address") and res["location"])]
    rp = {**r}
    if officer:
        rp.update(officer_name=officer.get("name"), office_name=officer.get("office_name"))
    return {
        "draft_id": str(uuid.uuid4()),
        "title": {"original": a["title"].get("original", ""), "en": a["title"].get("en", ""), "lang": lang},
        "formal_text": {"original": a["formal_text"].get("original", ""), "en": a["formal_text"].get("en", ""), "lang": lang},
        "summary_en": a.get("summary_en", ""), "cleaned_original": a.get("cleaned_original", ""),
        "category": r["department"], "sub_department": r.get("sub_department"), "urgency": p["level"],
        "hazards": a.get("hazards", []), "location": res["location"], "media_ids": media_ids or [],
        "fields": a.get("fields") or {}, "missing_fields": missing,
        "routing_preview": rp,
        "priority_preview": {"score": p["score"], "level": p["level"], "factors": p["factors"], "sla_hours": p["sla_hours"]},
    }


_LOC_RX = re.compile(r"(near|opposite|beside|behind|daggara|ke paas|పక్కన|దగ్గర|के पास)\s+[\w\s]{2,30}", re.I)
