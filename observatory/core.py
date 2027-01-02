"""Core data model, classification, normalisation, deduplication and validation.

Everything in this module is deterministic and runs without network access or AI.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import yaml
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SAST = ZoneInfo("Africa/Johannesburg")


def now() -> dt.datetime:
    return dt.datetime.now(SAST)


def today() -> dt.date:
    return now().date()


def load_yaml(name: str) -> dict:
    with open(ROOT / "config" / name, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


SETTINGS = load_yaml("settings.yaml")
TAXONOMY = load_yaml("taxonomy.yaml")


def path_for(key: str) -> Path:
    p = ROOT / SETTINGS["paths"][key]
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


# --------------------------------------------------------------------------------------------
# Data model
# --------------------------------------------------------------------------------------------

PROVINCES = ["Eastern Cape", "Free State", "Gauteng", "KwaZulu-Natal", "Limpopo", "Mpumalanga",
             "North West", "Northern Cape", "Western Cape", "National"]


@dataclass
class Vacancy:
    job_title: str
    employer: str
    province: str
    source_id: str
    source_url: str
    district: str = ""
    facility: str = ""
    directorate: str = ""
    location_classification: str = "unclassified"   # rural | urban | peri-urban | unclassified
    reference_number: str = ""
    number_of_posts: Optional[int] = None             # None = not stated (never assume 1)
    posts_confirmed: bool = False
    employment_type: str = ""                          # permanent | contract | sessional | other
    grade: str = ""
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_basis: str = ""                             # annual | hourly | unknown
    salary_text: str = ""
    qualifications: str = ""
    experience: str = ""
    registration: str = ""
    publication_date: str = ""
    closing_date: str = ""                             # ISO date
    closing_time: str = ""
    application_method: str = ""
    application_link: str = ""
    enquiries: str = ""
    source_document: str = ""
    official_source_ref: str = ""                      # e.g. DPSA circular post number 42/507
    employment_class: str = "core_government"
    professional_category: str = ""
    is_academic: bool = False
    is_management: bool = False
    raw_text: str = ""
    extraction_method: str = "rule"                    # rule | ai | manual
    review_flags: list = field(default_factory=list)

    def key(self) -> str:
        """Deduplication key. Reference numbers are the strongest identifier."""
        ref = re.sub(r"[^a-z0-9]", "", self.reference_number.lower())
        emp = re.sub(r"[^a-z0-9]", "", (self.employer or "").lower())[:40]
        if ref:
            return f"ref:{emp}:{ref}"
        if self.official_source_ref:
            return "post:" + re.sub(r"[^0-9/]", "", self.official_source_ref)
        basis = "|".join([self.job_title.lower().strip(), self.facility.lower().strip(),
                          self.province.lower(), self.closing_date])
        return "hash:" + hashlib.sha1(basis.encode()).hexdigest()[:16]


# --------------------------------------------------------------------------------------------
# Classification
# --------------------------------------------------------------------------------------------

_EXCL = [re.compile(re.escape(x), re.I) for x in TAXONOMY["exclusions"]]


def _any(patterns, text):
    return any(re.search(p, text, re.I) for p in patterns)


def classify(title: str, context: str = "") -> tuple[Optional[str], list[str], bool, bool]:
    """Return (category_id, review_flags, is_academic, is_management) or (None, ...) if not oral health.

    1. The post TITLE is matched against oral health categories (whole words only).
    2. Generic management / administrative / clinical titles are included only when the CONTEXT
       (directorate, facility, institution) names an oral health service.
    Requirements text is never used for inclusion."""
    t = " ".join(title.split())
    ctx = " ".join(context.split())
    flags: list[str] = []
    cat = None
    for c in TAXONOMY["categories"]:
        if _any(c["title_patterns"], t):
            cat = c["id"]
            break
    blob = f"{t} {ctx}".lower()
    is_acad = any(k in blob for k in TAXONOMY["flags"]["academic"])
    is_mgmt = any(re.search(rf"\b{re.escape(k)}\b", t.lower()) for k in TAXONOMY["flags"]["management"])
    if cat is None:
        ct = TAXONOMY["context_titles"]
        if _any(ct["context_patterns"], ctx):
            if _any(ct["admin_patterns"], t):
                cat = ct["admin_category"]
            elif _any(ct["management_patterns"], t):
                cat = ct["management_category"]
            elif _any(ct["academic_patterns"], t):
                cat = ct["academic_category"]
            elif _any(ct["clinical_patterns"], t):
                cat = ct["clinical_category"]
            if cat:
                flags.append("category_inferred_from_context")
    return cat, flags, is_acad, is_mgmt


def smart_title(t: str) -> str:
    """Title-case ALL-CAPS government titles without mangling '5/8th', 'to', 'and', acronyms."""
    if not t.isupper():
        return t.strip()
    out = t.title()
    out = re.sub(r"(\d)(St|Nd|Rd|Th)\b", lambda m: m.group(1) + m.group(2).lower(), out)
    out = re.sub(r"\b(To|And|Of|In|For|The|At)\b", lambda m: m.group(1).lower(), out)
    for ac in ["ASD", "PHC", "CHC", "HPCSA", "MFOS", "OHC", "ENT", "HOD", "CEO", "SMU", "UP"]:
        out = re.sub(rf"\b{ac.title()}\b", ac, out)
    return out[0].upper() + out[1:]


def category_label(cat_id: str) -> str:
    for c in TAXONOMY["categories"] + TAXONOMY["extra_categories"]:
        if c["id"] == cat_id:
            return c["label"]
    return cat_id


CATEGORY_ORDER = [c["id"] for c in TAXONOMY["categories"]] + [c["id"] for c in TAXONOMY["extra_categories"]]


# --------------------------------------------------------------------------------------------
# Normalisation helpers
# --------------------------------------------------------------------------------------------

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
                                       "august", "september", "october", "november", "december"], 1)}


def parse_date(text: str) -> str:
    """Parse common SA government date formats to ISO. Returns '' when not confident."""
    if not text:
        return ""
    s = text.strip()
    m = re.search(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", s)                 # 2026/12/04
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s)          # 04/12/2026 (SA = d/m/y)
        if m:
            d, mo, y = map(int, m.groups())
        else:
            m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s*,?\s*(\d{4})", s)  # 4 December 2026
            if not m or m.group(2).lower()[:3] not in [k[:3] for k in MONTHS]:
                return ""
            d, y = int(m.group(1)), int(m.group(3))
            mo = [v for k, v in MONTHS.items() if k[:3] == m.group(2).lower()[:3]][0]
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def parse_time(text: str) -> str:
    m = re.search(r"(\d{1,2})[:h](\d{2})", text or "")
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else ""


def parse_salary(text: str) -> tuple[Optional[float], Optional[float], str]:
    """Extract min/max Rand values. Handles 'R1 011 516', 'R1, 395,528.00', 'R671.00 ph'."""
    if not text:
        return None, None, "unknown"
    basis = "hourly" if re.search(r"\bph\b|per hour|hourly|tariff", text, re.I) else "annual"
    vals = []
    text = re.sub(r"\.\s+(\d{2})\b", r".\1", text)          # 'R413 121. 00' -> 'R413 121.00'
    for m in re.finditer(r"R\s?(\d[\d\s,.]*\d|\d)", text):
        raw = m.group(1)
        raw = re.sub(r"\.(\d{2})$", "", raw.strip())        # drop cents
        raw = re.sub(r"[\s,.]", "", raw)
        try:
            v = float(raw)
        except ValueError:
            continue
        if basis == "annual" and v < 10000:   # stray numbers, fractions such as 5/8th
            continue
        vals.append(v)
    if not vals:
        return None, None, "unknown"
    return min(vals), max(vals), basis


def parse_posts(text: str) -> Optional[int]:
    m = re.search(r"\(?\s*x\s?0?(\d{1,3})\s*(posts?)?\s*\)?", text or "", re.I)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"\s*(\d{1,3})\s*", text or "")
    return int(m.group(1)) if m else None


def employment_type(text: str) -> str:
    t = (text or "").lower()
    if "sessional" in t or "periodical" in t or re.search(r"\bph\b|per hour", t):
        return "sessional"
    if "contract" in t or "fixed term" in t or "fixed-term" in t:
        return "contract"
    if "permanent" in t:
        return "permanent"
    return "not stated"


RURAL_HINTS = ["rural", "karoo", "outreach", "district", "sub-district", "clinic"]
URBAN_HINTS = ["metro", "johannesburg", "pretoria", "tshwane", "cape town", "durban", "ethekwini",
               "academic hospital", "university", "tygerberg", "mitchells plain", "oral health centre"]


def location_class(text: str) -> str:
    """Conservative: only labels when an explicit signal exists. Otherwise 'unclassified'.
    POHF should replace this with an official facility/district rurality lookup (see docs)."""
    t = (text or "").lower()
    if "rural allowance" in t or "rural" in t:
        return "rural"
    if any(h in t for h in ["metro", "johannesburg", "tshwane", "cape town", "ethekwini", "tygerberg"]):
        return "urban"
    return "unclassified"


# --------------------------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------------------------

_RISK = [s.lower() for s in TAXONOMY["risk_signals"]]
# Official anti-fraud disclaimers ("No payment of any kind is required when applying") are removed before the
# risk check, so the warning itself does not withhold a genuine advert. Real requests for money still trigger.
_RISK_DISCLAIMERS = [
    re.compile(r"\b(?:no|not)\W+(?:\w+\W+){0,4}?(?:payments?|fees?|money)\b[^.]{0,60}?"
               r"\b(?:required|requested|charged|payable|needed|asked|levied)\b", re.I),
    re.compile(r"\b(?:payments?|fees?|money)\b[^.]{0,40}?\b(?:is|are|will|shall)\s+(?:not|never)\s+(?:be\s+)?"
               r"(?:required|requested|charged|payable|levied)\b", re.I),
    re.compile(r"\bnever\s+(?:be\s+)?(?:asked|required)\s+to\s+(?:pay|make\s+(?:a\s+)?payments?)\b", re.I),
]


def risk_text(text: str) -> str:
    low = (text or "").lower()
    for rx in _RISK_DISCLAIMERS:
        low = rx.sub(" ", low)
    return low


def validate(v: Vacancy) -> list[str]:
    flags = list(v.review_flags)
    if not v.source_url:
        flags.append("missing_source_url")
    if not v.closing_date:
        flags.append("missing_closing_date")
    if v.number_of_posts is None:
        flags.append("posts_not_stated")
    if not v.reference_number and not v.official_source_ref:
        flags.append("missing_reference")
    if v.employment_class == "secondary_aggregator":
        flags.append("aggregator_only_needs_official_match")
    if v.extraction_method == "ai":
        flags.append("ai_extracted_needs_check")
    low = risk_text(v.raw_text)
    if any(s in low for s in _RISK):
        flags.append("RISK_unusual_or_fraud_signal")
    return sorted(set(flags))


BLOCKING_FLAGS = {"missing_source_url", "missing_closing_date", "aggregator_only_needs_official_match",
                  "RISK_unusual_or_fraud_signal", "ai_extracted_needs_check", "conflicting_closing_date",
                  "not_oral_health", "province_mismatch_check"}


def publishable(flags: list[str]) -> bool:
    return not (set(flags) & BLOCKING_FLAGS)


# --------------------------------------------------------------------------------------------
# Database (SQLite: portable, POHF-owned, exportable to Excel / Microsoft Lists)
# --------------------------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS vacancies (
  vacancy_id TEXT PRIMARY KEY, dedupe_key TEXT UNIQUE, job_title TEXT, professional_category TEXT,
  is_academic INTEGER, is_management INTEGER, employer TEXT, province TEXT, district TEXT, facility TEXT,
  directorate TEXT, location_classification TEXT, reference_number TEXT, official_source_ref TEXT,
  number_of_posts INTEGER, posts_confirmed INTEGER, employment_type TEXT, grade TEXT,
  salary_min REAL, salary_max REAL, salary_basis TEXT, salary_text TEXT, qualifications TEXT,
  experience TEXT, registration TEXT, publication_date TEXT, closing_date TEXT, closing_time TEXT,
  application_method TEXT, application_link TEXT, enquiries TEXT, source_id TEXT, source_url TEXT,
  source_document TEXT, employment_class TEXT, also_seen_at TEXT, date_discovered TEXT,
  date_verified TEXT, vacancy_status TEXT, publication_status TEXT, review_flags TEXT,
  x_post_url TEXT, extraction_method TEXT, raw_text TEXT, last_updated TEXT
);
CREATE TABLE IF NOT EXISTS scan_log (
  run_id TEXT, source_id TEXT, started TEXT, finished TEXT, status TEXT, items_seen INTEGER,
  oral_health_found INTEGER, error TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
  ts TEXT, vacancy_id TEXT, action TEXT, field TEXT, old_value TEXT, new_value TEXT, actor TEXT
);
CREATE TABLE IF NOT EXISTS publications (
  publication_id TEXT PRIMARY KEY, iso_week TEXT, created TEXT, status TEXT, mode TEXT,
  approved_by TEXT, approved_at TEXT, posts_json TEXT, x_urls TEXT, notes TEXT
);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, kind TEXT, started TEXT, finished TEXT, status TEXT, summary TEXT
);
"""

