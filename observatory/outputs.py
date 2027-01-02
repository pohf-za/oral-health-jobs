"""Builds every weekly output from the database: Excel master + bulletin workbook, public/internal/history
dashboards (static HTML, no server needed), posters (PNG), PDF bulletin, captions, QA register, backup."""
from __future__ import annotations

import base64
import datetime as dt
import html
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import segno
from jinja2 import Environment, FileSystemLoader, select_autoescape
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .core import CATEGORY_ORDER, PROVINCES, ROOT, SETTINGS, category_label, connect, load_yaml, now, \
    path_for, publishable, today

OBS = SETTINGS["observatory"]
env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))


def _b64(p: Path) -> str:
    return base64.b64encode(p.read_bytes()).decode()


ASSETS = ROOT / "assets"
FONTS = {k: _b64(ASSETS / "fonts" / f) for k, f in {
    "figtree_xb": "Figtree-ExtraBold.ttf", "figtree_b": "Figtree-Bold.ttf", "figtree_sb": "Figtree-SemiBold.ttf",
    "inter_r": "Inter-Regular.ttf", "inter_b": "Inter-Bold.ttf"}.items()}
LOGO_WHITE = _b64(ASSETS / "logos" / "logo-full-white.svg")


def week_info(d: dt.date | None = None):
    d = d or today()
    y, w, _ = d.isocalendar()
    friday = d + dt.timedelta(days=(4 - d.weekday()) % 7)
    return f"{y}-W{w:02d}", f"Week {w}, {y}", friday


def nice(d: str) -> str:
    if not d:
        return "Not stated"
    x = dt.date.fromisoformat(d)
    return f"{x.day} {x:%B %Y}"


def short(d: str) -> str:
    if not d:
        return "See advert"
    x = dt.date.fromisoformat(d)
    return f"{x.day} {x:%b %Y}"


def rand(v):
    return "R" + f"{v:,.0f}".replace(",", " ") if v else ""


def enrich(r) -> dict:
    v = dict(r)
    v["category_label"] = category_label(v["professional_category"])
    v["closing_nice"] = nice(v["closing_date"])
    v["closing_short"] = short(v["closing_date"])
    v["days_left"] = (dt.date.fromisoformat(v["closing_date"]) - today()).days if v["closing_date"] else 999
    v["urgent"] = v["days_left"] <= 7
    v["ref"] = v["reference_number"] or v["official_source_ref"] or "see advert"
    n = v["number_of_posts"]
    v["posts_text"] = f"{n} post{'s' if n and n > 1 else ''}" if n else "Posts not stated"
    if v["salary_basis"] == "hourly":
        v["salary_short"] = f"{rand(v['salary_min'])}–{rand(v['salary_max'])} per hour"
    elif v["salary_min"]:
        v["salary_short"] = rand(v["salary_min"]) + (f"–{rand(v['salary_max'])}" if v["salary_max"] != v["salary_min"] else "") + " p.a."
    else:
        v["salary_short"] = ""
    v["flags"] = json.loads(v.get("review_flags") or "[]")
    v["flags_text"] = ", ".join(f.replace("_", " ") for f in v["flags"]) or "-"
    v["is_academic"] = bool(v["is_academic"])
    return v


def data():
    db = connect()
    # Records found not to be oral health posts, and duplicates, stay in the database and audit log
    # but are left out of every dashboard, count and export.
    rows = [enrich(r) for r in db.execute("SELECT * FROM vacancies WHERE vacancy_status NOT IN ('excluded','duplicate') "
                                          "ORDER BY closing_date, province, job_title")]
    act = [v for v in rows if v["vacancy_status"] == "active"]
    pub = [v for v in act if v["publication_status"] in ("pending", "approved", "published") and publishable(v["flags"])]
    return db, rows, act, pub


def kpis(items, wk_start):
    return {
        "adverts": len(items),
        "posts": sum(v["number_of_posts"] or 0 for v in items),
        "posts_unknown": sum(1 for v in items if not v["number_of_posts"]),
        "provinces": len({v["province"] for v in items}),
        "closing7": sum(1 for v in items if 0 <= v["days_left"] <= 7),
        "closing48": sum(1 for v in items if 0 <= v["days_left"] <= 2),
        "new": sum(1 for v in items if v["date_discovered"][:10] >= wk_start),
    }


