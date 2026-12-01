"""Seed the demo city (Spec B §7.6, master §14–15). Idempotent: wipes demo tables first.

- 7 demo accounts (master §14) + one officer per department per zone (supervisor/admin cover all).
- 200 assets, grievances from data/seed/complaints.jsonl over the last 180 virtual days with a monsoon bump,
  status mix, log-normal resolution times, ratings 3–5, real hash-chained timelines, embeddings.
- Story scenarios: live wire (Kukatpally), Miyapur pothole incident (32 supporters), Charminar/Falaknuma
  contaminated-water spike (last 48 h), suspicious streetlight closure (Ameerpet), Malakpet drainage reopened 3x.
- model_versions v1. Every demo account's password is its username (demo data only; see DEMO_ACCOUNTS.md).
- Staff work: officer messages, supervisor routing corrections and review decisions, decided appeals, reassignments.
Usage: python ml/seed_db.py [--n 600]
"""
import argparse
import io
import json
import math
import random
import sys
import uuid
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import delete  # noqa: E402

from app.core import clock, storage  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.db import create_all, session_scope  # noqa: E402
from app.ml import classifier, embeddings  # noqa: E402
from app.models import (AlertRow, Comment, Post, PostLike, RewardEvent, Appeal, Asset, ChatSession, Grievance, Incident, LiveEvent, Media,  # noqa: E402
                        Message, ModelVersion, Notification, Profile, RoutingCorrection, Setting, Supporter,
                        TimelineEvent)
from app.pipeline import audit, scoring  # noqa: E402
from app.refdata import departments, wards  # noqa: E402



def password_for(username: str) -> str:
    """Demo accounts only: the password is the username, so anyone trying the demo can sign in."""
    return username


DEPTS = [d["id"] for d in departments() if d["id"] != "other"]
ZONE_CODE = {"Serilingampally": "SLP", "Kukatpally": "KKP", "Khairatabad": "KHB", "Secunderabad": "SEC", "Charminar": "CHR", "LB Nagar": "LBN"}
DEMO = [
    ("citizen", "lakshmi", "Lakshmi Devi", "en", None, [], "Kukatpally", None),
    ("citizen", "imran", "Imran Khan", "hi", None, [], "Charminar", None),
    ("citizen", "bob", "Bob Mathew", "en", None, [], "Kondapur", None),
    ("citizen", "sunita", "Sunita Rao", "hi", None, [], "LB Nagar", None),
    ("officer", "ravi.roads", "Ravi Kumar", "en", "roads", ["Kukatpally", "Serilingampally"], "Kukatpally", "AE Roads"),
    ("officer", "sunitha.lights", "Sunitha Reddy", "en", "streetlights", ["Kukatpally", "Khairatabad", "Serilingampally"], "Khairatabad", "AE Electrical"),
    ("officer", "farhan.water", "Farhan Ali", "en", "water", ["Charminar"], "Charminar", "Manager, Water Supply"),
    ("supervisor", "supervisor", "Deputy Commissioner", "en", None, [], None, "Deputy Commissioner"),
    ("admin", "admin", "Commissioner's Office", "en", None, [], None, "Commissioner"),
]
FIRST = ["Anil", "Swathi", "Mahesh", "Ayesha", "Srinivas", "Priya", "Kiran", "Sameer", "Divya", "Rahul", "Nazia", "Venkat"]
LAST = ["Rao", "Sharma", "Reddy", "Khan", "Naidu", "Goud", "Siddiqui", "Varma", "Patel", "Chary"]
ASSET_TYPES = {"streetlights": ("streetlight", "SL"), "drainage": ("drain", "DR"), "water": ("water_pipe", "WP"),
               "sanitation": ("bin", "BN"), "roads": ("road_segment", "RD"), "traffic": ("signal", "TS")}
STATUS_MIX = [("closed", .60), ("in_progress", .15), ("assigned", .12), ("resolved_pending_verification", .06),
              ("needs_review", .04), ("reopened", .03)]
RES_MEDIAN_H = {"roads": 70, "sanitation": 30, "water": 36, "streetlights": 50, "power": 20, "drainage": 45, "traffic": 40,
                "health": 60, "education": 90, "town_planning": 140, "other": 100}


def ward_by_name(name):
    return next(w for w in wards() if w["name"] == name)


def jitter(rng, w, m=700):
    r, a = m * math.sqrt(rng.random()), rng.random() * 2 * math.pi
    return w["lat"] + r * math.cos(a) / 111000, w["lng"] + r * math.sin(a) / (111000 * math.cos(math.radians(w["lat"])))