TRACKED = ["job_title", "closing_date", "closing_time", "number_of_posts", "salary_text", "facility",
           "vacancy_status", "application_link", "reference_number"]


def connect() -> sqlite3.Connection:
    db = sqlite3.connect(path_for("database"))
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def _next_id(db: sqlite3.Connection) -> str:
    y = today().year
    n = db.execute("SELECT COUNT(*) FROM vacancies WHERE vacancy_id LIKE ?", (f"OHJ-{y}-%",)).fetchone()[0]
    return f"OHJ-{y}-{n + 1:05d}"


def upsert(db: sqlite3.Connection, v: Vacancy, actor: str = "pipeline") -> tuple[str, str]:
    """Insert or update a vacancy. Returns (vacancy_id, 'new'|'updated'|'unchanged').
    Official sources always override aggregator data; conflicting closing dates are flagged."""
    ts = now().isoformat(timespec="seconds")
    v.review_flags = validate(v)
    k = v.key()
    row = db.execute("SELECT * FROM vacancies WHERE dedupe_key=?", (k,)).fetchone()
    data = asdict(v)
    data["review_flags"] = json.dumps(v.review_flags)
    data["is_academic"] = int(v.is_academic)
    data["is_management"] = int(v.is_management)
    data["posts_confirmed"] = int(v.posts_confirmed)
    if row is None:
        vid = _next_id(db)
        status = "active" if (v.closing_date and v.closing_date >= today().isoformat()) else \
                 ("closed" if v.closing_date else "active")
        cols = [c for c in data if c != "raw_text"] + ["raw_text"]
        db.execute(
            f"INSERT INTO vacancies (vacancy_id, dedupe_key, {', '.join(cols)}, also_seen_at, date_discovered,"
            f" date_verified, vacancy_status, publication_status, last_updated) VALUES (?, ?, "
            f"{', '.join('?' for _ in cols)}, '', ?, ?, ?, ?, ?)",
            [vid, k] + [data[c] for c in cols] + [ts, ts, status,
                                                  "pending" if publishable(v.review_flags) else "withheld", ts])
        db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, vid, "created", "", "", v.source_id, actor))
        return vid, "new"

    vid = row["vacancy_id"]
    official_incoming = v.employment_class != "secondary_aggregator"
    official_existing = row["employment_class"] != "secondary_aggregator"
    if not official_incoming and official_existing:
        # Aggregator re-sighting of an official record: record the sighting only
        seen = set(filter(None, (row["also_seen_at"] or "").split(" | "))) | {v.source_url}
        db.execute("UPDATE vacancies SET also_seen_at=?, date_verified=? WHERE vacancy_id=?",
                   (" | ".join(sorted(seen)), ts, vid))
        if v.closing_date and row["closing_date"] and v.closing_date != row["closing_date"]:
            _flag(db, vid, row, "conflicting_closing_date", ts)
        return vid, "unchanged"

    changed = False
    flags = set(v.review_flags)
    if row["closing_date"] and v.closing_date and row["closing_date"] != v.closing_date \
            and row["source_id"] == v.source_id:
        flags.add("closing_date_amended")
    if not official_existing and official_incoming:
        flags.discard("aggregator_only_needs_official_match")
        if row["source_url"]:
            seen = set(filter(None, (row["also_seen_at"] or "").split(" | "))) | {row["source_url"]}
            db.execute("UPDATE vacancies SET also_seen_at=? WHERE vacancy_id=?", (" | ".join(sorted(seen)), vid))
    data["review_flags"] = json.dumps(sorted(flags))
    for f in data:
        if f in ("raw_text",):
            continue
        old = row[f] if f in row.keys() else None
        new = data[f]
        if new in (None, "") or str(old) == str(new):
            continue
        if f in TRACKED:
            db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, vid, "updated", f, str(old), str(new), actor))
        db.execute(f"UPDATE vacancies SET {f}=? WHERE vacancy_id=?", (new, vid))
        changed = True
    pub = row["publication_status"]
    if pub in ("pending", "withheld"):
        pub = "pending" if publishable(sorted(flags)) else "withheld"
    db.execute("UPDATE vacancies SET date_verified=?, last_updated=?, publication_status=? WHERE vacancy_id=?",
               (ts, ts if changed else row["last_updated"], pub, vid))
    return vid, "updated" if changed else "unchanged"


