"""Pipeline orchestration and command-line interface.

    python -m observatory scan          # scan all sources in the register
    python -m observatory maintain      # daily: expire closed vacancies, rebuild dashboards
    python -m observatory build         # Excel, dashboards, posters, bulletin, QA register
    python -m observatory approve --by "Name"   # ED approval (Mode A) for this week's publication
    python -m observatory publish       # X publication (respects mode + approval + x_enabled)
    python -m observatory report        # weekly executive report (+ email if configured)
    python -m observatory friday        # scan -> build -> (publish) -> report
    python -m observatory ingest-capture data/captures/<file>.json   # load a verified manual/browser capture
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
import uuid

from .core import SETTINGS, Vacancy, classify, smart_title, connect, employment_type, expire_closed, load_yaml, \
    location_class, now, parse_date, parse_posts, parse_salary, upsert
from .adapters import ADAPTERS, parse_post_blocks
from .fetch import FetchBlocked


def iso_week(d=None) -> str:
    d = d or now().date()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def scan(only: list[str] | None = None) -> dict:
    db = connect()
    run_id = f"scan-{now():%Y%m%d-%H%M}-{uuid.uuid4().hex[:4]}"
    db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?)", (run_id, "scan", now().isoformat(), "", "running", ""))
    summary = {"run_id": run_id, "sources": 0, "ok": 0, "failed": [], "manual": [], "new": 0, "updated": 0,
               "found": 0, "priority_failed": []}
    for src in load_yaml("sources.yaml")["sources"]:
        if only and src["id"] not in only:
            continue
        fn = ADAPTERS.get(src["adapter"])
        summary["sources"] += 1
        if fn is None:   # covered_by_dpsa / manual
            if src["adapter"] == "manual":
                summary["manual"].append(src["id"])
            else:
                summary["ok"] += 1
            db.execute("INSERT INTO scan_log VALUES (?,?,?,?,?,?,?,?)",
                       (run_id, src["id"], now().isoformat(), now().isoformat(),
                        "manual_check" if src["adapter"] == "manual" else "covered_elsewhere", 0, 0, ""))
            continue
        log = {"items_seen": 0}
        started = now().isoformat()
        try:
            hits = fn(src, log)
            for v in hits:
                _, state = upsert(db, v)
                summary[state] = summary.get(state, 0) + 1
            if src.get("full_listing") and hits and log["items_seen"]:
                # Whole listing is read every scan: an active advert from this source that is no longer
                # listed has been withdrawn or superseded. Kept for history, removed from active views.
                keys = [v.key() for v in hits]
                ts = now().isoformat(timespec="seconds")
                gone = db.execute(
                    f"SELECT vacancy_id FROM vacancies WHERE source_id=? AND vacancy_status='active' "
                    f"AND dedupe_key NOT IN ({','.join('?' for _ in keys)})", [src["id"]] + keys).fetchall()
                for (gid,) in gone:
                    db.execute("UPDATE vacancies SET vacancy_status='withdrawn', last_updated=? WHERE vacancy_id=?",
                               (ts, gid))
                    db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)",
                               (ts, gid, "withdrawn", "vacancy_status", "active", "withdrawn",
                                "pipeline: no longer on full listing"))
                summary["withdrawn"] = summary.get("withdrawn", 0) + len(gone)
            summary["found"] += len(hits)
            summary["ok"] += 1
            status, err = "ok", ""
        except FetchBlocked as e:
            status, err = "blocked", str(e)
            summary["manual"].append(src["id"])
        except Exception as e:  # never let one source stop the run
            status, err = "failed", f"{type(e).__name__}: {e}"
            summary["failed"].append(src["id"])
            if src.get("priority") == 1:
                summary["priority_failed"].append(src["id"])
            traceback.print_exc(file=sys.stderr)
        db.execute("INSERT INTO scan_log VALUES (?,?,?,?,?,?,?,?)",
                   (run_id, src["id"], started, now().isoformat(), status, log["items_seen"],
                    len(hits) if status == "ok" else 0, err[:500]))
        db.commit()
    expire_closed(db)
    db.execute("UPDATE runs SET finished=?, status=?, summary=? WHERE run_id=?",
               (now().isoformat(), "ok" if not summary["priority_failed"] else "partial", json.dumps(summary), run_id))
    db.commit()
    return summary


def ingest_capture(path: str) -> dict:
    """Load a verified capture (e.g. browser capture or manual check) through the same parsing,
    classification, validation and dedupe rules as the automated adapters."""
    cap = json.load(open(path, encoding="utf-8"))
    db = connect()
    counts = {}
    run_id = f"capture-{cap.get('captured_on')}"
    for r in cap.get("gauteng", []):
        cat, flags, acad, mgmt = classify(r["job_title"], r["facility"] + " " + r["directorate"])
        if not cat:
            continue
        smin, smax, basis = parse_salary(r["salary_text"])
        posts = parse_posts(r["posts"])
        title = smart_title(r["job_title"])
        v = Vacancy(job_title=title, employer="Gauteng Department of Health", province="Gauteng",
                    source_id=r["source_id"], source_url=r["source_url"], facility=r["facility"].title() if r["facility"].isupper() else r["facility"],
                    district="Ekurhuleni Health District" if "EKURHULENI" in r["facility"] else "",
                    directorate=r["directorate"].title() if r["directorate"].isupper() else r["directorate"],
                    location_classification=location_class(r["facility"]),
                    reference_number=r["reference_number"].upper(), number_of_posts=posts, posts_confirmed=posts is not None,
                    employment_type=employment_type(title + " " + r["salary_text"]), grade=_grade(title),
                    salary_min=smin, salary_max=smax, salary_basis=basis, salary_text=r["salary_text"],
                    qualifications=r["requirements"], registration="HPCSA" if "HPCSA" in r["requirements"] else "",
                    closing_date=parse_date(r["closing"]), application_method="Online (Gauteng Professional Job Centre)",
                    application_link="https://jobs.gauteng.gov.za", enquiries=r["enquiries"],
                    professional_category=cat, is_academic=acad, is_management=mgmt, raw_text=r["requirements"],
                    extraction_method="rule", review_flags=flags)
        _, st = upsert(db, v, actor=run_id)
        counts[st] = counts.get(st, 0) + 1
    for r in cap.get("govpage_wc", []):
        for v in parse_post_blocks(r["post"], employer="Western Cape Department of Health and Wellness",
                                   province="Western Cape", source_id=r["source_id"], source_url=r["url"],
                                   employment_class="secondary_aggregator", circular=r["circ"]):
            _, st = upsert(db, v, actor=run_id)
            counts[st] = counts.get(st, 0) + 1
    for sid, n in (("gp_jobcentre", len(cap.get("gauteng", []))), ("govpage", len(cap.get("govpage_wc", [])))):
        db.execute("INSERT INTO scan_log VALUES (?,?,?,?,?,?,?,?)",
                   (run_id, sid, now().isoformat(), now().isoformat(), "ok_manual_capture", n, n, ""))
    expire_closed(db)
    db.commit()
    return counts


def _grade(t):
    import re
    m = re.search(r"grade\s*\d(\s*(-|to)\s*\d)?", t, re.I)
    return m.group(0).title() if m else ""


def main(argv=None):
    ap = argparse.ArgumentParser(prog="observatory")
    ap.add_argument("command", choices=["scan", "maintain", "build", "approve", "publish", "report", "friday",
                                        "ingest-capture", "export", "status"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--by", default="")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    from . import outputs, publish, report
    if a.command == "scan":
        print(json.dumps(scan(a.only), indent=1))
    elif a.command == "ingest-capture":
        print(ingest_capture(a.arg))
    elif a.command == "maintain":
        db = connect()
        n = expire_closed(db)
        outputs.build_site()
        print(f"expired {n}; dashboards rebuilt")
    elif a.command in ("build", "export"):
        print(json.dumps(outputs.build_all(), indent=1))
    elif a.command == "approve":
        print(publish.approve(a.by))
    elif a.command == "publish":
        print(json.dumps(publish.publish(dry_run=a.dry_run), indent=1))
    elif a.command == "report":
        print(report.weekly_report())
    elif a.command == "status":
        db = connect()
        for r in db.execute("SELECT vacancy_status, publication_status, COUNT(*) n FROM vacancies GROUP BY 1,2"):
            print(dict(r))
    elif a.command == "friday":
        s = scan(a.only)
        if s["priority_failed"]:
            print("Priority source(s) unavailable:", s["priority_failed"], "- publication will note the limitation")
        print(json.dumps(outputs.build_all(), indent=1))
        print(json.dumps(publish.publish(dry_run=a.dry_run), indent=1))
        print(report.weekly_report())


if __name__ == "__main__":
    main()