# ---------------------------------------------------------------- SVG charts (offline, accessible)

def bar_svg(pairs, title="", width=520, color="#008AAD"):
    """Responsive HTML bar chart with direct labels (no JS, prints well, screen-reader friendly)."""
    pairs = [p for p in pairs if p[1]]
    if not pairs:
        return '<p class="muted">No data yet.</p>'
    mx = max(v for _, v in pairs)
    rows = "".join(
        f'<div style="display:grid;grid-template-columns:minmax(110px,40%) 1fr;gap:10px;align-items:center;margin:6px 0">'
        f'<span style="font-size:.85rem;text-align:right">{html.escape(str(lab))}</span>'
        f'<span style="display:flex;align-items:center;gap:6px"><span style="display:inline-block;height:18px;'
        f'width:{max(1.5, 85 * val / mx):.1f}%;background:{color}"></span><b style="font-size:.85rem;color:#00334A">{val}</b></span></div>'
        for lab, val in pairs)
    return f'<div role="img" aria-label="{html.escape(title)}: ' + "; ".join(f"{html.escape(str(l))} {v}" for l, v in pairs) + f'">{rows}</div>'


TILES = {"Limpopo": (2, 0), "North West": (1, 1), "Gauteng": (2, 1), "Mpumalanga": (3, 1),
         "Northern Cape": (0, 2), "Free State": (1, 2), "KwaZulu-Natal": (2, 2), "Western Cape": (0, 3),
         "Eastern Cape": (1, 3), "National": (3, 3)}


def tilemap(counts):
    mx = max(counts.values()) if counts else 1
    cells = []
    for prov, (c, r) in TILES.items():
        n = counts.get(prov, 0)
        shade = "#E5F3F7" if n == 0 else ("#7FC4D6" if n < mx / 2 else "#008AAD")
        ink = "#00334A" if n < mx / 2 else "#fff"
        cells.append(f'<div class="tile" style="grid-column:{c + 1};grid-row:{r + 1};background:{shade};color:{ink}">'
                     f'{prov}<b>{n}</b></div>')
    return f'<div class="tilemap" role="img" aria-label="Active advertisements by province, tile map">{"".join(cells)}</div>'


def _cat_pairs(items):
    c = Counter(v["professional_category"] for v in items)
    return [(category_label(k), c[k]) for k in CATEGORY_ORDER if c.get(k)]


def _prov_pairs(items):
    c = Counter(v["province"] for v in items)
    return sorted(c.items(), key=lambda x: -x[1])


# ---------------------------------------------------------------- Excel

COLS = ["vacancy_id", "job_title", "professional_category", "is_academic", "is_management", "employer", "province",
        "district", "facility", "directorate", "location_classification", "reference_number", "official_source_ref",
        "number_of_posts", "posts_confirmed", "employment_type", "grade", "salary_min", "salary_max", "salary_basis",
        "salary_text", "qualifications", "experience", "registration", "publication_date", "closing_date",
        "closing_time", "application_method", "application_link", "enquiries", "source_id", "source_url",
        "source_document", "employment_class", "also_seen_at", "date_discovered", "date_verified", "vacancy_status",
        "publication_status", "review_flags", "x_post_url", "extraction_method", "last_updated"]


def _sheet(wb, name, headers, rows, widths=None):
    ws = wb.create_sheet(name)
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="00334A")
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append(list(r))
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(h, 18)
    return ws