def _flag(db, vid, row, flag, ts):
    flags = set(json.loads(row["review_flags"] or "[]")) | {flag}
    db.execute("UPDATE vacancies SET review_flags=?, publication_status='withheld' WHERE vacancy_id=?",
               (json.dumps(sorted(flags)), vid))
    db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, vid, "flagged", "review_flags", "", flag, "pipeline"))


def reclassify_active(db: sqlite3.Connection) -> dict:
    """Re-check every active record against the current taxonomy. Records that are no longer
    oral health posts are excluded (kept for audit, never published); changed categories are updated."""
    ts = now().isoformat(timespec="seconds")
    out = {"excluded": [], "recategorised": [], "retitled": []}
    # KZN index rows used to be stored with the whole multi-post description as the title.
    from .adapters import _kzn_oral_post
    for r in db.execute("SELECT vacancy_id, job_title, facility FROM vacancies WHERE source_id='kzn_health' "
                        "AND vacancy_status IN ('active','closed') AND job_title GLOB '[A-Z]*[0-9]/[0-9][0-9][0-9][0-9] *'").fetchall():
        title, facility = _kzn_oral_post(r["job_title"])
        if title and title != r["job_title"]:
            db.execute("UPDATE vacancies SET job_title=?, facility=COALESCE(NULLIF(facility,''), ?), last_updated=? "
                       "WHERE vacancy_id=?", (title, facility, ts, r["vacancy_id"]))
            db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, r["vacancy_id"], "updated", "job_title",
                       r["job_title"], title, "reclassify"))
            out["retitled"].append(f"{r['vacancy_id']} {title}")
    for r in db.execute("SELECT vacancy_id, job_title, facility, directorate, professional_category, review_flags, "
                        "extraction_method FROM vacancies WHERE vacancy_status IN ('active','closed')").fetchall():
        if r["extraction_method"] == "manual":
            continue   # administrator-entered records keep their category
        cat, fl, acad, mgmt = classify(r["job_title"], f"{r['facility'] or ''} {r['directorate'] or ''}")
        if cat is None:
            flags = sorted(set(json.loads(r["review_flags"] or "[]")) | {"not_oral_health"})
            db.execute("UPDATE vacancies SET vacancy_status='excluded', publication_status='withheld', review_flags=?, "
                       "last_updated=? WHERE vacancy_id=?", (json.dumps(flags), ts, r["vacancy_id"]))
            db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, r["vacancy_id"], "excluded", "professional_category",
                       r["professional_category"], "not oral health", "reclassify"))
            out["excluded"].append(f"{r['vacancy_id']} {r['job_title']}")
        elif cat != r["professional_category"]:
            db.execute("UPDATE vacancies SET professional_category=?, is_academic=?, is_management=?, last_updated=? "
                       "WHERE vacancy_id=?", (cat, int(acad), int(mgmt), ts, r["vacancy_id"]))
            db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, r["vacancy_id"], "updated", "professional_category",
                       r["professional_category"], cat, "reclassify"))
            out["recategorised"].append(f"{r['vacancy_id']} {r['job_title']}: {r['professional_category']} -> {cat}")
    # The same advert stored twice (e.g. an older copy with a truncated facility): same official source
    # document, same title and closing date. Keep the most complete record; mark the rest as duplicates.
    out["duplicates"] = []
    groups = {}
    for r in db.execute("SELECT vacancy_id, source_url, job_title, closing_date, facility, date_discovered FROM vacancies "
                        "WHERE vacancy_status='active' AND source_url<>''").fetchall():
        groups.setdefault((r["source_url"], r["job_title"].lower().strip(), r["closing_date"]), []).append(r)
    for rows in groups.values():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda r: (len(r["facility"] or ""), r["date_discovered"] or ""), reverse=True)
        for r in rows[1:]:
            db.execute("UPDATE vacancies SET vacancy_status='duplicate', publication_status='withheld', last_updated=? "
                       "WHERE vacancy_id=?", (ts, r["vacancy_id"]))
            db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, r["vacancy_id"], "duplicate", "vacancy_status",
                       "active", f"duplicate of {rows[0]['vacancy_id']}", "reclassify"))
            out["duplicates"].append(f"{r['vacancy_id']} = {rows[0]['vacancy_id']}")
    _merge_cross_source(db, ts, out)
    db.commit()
    return out