def local_id(username: str) -> str:
    """Stable id per demo username, so a re-seed keeps the same accounts."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"demo:{username}"))


def wipe(db):
    for m in (Comment, PostLike, RewardEvent, Post, LiveEvent, Notification, AlertRow, RoutingCorrection, Appeal, Message, ChatSession, Supporter,
              TimelineEvent, Media, Grievance, Incident, Asset, ModelVersion, Profile, Setting):
        db.execute(delete(m))




def seed_people(db, rng):
    people = {}
    for role, uname, name, lang, dep, zones, home, desig in DEMO:
        wids = [w["id"] for w in wards() if w["zone"] in zones]
        hw = ward_by_name(home) if role == "citizen" and home else None
        p = Profile(id=local_id(uname), role=role, name=name, username=uname, password_hash=hash_password(password_for(uname)),
                    preferred_language=lang, home_lat=hw["lat"] if hw else None, home_lng=hw["lng"] if hw else None,
                    home_label=home if hw else None,
                    department_id=dep, ward_ids=wids, zone=zones[0] if zones else None, designation=desig,
                    office_name=f"GHMC {home} Circle Office" if home else "GHMC Head Office", office_phone=None)
        db.add(p)
        people[uname] = p
    covered = {(p.department_id, z) for _, e, _, _, _, zs, _, _ in DEMO for p in [people[e]] if p.department_id for z in zs}
    for zone, code in ZONE_CODE.items():
        for dep in DEPTS:
            if (dep, zone) in covered:
                continue
            nm = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
            uname = f"{dep}.{code.lower()}"
            db.add(Profile(id=local_id(uname), role="officer", name=nm, username=uname, password_hash=hash_password(password_for(uname)),
                           department_id=dep,
                           ward_ids=[w["id"] for w in wards() if w["zone"] == zone], zone=zone,
                           designation=f"AE {dep.replace('_', ' ').title()}", office_name=f"{zone} Zonal Office"))
    db.flush()
    return people


def seed_assets(db, rng, n=200):
    out, i = [], 0
    types = list(ASSET_TYPES.items())
    while i < n:
        w = wards()[i % len(wards())]
        dep, (t, pre) = types[i % len(types)]
        lat, lng = jitter(rng, w, 900)
        a = Asset(id=f"{pre}-{w['id'].split('-')[1]}-{i:04d}", type=t, label_en=f"{t.replace('_', ' ').title()} near {w['name']}",
                  ward_id=w["id"], lat=lat, lng=lng)
        db.add(a)
        out.append((dep, a))
        i += 1
    db.flush()
    return out


def officer_for(db, dep, ward_id):
    from sqlalchemy import select
    offs = db.execute(select(Profile).where(Profile.role == "officer", Profile.department_id == dep)).scalars().all()
    return next((o for o in offs if ward_id in (o.ward_ids or [])), offs[0] if offs else None)


def make_grievance(db, gid, row, created, status, rng, citizen=None, w=None, lat=None, lng=None, support=1, asset=None):
    w = w or next(x for x in wards() if x["id"] == row["ward_id"])
    if lat is None:
        lat, lng = jitter(rng, w)
    cat = row["category"]
    cls = classifier.predict(row["text_original"])
    routing = scoring.route(cls)
    if routing["department"] != cat:   # seed history: a human already corrected the routing to the dataset label
        routing = {**routing, "department": cat, "method": "human", "needs_review": False,
                   "explanation_en": f"Re-routed by a supervisor (model suggested {routing['department']})"}
    hz = row.get("hazards", [])
    prio = scoring.priority(row["urgency"], hz, row["urgency"] == "critical", 0.2, [], support)
    off = officer_for(db, cat, w["id"])
    g = Grievance(id=gid, citizen_id=citizen.id if citizen else None, language=row["language"], script=row["script"],
                  is_code_mixed=row["is_code_mixed"], description_original=row["text_original"],
                  description_masked=row["text_original"], description_en=row["text_en"],
                  title={"original": row["text_original"][:60], "en": row["text_en"][:60]},
                  formal_text={"original": row["text_original"], "en": row["text_en"]}, summary_en=row["text_en"],
                  category=cat, sub_department=row.get("sub_department") or None, secondary_departments=[],
                  routing={**routing, "sub_department": row.get("sub_department") or None, "secondary_departments": []},
                  status="registered", priority=prio["level"], priority_score=prio["score"], priority_factors=prio["factors"],
                  priority_base={"urgency": row["urgency"], "hazards": hz, "rule": False, "distress": 0.2, "vulnerable": []},
                  is_emergency=False, hazards=hz, vulnerable=[], sentiment="concerned", distress_score=0.2, lat=lat, lng=lng,
                  location={"lat": lat, "lng": lng, "ward_id": w["id"], "ward_name": w["name"], "zone": w["zone"],
                            "source": "gps", "address": f"{row.get('landmark', '')}, {w['name']}".strip(", ")},
                  ward_id=w["id"], zone=w["zone"], asset_id=asset, sla_hours=prio["sla_hours"],
                  sla_due_at=created + timedelta(hours=prio["sla_hours"]), support_count=support,
                  embedding=embeddings.embed(row["text_en"]), embedding_kind=embeddings.mode(),
                  pipeline_ms=rng.randint(900, 3800), created_at=created, updated_at=created)
    db.add(g)
    db.flush()
    audit.add_event(db, gid, "registered", "Grievance registered", actor_role="citizen" if citizen else "guest", at=created)
    audit.add_event(db, gid, "classified", routing["explanation_en"], actor_role="ai", at=created + timedelta(seconds=3),
                    payload={"department": cat, "confidence": routing["confidence"]})
    t = created + timedelta(seconds=5)
    if status == "needs_review":
        g.status = "needs_review"
        audit.add_event(db, gid, "routing_review", "Sent to human review: low routing confidence", at=t)
        return g
    if off:
        g.assigned_officer_id, g.status = off.id, "assigned"
        audit.add_event(db, gid, "assigned", f"Assigned to {off.name} ({off.designation})", payload={"officer_id": off.id}, at=t)
    if status == "assigned":
        return g
    med = RES_MEDIAN_H[cat]
    fr = created + timedelta(hours=min(med * 0.3, rng.uniform(1, 12)))
    g.first_response_at, g.status = fr, "in_progress"
    audit.add_event(db, gid, "status_changed", "Status assigned → in_progress", actor_role="officer", at=fr, payload={"from": "assigned", "to": "in_progress"})
    if status == "in_progress":
        return g
    res_h = max(2.0, rng.lognormvariate(math.log(med), 0.6))
    res_at = created + timedelta(hours=res_h)
    if res_at >= clock.now():
        return g
    g.resolved_at = res_at
    g.status = "resolved_pending_verification"
    g.ai_verification = {"verdict": "verified", "confidence": 0.8, "reasons_en": ["Seeded history"], "assessment": "likely_resolved",
                         "checks": {"same_location": True, "issue_resolved_visible": True, "duplicate_photo": False, "distance_m": rng.randint(5, 120)},
                         "created_at": clock.iso(res_at)}
    audit.add_event(db, gid, "resolution_submitted", "Resolution submitted: work completed and site cleared", actor_role="officer", at=res_at)
    if status == "reopened":
        g.status, g.reopen_count, g.resolved_at, g.escalation_level = "reopened", 1, None, 1
        audit.add_event(db, gid, "citizen_rejected", "Citizen rejected the resolution", actor_role="citizen", at=res_at + timedelta(hours=6))
        audit.add_event(db, gid, "reopened", "Reopened (count 1)", at=res_at + timedelta(hours=6))
        return g
    if status == "closed":
        verified = rng.random() < 0.85
        close_at = res_at + timedelta(hours=rng.uniform(2, 30) if verified else 168)
        if close_at >= clock.now():
            return g
        g.status, g.closed_at = "closed", close_at
        g.closure_type = "citizen_verified" if verified else "auto_closed_unverified"
        if verified:
            g.rating = rng.choices([3, 4, 5], [2, 4, 4])[0]
            audit.add_event(db, gid, "citizen_verified", f"Citizen confirmed the fix (rating {g.rating})", actor_role="citizen", at=close_at)
        audit.add_event(db, gid, "closed", "Closed", at=close_at)
    return g


class Ids:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return f"GRV-{clock.now().year}-{self.n:06d}"


def _img(name, seed, color):
    """Stores a generated WebP; returns (storage_path, phash)."""
    from PIL import Image, ImageDraw
    r = random.Random(seed)
    im = Image.new("RGB", (640, 480), color)
    d = ImageDraw.Draw(im)
    for _ in range(40):
        x, y = r.randint(0, 600), r.randint(0, 440)
        d.rectangle([x, y, x + r.randint(10, 80), y + r.randint(10, 60)], fill=(r.randint(0, 255), r.randint(0, 255), r.randint(0, 255)))
    buf = io.BytesIO()
    im.save(buf, "WEBP")
    import imagehash
    return storage.save(name, buf.getvalue()), str(imagehash.phash(im))


def seed_stories(db, rng, rows, people, nid):
    now = clock.now()
    lak, imr = people["lakshmi"], people["imran"]
    by = lambda cat, lang=None: [r for r in rows if r["category"] == cat and (lang is None or r["lang_bucket"] == lang)]
    # 1. live wire near a school (backup of the live demo)
    kk = ward_by_name("Kukatpally")
    row = {"text_original": "हमारे स्कूल के पास बिजली का तार टूटकर सड़क पर गिर गया है, बच्चे वहीं से जाते हैं", "language": "hi", "script": "native",
           "is_code_mixed": False, "text_en": "A live electric wire has snapped and fallen on the road near our school; children walk there.",
           "category": "power", "sub_department": "sparking lines", "urgency": "critical", "hazards": ["live_wire", "near_school"], "ward_id": kk["id"]}
    g = make_grievance(db, nid(), row, now - timedelta(hours=3), "assigned", rng, citizen=lak, w=kk)
    g.is_emergency, g.vulnerable = True, ["children"]
    g.priority_base = {**g.priority_base, "rule": True, "vulnerable": ["children"]}
    p = scoring.priority("critical", ["live_wire", "near_school"], True, 0.6, ["children"], 1)
    g.priority, g.priority_score, g.priority_factors = p["level"], p["score"], p["factors"]
    audit.add_event(db, g.id, "emergency_flagged", "Emergency keywords detected: बिजली का तार, तार टूटकर", payload={"story": "live_wire"})
    # 2. Miyapur X Roads pothole cluster: 32 reports in hi/en/Hinglish -> one incident
    mi = ward_by_name("Miyapur")
    plat, plng = mi["lat"] + 0.0012, mi["lng"] + 0.0008
    pot = [r for r in by("roads") if r["sub_department"] == "potholes"]
    langs = ["hi", "en", "code_mixed"]
    members = []
    for i in range(8):
        r = dict(next(x for x in pot if x["lang_bucket"] == langs[i % 3] and x not in members), ward_id=mi["id"])
        lat, lng = plat + rng.uniform(-0.0006, 0.0006), plng + rng.uniform(-0.0006, 0.0006)
        members.append(make_grievance(db, nid(), r, now - timedelta(days=rng.uniform(1, 9)), "assigned", rng, w=mi, lat=lat, lng=lng))
    parent = max(members, key=lambda x: x.created_at)
    # Merged members are not duplicate candidates, so the parent must describe the story itself for new reports to find it.
    story_en = "Big pothole on the road at Miyapur X Roads; bikes are falling."
    parent.description_en, parent.summary_en, parent.embedding = story_en, story_en, embeddings.embed(story_en)
    parent.title = {**parent.title, "en": "Big pothole at Miyapur X Roads"}
    inc = Incident(id=f"INC-{now.year}-MYP001", title_en="Pothole cluster at Miyapur X Roads", category="roads", ward_id=mi["id"],
                   lat=plat, lng=plng, status="assigned", created_at=min(m.created_at for m in members))
    db.add(inc)
    db.flush()
    for m in members:
        m.incident_id = inc.id
        if m is not parent:
            m.status = "merged"
            audit.add_event(db, m.id, "merged", f"Merged into {parent.id} (incident {inc.id})")
    parent.support_count = 32
    for k in range(31):
        db.add(Supporter(grievance_id=parent.id, user_key=f"seed:{k}"))
    parent.priority_base = {**parent.priority_base, "urgency": "high", "hazards": ["traffic_danger"]}
    from app.pipeline.workflow import recompute_priority
    recompute_priority(parent)
    audit.add_event(db, parent.id, "support_added", "31 more citizens reported the same pothole (32 total)", payload={"support_count": 32})
    # 3. contaminated water spike (Charminar + Falaknuma), 35 Hindi/Hinglish complaints in the last 48 h
    wr = [r for r in by("water") if r["sub_department"] == "contamination" and r["lang_bucket"] in ("hi", "code_mixed")]
    for i in range(35):
        w = ward_by_name("Charminar" if i % 3 else "Falaknuma")
        hrs = rng.uniform(0.5, 23) if i < 24 else rng.uniform(24, 47)
        make_grievance(db, nid(), {**wr[i % len(wr)], "ward_id": w["id"]}, now - timedelta(hours=hrs), "assigned", rng,
                       citizen=imr if i == 0 else None, w=w)
    # 4. suspicious streetlight closure (Ameerpet): officer re-uploaded the citizen's own photo
    am = ward_by_name("Ameerpet")
    sl = next(r for r in by("streetlights", "en"))
    g4 = make_grievance(db, nid(), {**sl, "ward_id": am["id"]}, now - timedelta(days=4), "in_progress", rng, citizen=lak, w=am)
    photo, ph = _img("seed/streetlight_citizen.webp", 4, (20, 20, 40))
    db.add(Media(id=str(uuid.uuid4()), grievance_id=g4.id, storage_path=photo, uploaded_by_role="citizen",
                 purpose="evidence", quality={"ok": True, "issue": "none"}, phash=ph, geo={"lat": g4.lat, "lng": g4.lng},
                 created_at=g4.created_at))
    db.add(Media(id=str(uuid.uuid4()), grievance_id=g4.id, storage_path=photo, uploaded_by_role="officer",
                 purpose="resolution_proof", quality={"ok": True, "issue": "none"}, phash=ph, created_at=now - timedelta(hours=5)))
    g4.status, g4.resolved_at = "resolved_pending_verification", now - timedelta(hours=5)
    g4.ai_verification = {"verdict": "suspicious", "confidence": 0.9, "assessment": "rejected_evidence",
                          "reasons_en": ["Proof photo is visually identical to the citizen's original photo (perceptual hash distance < 8)."],
                          "checks": {"same_location": None, "issue_resolved_visible": None, "duplicate_photo": True, "distance_m": None},
                          "created_at": clock.iso(now - timedelta(hours=5))}
    audit.add_event(db, g4.id, "resolution_submitted", "Resolution submitted: lamp replaced", actor_role="officer", at=now - timedelta(hours=5))
    audit.add_event(db, g4.id, "ai_verification", "AI verification: suspicious (rejected_evidence)", actor_role="ai", payload=g4.ai_verification, at=now - timedelta(hours=5))
    db.add(AlertRow(kind="suspicious_closure", severity="warning", title_en=f"Suspicious resolution on {g4.id}",
                    detail_en=g4.ai_verification["reasons_en"][0], grievance_ids=[g4.id], dedupe_key=f"susp:{g4.id}:0",
                    ward_id=am["id"], category="streetlights", created_at=now - timedelta(hours=5)))
    # 5. Malakpet drainage reopened 3 times
    mk = ward_by_name("Malakpet")
    dr = next(r for r in by("drainage", "hi") if r["sub_department"] == "overflow")
    g5 = make_grievance(db, nid(), {**dr, "ward_id": mk["id"]}, now - timedelta(days=20), "in_progress", rng, citizen=imr, w=mk)
    for k in range(3):
        t = now - timedelta(days=15 - 4 * k)
        audit.add_event(db, g5.id, "resolution_submitted", f"Resolution submitted: drain cleared (attempt {k + 1})", actor_role="officer", at=t)
        audit.add_event(db, g5.id, "citizen_rejected", "Citizen rejected the resolution: still overflowing", actor_role="citizen", at=t + timedelta(hours=8))
        audit.add_event(db, g5.id, "reopened", f"Reopened (count {k + 1})", at=t + timedelta(hours=8))
    g5.status, g5.reopen_count, g5.escalation_level = "reopened", 3, 2
    db.add(AlertRow(kind="repeated_reopen", severity="warning", title_en=f"{g5.id} reopened 3 times",
                    detail_en="Citizen rejected the resolution 3 times; supervisor review needed.", grievance_ids=[g5.id],
                    dedupe_key=f"reopen:{g5.id}:3", ward_id=mk["id"], category="drainage", created_at=now - timedelta(days=7)))
    # 6. Genuinely ambiguous complaints (two departments could own them). They go to the supervisor; a routing
    #    correction is recorded only where the model's own choice differs from the department a supervisor picks.
    ambiguous = [
        ("Water from a burst pipe has washed away part of the road near the bus stop", "en", "water", "Ameerpet", "high"),
        ("Garbage is blocking the storm drain and the whole street floods when it rains", "en", "drainage", "Malakpet", "high"),
        ("The traffic signal has had no power since the transformer near it blew up", "en", "power", "Kukatpally", "high"),
        ("Open drain ke paas ruke paani mein machhar pal rahe hain, school ke bachche bimar ho rahe hain", "code_mixed", "health", "Uppal", "high"),
        ("The street light pole is leaning dangerously over the footpath", "en", "streetlights", "Madhapur", "high"),
        ("हमारी गली में पीने के पानी में सीवर का गंदा पानी मिल रहा है", "hi", "water", "Falaknuma", "critical"),
        ("Illegal construction has blocked the nala and rain water is entering houses", "en", "town_planning", "LB Nagar", "medium"),
        ("Toote hue footpath ki wajah se log road par chalne ko majboor hain, traffic bhi ruk jaata hai", "code_mixed", "roads", "Begumpet", "medium"),
    ]
    for k, (text, bucket, cat, place, urg) in enumerate(ambiguous):
        w = ward_by_name(place)
        row = {"text_original": text, "language": "en" if bucket == "en" else "hi", "lang_bucket": bucket,
               "script": "native" if bucket != "code_mixed" else "latin", "is_code_mixed": bucket == "code_mixed",
               "text_en": text, "category": cat, "sub_department": None, "urgency": urg, "hazards": [], "ward_id": w["id"]}
        make_grievance(db, nid(), row, now - timedelta(hours=6 + 9 * k), "needs_review", rng,
                       citizen=[lak, imr, people["bob"], people["sunita"]][k % 4], w=w)


# Made-up civic issues around one spot, so the "Issues near you" page has something to show where the demo video is
# recorded: 1 within 250 m, 5 within 1 km, 9 within 2 km, and 2 farther away. The spot is read from
# ml/nearby_demo.local.json ({"lat": .., "lng": .., "name": ".."}, git-ignored: it is the presenter's own location);
# without it a neutral default outside Hyderabad is used. The area is not a Hyderabad ward, so the scorecard leaves
# these out.
def _nearby_spot():
    f = ROOT / "ml" / "nearby_demo.local.json"
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        return (float(d["lat"]), float(d["lng"])), str(d.get("name") or "Demo area")
    return (17.9689, 79.5941), "Warangal"


NEARBY_DEMO_CENTER, _NEARBY_NAME = _nearby_spot()
NEARBY_DEMO_AREA = {"id": "DEMO-NEARBY", "name": f"{_NEARBY_NAME} (demo)", "zone": f"{_NEARBY_NAME} (demo)"}
NEARBY_DEMO = [
    # metres, bearing, department, bucket, text, landmark, people affected, urgency
    (150, 40, "streetlights", "en", "Street light not working outside the main gate for a week, the road is completely dark at night", "Main gate", 3, "medium"),
    (350, 200, "sanitation", "code_mixed", "Bus stop ke paas kachre ka dher lag gaya hai, bahut badboo aa rahi hai", "Bus stop", 2, "medium"),
    (480, 300, "drainage", "hi", "मेन रोड पर नाली ओवरफ़्लो हो रही है, गंदा पानी सड़क पर बह रहा है", "Main road", 4, "high"),
    (700, 120, "roads", "en", "Big pothole on the approach road, two-wheelers are slipping when it rains", "Approach road", 2, "high"),
    (900, 20, "water", "en", "Water pipeline leaking near the market for three days, a lot of drinking water is being wasted", "Market", 1, "medium"),
    (1200, 250, "health", "hi", "खाली प्लॉट में बारिश का पानी जमा है, मच्छर बहुत बढ़ गए हैं", "Empty plot", 3, "medium"),
    (1400, 80, "power", "en", "Transformer near the school is sparking at night and the wires look loose", "Near the school", 5, "high"),
    (1700, 160, "traffic", "code_mixed", "Chauraha par traffic signal kaam nahi kar raha, subah bahut jam lagta hai", "Crossing", 1, "medium"),
    (1900, 330, "drainage", "en", "Waterlogging on the village road after every rain, children cannot walk to school", "Village road", 2, "medium"),
    (2600, 100, "roads", "en", "Road shoulder has caved in near the canal bridge", "Canal bridge", 1, "medium"),
    (4000, 220, "sanitation", "en", "Garbage is being burnt in the open near the highway, smoke everywhere in the evening", "Highway", 1, "medium"),
]


def _offset(lat, lng, metres, bearing_deg):
    b = math.radians(bearing_deg)
    dlat = metres * math.cos(b) / 111_320
    dlng = metres * math.sin(b) / (111_320 * math.cos(math.radians(lat)))
    return round(lat + dlat, 6), round(lng + dlng, 6)


def seed_nearby_demo(db, rng, nid):
    now = clock.now()
    for k, (m, bearing, cat, bucket, text, landmark, support, urg) in enumerate(NEARBY_DEMO):
        lat, lng = _offset(*NEARBY_DEMO_CENTER, m, bearing)
        row = {"text_original": text, "language": "en" if bucket == "en" else "hi", "lang_bucket": bucket,
               "script": "latin" if bucket != "hi" else "native", "is_code_mixed": bucket == "code_mixed",
               "text_en": text, "category": cat, "sub_department": None, "urgency": urg, "hazards": [],
               "landmark": landmark, "ward_id": NEARBY_DEMO_AREA["id"]}
        make_grievance(db, nid(), row, now - timedelta(days=1 + 2 * k, hours=rng.uniform(0, 12)), "assigned", rng,
                       w=NEARBY_DEMO_AREA, lat=lat, lng=lng, support=support)


# Officer replies (English, Hindi) per department: what officers actually say when they pick up a complaint.
OFFICER_MSGS = {
    "roads": [("Our team inspected the spot today. Patching is scheduled for tomorrow morning.",
               "हमारी टीम ने आज जगह का निरीक्षण किया। कल सुबह मरम्मत का काम होगा।"),
              ("Material has been ordered; the road will be repaired within two days.",
               "सामग्री मँगा ली गई है; दो दिन में सड़क की मरम्मत हो जाएगी।")],
    "streetlights": [("The fitting has been checked. A new lamp will be installed this evening.",
                      "फिटिंग की जाँच हो गई है। आज शाम नया लैंप लगा दिया जाएगा।"),
                     ("A cable fault was found; the electrical team is replacing it today.",
                      "केबल में खराबी मिली है; बिजली टीम आज उसे बदल रही है।")],
    "water": [("Samples have been taken for testing. Please boil drinking water until we confirm it is safe.",
               "पानी के नमूने जाँच के लिए लिए गए हैं। पुष्टि होने तक पानी उबालकर पिएँ।"),
              ("A leaking valve was found and is being repaired. Supply will be normal by tonight.",
               "एक लीक वाल्व मिला है, उसकी मरम्मत हो रही है। आज रात तक पानी सामान्य हो जाएगा।")],
    "drainage": [("A desilting crew has been sent. The drain will be cleared today.",
                  "नाली साफ़ करने वाली टीम भेज दी गई है। आज नाली साफ़ हो जाएगी।"),
                 ("The blockage is deep inside the line; a jetting machine is booked for tomorrow.",
                  "रुकावट लाइन के अंदर गहरी है; कल जेटिंग मशीन लगाई जाएगी।")],
    "sanitation": [("The garbage point has been added to today's collection route.",
                    "इस कूड़े की जगह को आज के कलेक्शन रूट में जोड़ दिया गया है।")],
    "power": [("A lineman has been assigned and will visit within four hours.",
               "एक लाइनमैन को काम सौंपा गया है, वह चार घंटे में पहुँचेगा।")],
    "traffic": [("The signal controller has been reset; a technician will check it again tomorrow.",
                 "सिग्नल कंट्रोलर रीसेट कर दिया गया है; कल तकनीशियन फिर से जाँच करेगा।")],
}
GENERIC_MSG = ("We have received your complaint and the field team will visit soon.",
               "आपकी शिकायत मिल गई है, फ़ील्ड टीम जल्द ही आएगी।")
APPEAL_REASONS = ["The officer marked it fixed, but the problem is still there.",
                  "Nobody came to the site; it was closed without any work."]
APPEAL_NOTES = {"upheld": "Site visit confirmed the problem is still there; reopened.",
                "dismissed": "Proof photo and site visit show the work was done."}


def _after_last_event(db, gid, rng, max_h=20):
    from sqlalchemy import func, select
    last = db.scalar(select(func.max(TimelineEvent.created_at)).where(TimelineEvent.grievance_id == gid))
    now = clock.now()
    t = (last or now) + timedelta(minutes=rng.randint(20, max_h * 60))
    return min(t, now - timedelta(minutes=rng.randint(5, 90)))


def _note(db, user_id, gid, type_, en, hi, body_en, body_hi, lang, t, read):
    use_hi = lang == "hi"
    db.add(Notification(user_id=user_id, grievance_id=gid, type=type_, link=f"/app/complaints/{gid}", read=read, created_at=t,
                        title={"original": hi if use_hi else en, "en": en, "lang": "hi" if use_hi else "en"},
                        body={"original": body_hi if use_hi else body_en, "en": body_en, "lang": "hi" if use_hi else "en"}))


def seed_staff_work(db, rng, people):
    """What officers, the supervisor and the administrator did in this demo city, recorded the way the real endpoints
    record it: messages to citizens, routing corrections, review-queue decisions, appeals and reassignments."""
    from sqlalchemy import select
    sup = people["supervisor"]
    db.flush()
    gs = db.execute(select(Grievance).order_by(Grievance.id)).scalars().all()
    # 1. Officers reply to citizens on complaints they are working on (citizen-owned ones first).
    working = [g for g in gs if g.status in ("in_progress", "assigned") and g.assigned_officer_id]
    working.sort(key=lambda g: (g.citizen_id is None, g.created_at))
    for g in working[:70]:
        off = db.get(Profile, g.assigned_officer_id)
        en, hi = rng.choice(OFFICER_MSGS.get(g.category, [GENERIC_MSG]))
        t = _after_last_event(db, g.id, rng)
        lang = "hi" if g.language == "hi" else "en"
        db.add(Message(grievance_id=g.id, sender="officer", sender_name=off.name, created_at=t,
                       text={"original": hi if lang == "hi" else en, "en": en, "lang": lang}))
        g.first_response_at = g.first_response_at or t
        audit.add_event(db, g.id, "message", "Officer sent a message to the citizen", actor_role="officer", actor_id=off.id,
                        actor_name=off.name, at=t)
        if g.citizen_id:
            _note(db, g.citizen_id, g.id, "message", "New message from the officer", "अधिकारी का नया संदेश", en, hi, lang, t,
                  read=rng.random() < 0.5)
    # 2. Supervisor corrections of the routing model (these feed the admin's "retrain" button).
    def suggested(g):
        e = (g.routing or {}).get("explanation_en", "")
        return e.split("model suggested ")[-1].rstrip(")") if "model suggested" in e else None

    def correct(g, frm, t):
        db.add(RoutingCorrection(grievance_id=g.id, from_department=frm, to_department=g.category,
                                 text_original=g.description_masked, by_user=sup.id, created_at=t))
        audit.add_event(db, g.id, "reassigned", f"Department changed {frm} → {g.category}: Supervisor routing decision",
                        actor_role="supervisor", actor_id=sup.id, actor_name=sup.name, at=t)

    for g in [x for x in gs if x.status != "needs_review" and suggested(x)][:40]:
        correct(g, suggested(g), _after_last_event(db, g.id, rng, 2))
    # 3. Review queue: the supervisor decided all but the 4 newest low-confidence complaints (left for the demo).
    queue = sorted([g for g in gs if g.status == "needs_review"], key=lambda g: g.created_at)
    for g in queue[:-4]:
        t = _after_last_event(db, g.id, rng, 6)
        frm = suggested(g)
        g.routing = {**g.routing, "method": "human", "needs_review": False}
        if frm:
            correct(g, frm, t)
        else:
            audit.add_event(db, g.id, "route_decided", f"Supervisor confirmed the department: {g.category}",
                            actor_role="supervisor", actor_id=sup.id, actor_name=sup.name, at=t)
        off = officer_for(db, g.category, g.ward_id)
        if off:
            g.status, g.assigned_officer_id = "assigned", off.id
            audit.add_event(db, g.id, "assigned", f"Assigned to {off.name} ({off.designation})",
                            payload={"officer_id": off.id}, at=t + timedelta(minutes=1))
    # 4. Appeals: citizens appealed some closures; the supervisor upheld one (reopened) and dismissed the others.
    closed = [g for g in gs if g.status == "closed" and g.citizen_id][:4]
    for k, g in enumerate(closed):
        t = _after_last_event(db, g.id, rng, 30)
        decision = "upheld" if k == 0 else "dismissed"
        reason, note = APPEAL_REASONS[k % 2], APPEAL_NOTES[decision]
        db.add(Appeal(grievance_id=g.id, reason={"original": reason, "en": reason, "lang": "en"}, status=decision,
                      decision_note={"original": note, "en": note, "lang": "en"}, decided_by=sup.id, created_at=t,
                      decided_at=t + timedelta(hours=5)))
        audit.add_event(db, g.id, "appeal_filed", "Citizen filed an appeal", actor_role="citizen", actor_id=g.citizen_id, at=t)
        audit.add_event(db, g.id, "appeal_decided", f"Appeal {decision}: {note}", actor_role="supervisor", actor_id=sup.id,
                        actor_name=sup.name, at=t + timedelta(hours=5))
        if decision == "upheld":
            g.status, g.reopen_count, g.closed_at = "reopened", (g.reopen_count or 0) + 1, None
            g.escalation_level = max(1, g.escalation_level or 0)
            audit.add_event(db, g.id, "reopened", "Reopened (appeal upheld by supervisor)", at=t + timedelta(hours=5, minutes=1))
        hi_word = "स्वीकार" if decision == "upheld" else "अस्वीकार"
        _note(db, g.citizen_id, g.id, "status", "Appeal decided", "अपील पर फ़ैसला", f"Your appeal on {g.id} was {decision}.",
              f"{g.id} पर आपकी अपील {hi_word} की गई।", "en", t + timedelta(hours=5), read=False)
    # 5. Workload balancing: a few complaints moved between officers of the same department.
    for g in [x for x in working if x.citizen_id is None][70:82]:
        cands = db.execute(select(Profile).where(Profile.role == "officer", Profile.department_id == g.category,
                                                 Profile.id != g.assigned_officer_id)).scalars().all()
        cands = [o for o in cands if g.ward_id in (o.ward_ids or [])] or cands
        if not cands:
            continue
        o = rng.choice(cands)
        g.assigned_officer_id = o.id
        audit.add_event(db, g.id, "reassigned", f"Assigned to {o.name} ({o.designation}) to balance workload",
                        actor_role="supervisor", actor_id=sup.id, actor_name=sup.name, at=_after_last_event(db, g.id, rng, 10))


def main(quick=False, n_grievances=600, seed=2026):
    rng = random.Random(seed)
    create_all()
    classifier.load()
    rows = [json.loads(line) for line in (ROOT / "data" / "seed" / "complaints.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    # Only civic problems in the demo city ("other" is pensions, ration cards, rude bus staff etc.: not civic).
    rows = [r for r in rows if r["language"] in ("en", "hi") and r["category"] != "other"]
    now = clock.now()
    with session_scope() as db:
        wipe(db)
        people = seed_people(db, rng)
        assets = seed_assets(db, rng)
        nid = Ids()
        citizens = [people[u] for u in ("lakshmi", "imran", "bob", "sunita")]
        pool = rng.sample(rows, min(n_grievances, len(rows)))
        statuses, weights = zip(*STATUS_MIX, strict=False)
        for i, r in enumerate(pool):
            month_bias = 1.8 if r["category"] in ("drainage", "water") else 1.0
            for _ in range(20):      # monsoon bump: accept July–September with x1.8 weight
                days = rng.uniform(1, 180)
                c = now - timedelta(days=days, hours=rng.uniform(0, 23))
                if c.month in (7, 8, 9) or rng.random() < 1 / month_bias:
                    break
            st = rng.choices(statuses, weights)[0]
            asset = None
            if r["category"] in ASSET_TYPES and rng.random() < 0.25:
                cand = [a for d, a in assets if d == r["category"] and a.ward_id == r["ward_id"]]
                asset = cand[0].id if cand else None
            make_grievance(db, nid(), r, c, st, rng, citizen=citizens[(i // 4) % len(citizens)] if i % 4 == 0 else None, asset=asset)
        seed_stories(db, rng, rows, people, nid)
        seed_nearby_demo(db, rng, nid)
        seed_staff_work(db, rng, people)
        from seed_feed import seed_feed
        n_posts = seed_feed(db, rng, people)
        m = classifier.metrics()
        db.add(ModelVersion(version=m.get("model_version", "v1"), metrics={k: m.get(k) for k in ("accuracy", "macro_f1", "n_train", "n_test")},
                            corrections_used=0, is_active=True))
        db.add(Setting(key="demo_clock_offset_minutes", value={"v": clock.offset()}))
    with session_scope() as db:
        from app.pipeline.analytics import scan_spikes
        spikes = scan_spikes(db)
        from sqlalchemy import func, select
        n = db.scalar(select(func.count()).select_from(Grievance))
        nev = db.scalar(select(func.count()).select_from(TimelineEvent))
    print(f"seeded {n} grievances, {nev} timeline events, {len(assets)} assets, {n_posts} posts, spike alerts={spikes}")
    return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=600)
    a = ap.parse_args()
    main(n_grievances=a.n)