def export_excel(db, rows, pub, wk):
    d = path_for("excel_dir")
    d.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)
    act = [r for r in rows if r["vacancy_status"] == "active"]
    hist = [r for r in rows if r["vacancy_status"] != "active"]
    W = {"job_title": 40, "facility": 34, "employer": 34, "salary_text": 36, "qualifications": 50, "source_url": 50}
    _sheet(wb, "Active", COLS, [[r[c] for c in COLS] for r in act], W)
    _sheet(wb, "Historical", COLS, [[r[c] for c in COLS] for r in hist], W)
    srcs = load_yaml("sources.yaml")["sources"]
    last = {r["source_id"]: dict(r) for r in db.execute(
        "SELECT * FROM scan_log s WHERE started=(SELECT MAX(started) FROM scan_log WHERE source_id=s.source_id)")}
    last_ok = {r[0]: r[1] for r in db.execute(
        "SELECT source_id, MAX(finished) FROM scan_log WHERE status LIKE 'ok%' GROUP BY source_id")}
    sh = ["id", "institution", "province", "url", "source_type", "employment_class", "access_method", "frequency",
          "priority", "auth_required", "status", "verified_on", "last_successful_scan", "last_attempted_scan",
          "last_result", "items_scanned", "oral_health_found", "notes / limitation"]
    _sheet(wb, "Source register", sh, [[s["id"], s["institution"], s["province"], s["url"], s["source_type"],
            s["employment_class"], s["access_method"], s["frequency"], s["priority"], s["auth_required"],
            s["status"], s["verified_on"], last_ok.get(s["id"], ""), last.get(s["id"], {}).get("started", ""),
            last[s["id"]]["status"] if s["id"] in last else "", last[s["id"]]["items_seen"] if s["id"] in last else "",
            last[s["id"]]["oral_health_found"] if s["id"] in last else "", (last[s["id"]]["error"] if s["id"] in last and last[s["id"]]["error"] else s["notes"])]
           for s in srcs], {"institution": 44, "url": 50, "access_method": 50, "notes / limitation": 60})
    _sheet(wb, "Audit log", ["timestamp", "vacancy_id", "action", "field", "old", "new", "actor"],
           db.execute("SELECT * FROM audit_log ORDER BY ts DESC LIMIT 5000").fetchall())
    _sheet(wb, "Publication register", ["publication_id", "iso_week", "created", "status", "mode", "approved_by",
                                        "approved_at", "posts_json", "x_urls", "notes"],
           db.execute("SELECT * FROM publications ORDER BY created DESC").fetchall())
    master = d / "POHF_OHJobs_MasterVacancyDatabase.xlsx"
    wb.save(master)
    # Weekly public bulletin workbook (publishable only, plain columns)
    wb2 = Workbook()
    wb2.remove(wb2.active)
    pc = ["vacancy_id", "category_label", "job_title", "employer", "facility", "province", "number_of_posts",
          "employment_type", "salary_text", "reference_number", "official_source_ref", "closing_date", "closing_time",
          "application_method", "application_link", "source_url"]
    _sheet(wb2, "Active vacancies", pc, [[v[c] for c in pc] for v in pub], W)
    return master, wb2


# ---------------------------------------------------------------- Dashboards