def _norm_title(t: str) -> str:
    t = re.sub(r"\(?\bx\s?\d+\s*posts?\)?", " ", (t or "").lower())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _norm_facilities(f: str) -> list[str]:
    parts = re.split(r"\s*(?:,|;|\band\b|&)\s*", re.sub(r"\(\d+\s*posts?\)", "", (f or "").lower()))
    return [" ".join(re.sub(r"[^a-z0-9]+", " ", p).split()) for p in parts if p.strip()]


GRANULAR_SOURCES_LAST = ("dpsa_psvc", "govpage")   # circular-wide sources; a provincial portal listing is preferred


def _merge_cross_source(db, ts, out):
    """The same post advertised on two official channels (e.g. the DPSA circular lists 'Dental Assistant, 4 posts at
    Malamulele, Elim, Mankweng and Philadelphia Hospitals' while the Limpopo portal lists each hospital separately).
    If every facility of the circular record is covered by portal records with the same title, province and closing
    date, the circular record becomes a duplicate (the portal records carry direct application links). If the closing
    dates differ, all records are flagged conflicting_closing_date and withheld until checked."""
    out.setdefault("cross_source", [])
    act = db.execute("SELECT vacancy_id, source_id, job_title, province, facility, closing_date, review_flags, vacancy_status "
                     "FROM vacancies WHERE vacancy_status IN ('active','closed')").fetchall()
    portal = [r for r in act if r["source_id"] not in GRANULAR_SOURCES_LAST]
    for c in (r for r in act if r["source_id"] in GRANULAR_SOURCES_LAST):
        facs = _norm_facilities(c["facility"])
        if not facs:
            continue
        def _covers(p, f):
            pf = " ".join(_norm_facilities(p["facility"]))
            return bool(f and pf) and (f in pf or pf in f)
        matches = [p for p in portal if p["province"] == c["province"] and _norm_title(p["job_title"]) == _norm_title(c["job_title"])
                   and any(_covers(p, f) for f in facs)]
        covered = {f for f in facs for p in matches if _covers(p, f)}
        if not matches or len(covered) < len(facs):
            continue
        matches = [p for p in matches if p["vacancy_status"] == c["vacancy_status"] or c["vacancy_status"] == "closed"]
        if not matches:
            continue
        if all(p["closing_date"] == c["closing_date"] for p in matches):
            db.execute("UPDATE vacancies SET vacancy_status='duplicate', publication_status='withheld', last_updated=? "
                       "WHERE vacancy_id=?", (ts, c["vacancy_id"]))
            ids = ", ".join(p["vacancy_id"] for p in matches)
            db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, c["vacancy_id"], "duplicate", "vacancy_status",
                       "active", f"same posts as {ids}", "reclassify"))
            out["cross_source"].append(f"{c['vacancy_id']} duplicate of {ids}")
        elif c["vacancy_status"] == "active":
            for r in [c] + matches:
                flags = sorted(set(json.loads(r["review_flags"] or "[]")) | {"conflicting_closing_date"})
                db.execute("UPDATE vacancies SET review_flags=?, publication_status='withheld', last_updated=? WHERE vacancy_id=?",
                           (json.dumps(flags), ts, r["vacancy_id"]))
                db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, r["vacancy_id"], "flagged", "review_flags", "",
                           "conflicting_closing_date (cross-source)", "reclassify"))
            out["cross_source"].append(f"{c['vacancy_id']} closing dates differ from " + ", ".join(p["vacancy_id"] for p in matches))


def expire_closed(db: sqlite3.Connection) -> int:
    """Daily maintenance: move vacancies past their closing date to 'closed' (kept for history)."""
    ts = now().isoformat(timespec="seconds")
    reclassify_active(db)
    rows = db.execute("SELECT vacancy_id FROM vacancies WHERE vacancy_status='active' AND closing_date<>'' "
                      "AND closing_date < ?", (today().isoformat(),)).fetchall()
    for r in rows:
        db.execute("UPDATE vacancies SET vacancy_status='closed', last_updated=? WHERE vacancy_id=?", (ts, r[0]))
        db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (ts, r[0], "expired", "vacancy_status", "active", "closed", "maintenance"))
    db.commit()
    return len(rows)


def active(db: sqlite3.Connection, publishable_only: bool = False) -> list[sqlite3.Row]:
    q = "SELECT * FROM vacancies WHERE vacancy_status='active'"
    if publishable_only:
        q += " AND publication_status IN ('pending','approved','published')"
    return db.execute(q + " ORDER BY closing_date, province, job_title").fetchall()