def build_site():
    db, rows, act, pub = data()
    wk, label, friday = week_info()
    wk_start = (today() - dt.timedelta(days=today().weekday())).isoformat()
    site = path_for("site_dir")
    site.mkdir(parents=True, exist_ok=True)
    updated = nice(today().isoformat())
    # Public
    pub_json = [{k: v[k] for k in ("vacancy_id", "job_title", "professional_category", "category_label", "is_academic",
                                   "employer", "facility", "province", "district", "number_of_posts", "employment_type",
                                   "salary_min", "salary_max", "salary_basis", "reference_number", "official_source_ref",
                                   "closing_date", "closing_nice", "closing_time", "application_link", "source_url",
                                   "date_discovered")} for v in pub]
    for j, v in zip(pub_json, pub):
        j["search"] = " ".join(str(v[k] or "") for k in ("job_title", "employer", "facility", "province", "district",
                                                          "reference_number", "category_label", "directorate")).lower()
    k = kpis(pub, wk_start)
    (site / "index.html").write_text(env.get_template("public.html").render(
        fonts=FONTS, logo_white=LOGO_WHITE, campaign=OBS["campaign"], tagline=OBS["tagline"], updated=updated,
        today=today().isoformat(), k=k, data_json=json.dumps(pub_json, ensure_ascii=False).replace("</", "<\\/"),
        categories=[(c, category_label(c)) for c in CATEGORY_ORDER if any(v["professional_category"] == c for v in pub)],
        provinces=sorted({v["province"] for v in pub}), employers=sorted({v["employer"] for v in pub}),
        types=sorted({v["employment_type"] for v in pub}), report_url=OBS["report_error_url"],
        contact=OBS["contact_email"], bulletin_link=f"bulletins/POHF_OHJobs_Bulletin_{wk}.pdf"), encoding="utf-8")
    (site / "vacancies.json").write_text(json.dumps(pub_json, ensure_ascii=False, indent=1), encoding="utf-8")

    # Internal
    srcs = load_yaml("sources.yaml")["sources"]
    last = {r["source_id"]: dict(r) for r in db.execute(
        "SELECT * FROM scan_log s WHERE started=(SELECT MAX(started) FROM scan_log WHERE source_id=s.source_id)")}
    src_rows = [{**s, "last_attempt": last.get(s["id"], {}).get("started", "")[:16].replace("T", " "),
                 "result": last.get(s["id"], {}).get("status"), "items_seen": last.get(s["id"], {}).get("items_seen"),
                 "found": last.get(s["id"], {}).get("oral_health_found"), "error": last.get(s["id"], {}).get("error")}
                for s in srcs]
    last_run = db.execute("SELECT MAX(finished) FROM scan_log").fetchone()[0] or "never"
    nxt = today() + dt.timedelta(days=(4 - today().weekday()) % 7 or 7)
    review = [v for v in act if not publishable(v["flags"])]
    alerts = []
    failed = [s for s in src_rows if s["result"] in ("failed", "blocked")]
    if failed:
        alerts.append(f"{len(failed)} source(s) could not be accessed in the last run: " + ", ".join(s["id"] for s in failed))
    if review:
        alerts.append(f"{len(review)} active advertisement(s) are withheld pending verification.")
    unver = [s for s in srcs if s["status"] in ("unverified", "unreachable_at_check", "bot_protected")]
    if unver:
        alerts.append(f"{len(unver)} register entries still need an official URL or manual check: " + ", ".join(s["id"] for s in unver))
    pubs = [dict(p, n_posts=len(json.loads(p["posts_json"] or "[]"))) for p in db.execute("SELECT * FROM publications ORDER BY created DESC LIMIT 12")]
    kk = kpis(act, wk_start)
    ki = {"active": len(act), "publishable": len(pub), "new_week": kk["new"], "posts": kk["posts"],
          "posts_unknown": kk["posts_unknown"], "closing7": kk["closing7"], "closing48": kk["closing48"],
          "review": len(review), "sources": len(src_rows),
          "sources_ok": sum(1 for s in src_rows if (s["result"] or "").startswith(("ok", "covered")))}
    types = Counter(v["employment_type"] for v in act)
    locs = Counter(v["location_classification"] for v in act)
    (site / "internal.html").write_text(env.get_template("internal.html").render(
        fonts=FONTS, logo_white=LOGO_WHITE, generated=now().strftime("%d %B %Y %H:%M"), last_run=str(last_run)[:16].replace("T", " "),
        next_run=f"Friday {nice(nxt.isoformat())}, 06:00 SAST", mode=SETTINGS["publication"]["mode"], alerts=alerts,
        k=ki, charts={"category": bar_svg(_cat_pairs(act), "By profession"), "province": bar_svg(_prov_pairs(act), "By province"),
                      "employer": bar_svg(Counter(v["employer"] for v in act).most_common(8), "By employer"),
                      "type": bar_svg(types.most_common(), "Employment type", color="#00334A"),
                      "location": bar_svg(locs.most_common(), "Location", color="#00334A")},
        tilemap=tilemap(Counter(v["province"] for v in act)), review=review, sources=src_rows,
        publications=pubs, all=act), encoding="utf-8")

    # History
    months = Counter(v["closing_date"][:7] for v in rows if v["closing_date"])
    cats = [c for c in CATEGORY_ORDER if any(v["professional_category"] == c for v in rows)]
    mat_rows = []
    for p in [x for x in PROVINCES]:
        vals = [sum(1 for v in rows if v["province"] == p and v["professional_category"] == c) for c in cats]
        mat_rows.append({"name": p, "vals": vals, "total": sum(vals)})
    sal = []
    for c in cats:
        s = [v for v in rows if v["professional_category"] == c and v["salary_basis"] == "annual" and v["salary_min"]]
        if s:
            sal.append({"label": category_label(c), "n": len(s), "lo": rand(min(v["salary_min"] for v in s)),
                        "hi": rand(max(v["salary_max"] for v in s))})
    grp = defaultdict(list)
    for v in rows:
        grp[(v["job_title"].lower(), (v["facility"] or "").lower())].append(v)
    repeats = [{"job_title": g[0]["job_title"], "facility": g[0]["facility"], "n": len({x["reference_number"] or x["official_source_ref"] for x in g}),
                "dates": ", ".join(sorted({x["closing_date"] for x in g}))} for g in grp.values()
               if len({x["reference_number"] or x["official_source_ref"] for x in g}) > 1]
    windows = [(dt.date.fromisoformat(v["closing_date"]) - dt.date.fromisoformat(v["publication_date"])).days
               for v in rows if v["closing_date"] and v["publication_date"]]
    window = (f"Median {sorted(windows)[len(windows) // 2]} days between publication and closing date "
              f"(n = {len(windows)} adverts with a stated publication date)." if windows else
              "Not enough adverts with a stated publication date yet. The DPSA circular date is used as the publication date where available.")
    (site / "history.html").write_text(env.get_template("history.html").render(
        fonts=FONTS, logo_white=LOGO_WHITE, generated=now().strftime("%d %B %Y"),
        since=nice(min((v["date_discovered"][:10] for v in rows), default=today().isoformat())), total=len(rows),
        charts={"monthly": bar_svg(sorted(months.items()), "By month of closing date", color="#00334A"),
                "category": bar_svg(_cat_pairs(rows), "By profession, all time"),
                "province": bar_svg(_prov_pairs(rows), "By province, all time"),
                "flags": bar_svg([("Teaching setting", sum(v["is_academic"] for v in rows)),
                                  ("Management / supervisory", sum(bool(v["is_management"]) for v in rows)),
                                  ("Sessional (hourly)", sum(v["salary_basis"] == "hourly" for v in rows))], "Flags")},
        matrix={"cols": [category_label(c) for c in cats], "rows": mat_rows}, salary=sal, repeats=repeats,
        window=window), encoding="utf-8")
    return site, pub


# ---------------------------------------------------------------- Posters, captions, bulletin

def qr_svg(url):
    return segno.make(url, error="m").svg_inline(scale=4, dark="#00334A", border=1)


def chunks(lst, n):
    return [lst[i:i + n] for i in range(0, len(lst), n)]


def render_png(jobs):
    """jobs = [(html, out_path, w, h)]. Uses headless Chromium (Playwright)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        for h, out, w, ht in jobs:
            pg = b.new_page(viewport={"width": w, "height": ht}, device_scale_factor=1)
            pg.set_content(h, wait_until="load")
            pg.screenshot(path=str(out), full_page=False)
            pg.close()
        b.close()


def render_pdf(h, out, footer="POHF Oral Health Jobs Bulletin"):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.set_content(h, wait_until="load")
        pg.pdf(path=str(out), format="A4", print_background=True, margin={"top": "14mm", "bottom": "16mm", "left": "14mm", "right": "14mm"},
               display_header_footer=True, header_template="<span></span>",
               footer_template=f'<div style="font-size:8px;width:100%;text-align:center;color:#4F5F69">{footer} &middot; page <span class="pageNumber"></span> of <span class="totalPages"></span></div>')
        b.close()


def build_posters(pub, wk, label):
    out = path_for("social_dir") / wk[:4] / wk
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.png"):
        f.unlink()
    dash = OBS["public_dashboard_url"]
    dash_short = dash.replace("https://", "").replace("http://", "").rstrip("/")
    qr = qr_svg(dash)
    wk_start = (today() - dt.timedelta(days=today().weekday())).isoformat()
    k = kpis(pub, wk_start)
    by_cat = _cat_pairs(pub)
    common = dict(fonts=FONTS, logo_white=LOGO_WHITE, week_label=label, dashboard_short=dash_short, qr=qr)
    jobs, manifest = [], []
    if not pub:
        return out, manifest
    # 1. overview (landscape + square)
    ov = {"adverts": k["adverts"], "posts": k["posts"], "new": k["new"], "closing7": k["closing7"],
          "by_cat": by_cat, "by_prov": _prov_pairs(pub)}
    for sq, (w, h) in ((False, (1600, 900)), (True, (1080, 1080))):
        name = f"POHF_OHJobs_{wk}_00_Overview_{'1080x1080' if sq else '1600x900'}.png"
        jobs.append((env.get_template("poster.html").render(**common, w=w, h=h, sq=sq, overview=True, ov=ov,
                     title="Public sector oral health jobs this week", subtitle="Verified active vacancies", page=""), out / name, w, h))
        manifest.append({"file": name, "kind": "overview", "category": "", "count": k["adverts"],
                         "alt": f"POHF Oral Health Jobs Bulletin, {label}. {k['adverts']} active public sector oral health vacancy "
                                f"advertisements in South Africa. By profession: " + "; ".join(f"{a} {b}" for a, b in by_cat) +
                                f". Details at {dash_short}."})
    # 2. category posters (4 per landscape poster)
    idx = 1
    for cat_id in CATEGORY_ORDER:
        items = [v for v in pub if v["professional_category"] == cat_id]
        if not items:
            continue
        pages = chunks(sorted(items, key=lambda v: v["closing_date"]), 4)
        for i, pg in enumerate(pages, 1):
            name = f"POHF_OHJobs_{wk}_{idx:02d}_{cat_id}_{i}of{len(pages)}_1600x900.png"
            pg_items = pg + [None] * 0
            jobs.append((env.get_template("poster.html").render(**common, w=1600, h=900, sq=False, overview=False,
                         items=pg_items, title=category_label(cat_id), subtitle=f"{len(items)} advertisement{'s' if len(items) > 1 else ''}",
                         page=f"{i}/{len(pages)}" if len(pages) > 1 else ""), out / name, 1600, 900))
            manifest.append({"file": name, "kind": "category", "category": cat_id, "count": len(pg),
                             "alt": f"{category_label(cat_id)} vacancies, poster {i} of {len(pages)}. " + " ".join(
                                 f"{v['job_title']}, {v['directorate'] + ', ' if v['directorate'] else ''}{v['facility'] or v['employer']}, {v['province']}, {v['posts_text']}, "
                                 f"reference {v['ref']}, closing {v['closing_nice']}." for v in pg)})
            idx += 1
    # 3. urgent deadlines
    urgent = [v for v in pub if 0 <= v["days_left"] <= SETTINGS["publication"]["closing_soon_days"]]
    if urgent:
        for i, pg in enumerate(chunks(urgent, 4), 1):
            name = f"POHF_OHJobs_{wk}_90_ClosingSoon_{i}_1600x900.png"
            jobs.append((env.get_template("poster.html").render(**common, w=1600, h=900, sq=False, overview=False,
                         items=pg, title="Closing soon: apply now", subtitle="Deadlines within 7 days", page=""), out / name, 1600, 900))
            manifest.append({"file": name, "kind": "urgent", "category": "", "count": len(pg),
                             "alt": "Vacancies closing within seven days. " + " ".join(
                                 f"{v['job_title']}, {v['facility'] or v['employer']}, closing {v['closing_nice']}." for v in pg)})
    render_png(jobs)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return out, manifest


def captions(pub, manifest, wk, label, priority_note=""):
    dash = OBS["public_dashboard_url"]
    # X charges far more for posts containing a URL (verified 30 Nov 2026: $0.200 vs $0.015 per post),
    # so by default only the lead post carries the link; replies point back to it.
    link_all = SETTINGS["publication"].get("link_in_every_post", False)
    provs = len({v["province"] for v in pub})
    wk_start = (today() - dt.timedelta(days=today().weekday())).isoformat()
    new = [v for v in pub if v["date_discovered"][:10] >= wk_start]
    posts = []
    if pub:
        lead = (f"PUBLIC SECTOR ORAL HEALTH JOBS | WEEKLY BULLETIN\n\n"
                f"{len(pub)} active vacancy advert{'s' if len(pub) != 1 else ''} in {provs} province{'s' if provs != 1 else ''}"
                + (f" ({len(new)} new)" if new and len(new) != len(pub) else "") + ".\n\n"
                f"Closing dates and official application links: {dash}\n\n"
                f"Verify details in the official advert.{priority_note}\n\n#POHF #OralHealthJobs #PublicHealth")
        posts.append({"text": lead, "media": [m["file"] for m in manifest if m["kind"] == "overview" and "1600x900" in m["file"]],
                      "alt": [m["alt"] for m in manifest if m["kind"] == "overview" and "1600x900" in m["file"]]})
        for cat_id in CATEGORY_ORDER:
            ms = [m for m in manifest if m["category"] == cat_id]
            items = [v for v in pub if v["professional_category"] == cat_id]
            if not ms:
                continue
            dates = sorted(v["closing_date"] for v in items)
            rng = short(dates[0]) if dates[0] == dates[-1] else f"{short(dates[0])} to {short(dates[-1])}"
            where = dash if link_all else "the link in the first post of this thread (or scan the QR code)"
            txt = (f"ORAL HEALTH JOBS | {category_label(cat_id).upper()}\n\n{len(items)} advertised "
                   f"opportunit{'ies' if len(items) != 1 else 'y'} in South Africa's public sector.\n"
                   f"Closing: {rng}\n\nOfficial application information: {where}\n\n#POHF #OralHealthJobs")
            for j in range(0, len(ms), 4):   # X allows max 4 images per post
                posts.append({"text": txt if j == 0 else f"{category_label(cat_id)} (continued).",
                              "media": [m["file"] for m in ms[j:j + 4]], "alt": [m["alt"] for m in ms[j:j + 4]]})
        urg = [m for m in manifest if m["kind"] == "urgent"]
        if urg:
            posts.append({"text": "CLOSING WITHIN 7 DAYS\n\nThese oral health posts close soon. Apply only via the official advert"
                                  + (f": {dash}" if link_all else " (link in the first post of this thread).") + "\n\n#OralHealthJobs",
                          "media": [m["file"] for m in urg[:4]], "alt": [m["alt"] for m in urg[:4]]})
    else:
        posts.append({"text": ("PUBLIC SECTOR ORAL HEALTH JOBS | WEEKLY UPDATE\n\nPOHF checked official public sector recruitment "
                               "sources this week and found no active oral health vacancy advertisements that we could verify."
                               f"{priority_note}\n\nWe check every Friday: {dash}\n\n#POHF #OralHealthJobs"), "media": [], "alt": []})
    posts = posts[:SETTINGS["publication"]["max_posts_per_run"]]
    import re as _re
    xlen = lambda t: len(_re.sub(r"https?://\S+", "x" * 23, t))   # X counts every link as 23 characters
    for p in posts:
        if xlen(p["text"]) > 280:   # X standard limit: trim hashtags first, then body
            p["text"] = p["text"].replace("\n\n#POHF #OralHealthJobs #PublicHealth", "\n\n#OralHealthJobs")
            if xlen(p["text"]) > 280:
                p["text"] = p["text"].replace("\n\n#OralHealthJobs", "")
            if xlen(p["text"]) > 280:
                p["flag"] = "TOO_LONG_EDIT_BEFORE_POSTING"
    d = path_for("social_dir") / wk[:4] / wk
    d.mkdir(parents=True, exist_ok=True)
    (d / "x_thread.json").write_text(json.dumps(posts, indent=1, ensure_ascii=False), encoding="utf-8")
    (d / "x_thread_preview.txt").write_text("\n\n---------------- next post in thread ----------------\n\n".join(
        p["text"] + ("\n[images: " + ", ".join(p["media"]) + "]" if p["media"] else "") for p in posts), encoding="utf-8")
    return posts


def build_bulletin(pub, wk, label, wb2, priority_note=""):
    d = path_for("bulletin_dir") / wk[:4]
    d.mkdir(parents=True, exist_ok=True)
    wk_start = (today() - dt.timedelta(days=today().weekday())).isoformat()
    k = kpis(pub, wk_start)
    by_prov = []
    for p, n in _prov_pairs(pub):
        by_prov.append((p, n, sum(v["number_of_posts"] or 0 for v in pub if v["province"] == p) or "not stated"))
    sections = [{"label": category_label(c), "rows": [v for v in pub if v["professional_category"] == c]}
                for c in CATEGORY_ORDER if any(v["professional_category"] == c for v in pub)]
    note = ("<p class='small'>" + html.escape(priority_note.strip()) + "</p>") if priority_note else ""
    h = env.get_template("bulletin.html").render(
        fonts=FONTS, logo_white=LOGO_WHITE, week_label=label, published=nice(today().isoformat()), tagline=OBS["tagline"],
        report_url=OBS["report_error_url"], contact=OBS["contact_email"], dashboard=OBS["public_dashboard_url"],
        k=k, by_prov=by_prov, sections=sections, coverage_note=note)
    pdf = d / f"POHF_OHJobs_Bulletin_{wk}.pdf"
    render_pdf(h, pdf)
    xlsx = d / f"POHF_OHJobs_Bulletin_{wk}.xlsx"
    wb2.save(xlsx)
    site_b = path_for("site_dir") / "bulletins"
    site_b.mkdir(parents=True, exist_ok=True)
    shutil.copy(pdf, site_b / pdf.name)
    shutil.copy(xlsx, site_b / xlsx.name)
    return pdf, xlsx


def qa_register(db, act, wk):
    d = path_for("qa_dir")
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    for v in act:
        if not publishable(v["flags"]) or v["flags"]:
            rows.append({"vacancy_id": v["vacancy_id"], "title": v["job_title"], "province": v["province"],
                         "closing_date": v["closing_date"], "flags": v["flags_text"],
                         "blocking": not publishable(v["flags"]), "source_url": v["source_url"],
                         "action": _action(v["flags"])})
    p = d / f"POHF_OHJobs_Exceptions_{wk}.csv"
    import csv
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["vacancy_id", "title", "province", "closing_date", "flags", "blocking", "action", "source_url"])
        w.writeheader()
        w.writerows(rows)
    return p, rows


def _action(flags):
    acts = {"aggregator_only_needs_official_match": "Find the post in the official DPSA/departmental circular; record the official URL in manual_intake.csv.",
            "category_inferred_from_context": "Published: generic title in an oral health service. Check the category is right.",
            "not_oral_health": "Excluded automatically: not an oral health post. No action unless this is wrong.",
            "missing_closing_date": "Confirm closing date from the official advert.",
            "RISK_unusual_or_fraud_signal": "Escalate to ED: possible fraudulent or unusual advert. Do not publish.",
            "conflicting_closing_date": "Check the official advert for an amendment; record the correct date.",
            "manual_extraction_required": "Open the circular PDF and capture the post details manually.",
            "lead_only_manual_extraction_required": "Open the link and capture the post details if it is a live vacancy.",
            "posts_not_stated": "No action needed unless the advert states a number (do not assume 1).",
            "missing_reference": "Check the advert for a reference number."}
    return " ".join(acts[f] for f in flags if f in acts)


def backup(db):
    d = path_for("backup_dir")
    d.mkdir(parents=True, exist_ok=True)
    src = path_for("database")
    dst = d / f"observatory_{today().isoformat()}.sqlite"
    db.commit()
    bk = __import__("sqlite3").connect(dst)
    db.backup(bk)
    bk.close()
    for old in sorted(d.glob("observatory_*.sqlite"))[:-12]:   # keep 12 weekly snapshots
        old.unlink()
    return dst


def build_all(priority_note: str = ""):
    db, rows, act, pub = data()
    wk, label, _ = week_info()
    master, wb2 = export_excel(db, rows, pub, wk)
    site, pub = build_site()
    social, manifest = build_posters(pub, wk, label)
    posts = captions(pub, manifest, wk, label, priority_note)
    pdf, xlsx = build_bulletin(pub, wk, label, wb2, priority_note)
    qa, exc = qa_register(db, act, wk)
    bk = backup(db)
    db.execute("INSERT OR IGNORE INTO publications VALUES (?,?,?,?,?,?,?,?,?,?)",
               (f"PUB-{wk}", wk, now().isoformat(), "awaiting_approval" if SETTINGS["publication"]["mode"] == "A" else "ready",
                SETTINGS["publication"]["mode"], "", "", json.dumps(posts), "", ""))
    db.execute("UPDATE publications SET posts_json=? WHERE publication_id=? AND status IN ('awaiting_approval','ready')",
               (json.dumps(posts), f"PUB-{wk}"))
    db.commit()
    return {"week": wk, "active": len(act), "publishable": len(pub), "withheld": len(act) - len(pub),
            "posters": len(manifest), "x_posts": len(posts), "excel": str(master.relative_to(ROOT)),
            "bulletin_pdf": str(pdf.relative_to(ROOT)), "bulletin_xlsx": str(xlsx.relative_to(ROOT)),
            "site": str(site.relative_to(ROOT)), "exceptions": len(exc), "qa": str(qa.relative_to(ROOT)),
            "backup": str(bk.relative_to(ROOT))}
