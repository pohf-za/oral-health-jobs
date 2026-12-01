"""Weekly executive report for the Office of the Executive Director (HTML file + optional email)."""
from __future__ import annotations

import json
import os
import smtplib
from collections import Counter
from email.mime.text import MIMEText

from .core import SETTINGS, category_label, connect, load_yaml, now, path_for, publishable, today
from .outputs import ROOT, data, kpis, nice, week_info


def weekly_report() -> str:
    db, rows, act, pub = data()
    wk, label, _ = week_info()
    run = db.execute("SELECT run_id FROM scan_log ORDER BY started DESC LIMIT 1").fetchone()
    scans = [dict(r) for r in db.execute("SELECT * FROM scan_log WHERE run_id=?", (run[0],))] if run else []
    srcs = {s["id"]: s for s in load_yaml("sources.yaml")["sources"]}
    ok = [s for s in scans if s["status"].startswith(("ok", "covered"))]
    bad = [s for s in scans if s["status"] in ("failed", "blocked")]
    manual = [s for s in scans if s["status"] == "manual_check"]
    import datetime as dt
    wk_start = (today() - dt.timedelta(days=today().weekday())).isoformat()
    k = kpis(pub, wk_start)
    ka = kpis(act, wk_start)
    pubrow = db.execute("SELECT * FROM publications WHERE publication_id=?", (f"PUB-{wk}",)).fetchone()
    manifest_p = path_for("social_dir") / wk[:4] / wk / "manifest.json"
    n_posters = len(json.loads(manifest_p.read_text())) if manifest_p.exists() else 0
    withheld = [v for v in act if not publishable(v["flags"])]
    decisions = []
    if pubrow and pubrow["status"] == "awaiting_approval":
        decisions.append(f"Approve this week's bulletin and X thread (Mode A). Review: 07_Social_Media_Assets/{wk[:4]}/{wk}/x_thread_preview.txt")
    if any("RISK" in v["flags_text"] for v in withheld):
        decisions.append("A possible fraudulent or unusual advert was detected - see exceptions register.")
    if bad:
        decisions.append(f"{len(bad)} source(s) failed or are blocked - decide whether to fund/assign manual checks.")
    by_cat = Counter(v["category_label"] for v in pub)
    by_prov = Counter(v["province"] for v in pub)
    obs = []
    if pub:
        top_p = by_prov.most_common(1)[0]
        obs.append(f"{top_p[0]} accounts for {top_p[1]} of {len(pub)} publishable advertisements this week.")
        missing = [p for p in ["Eastern Cape", "Free State", "Gauteng", "KwaZulu-Natal", "Limpopo", "Mpumalanga",
                               "North West", "Northern Cape", "Western Cape"] if p not in by_prov]
        if missing:
            obs.append("No verified active oral health advertisements found for: " + ", ".join(missing) +
                       ". This may reflect no recruitment or sources not yet monitored/accessible - not a confirmed absence.")
        acad = sum(1 for v in pub if v["is_academic"])
        if acad:
            obs.append(f"{acad} of {len(pub)} advertisements are in teaching settings (academic oral health centres).")
    li = lambda xs: "".join(f"<li>{x}</li>" for x in xs) or "<li>None</li>"
    h = f"""<!DOCTYPE html><html lang="en-ZA"><head><meta charset="utf-8"><title>Observatory weekly report {wk}</title>
<style>body{{font-family:Inter,Arial,sans-serif;font-size:15px;line-height:1.5;color:#1B2A33;max-width:820px;margin:24px auto;padding:0 16px}}
h1,h2{{font-family:Figtree,Arial,sans-serif;color:#00334A}} h1{{font-size:24px}} h2{{font-size:18px;border-top:4px solid #008AAD;padding-top:8px;margin-top:22px}}
table{{border-collapse:collapse;width:100%}} td,th{{border-bottom:1px solid #D5DEE3;padding:5px 8px;text-align:left}} th{{background:#00334A;color:#fff}}</style></head><body>
<p style="color:#00567E;font-weight:700;letter-spacing:.06em;font-size:12px">POHF ORAL HEALTH JOBS OBSERVATORY &middot; WEEKLY REPORT TO THE EXECUTIVE DIRECTOR</p>
<h1>{label}: {k['adverts']} verified active advertisements, {len(withheld)} awaiting verification</h1>
<h2>Decisions requiring ED intervention</h2><ul>{li(decisions)}</ul>
<h2>Source monitoring</h2><table><tr><th>Sources in register</th><th>Checked successfully</th><th>Failed / blocked</th><th>Manual check required</th></tr>
<tr><td>{len(srcs)}</td><td>{len(ok)}</td><td>{len(bad)}</td><td>{len(manual)}</td></tr></table>
<ul>{li([f"{srcs.get(s['source_id'], {}).get('institution', s['source_id'])}: {s['status']} - {s['error'][:160]}" for s in bad])}</ul>
<h2>Vacancies</h2><table><tr><th>Measure</th><th>Verified (publishable)</th><th>All active incl. withheld</th></tr>
<tr><td>Active advertisements</td><td>{k['adverts']}</td><td>{ka['adverts']}</td></tr>
<tr><td>New this week</td><td>{k['new']}</td><td>{ka['new']}</td></tr>
<tr><td>Posts where stated</td><td>{k['posts']}</td><td>{ka['posts']}</td></tr>
<tr><td>Adverts not stating number of posts</td><td>{k['posts_unknown']}</td><td>{ka['posts_unknown']}</td></tr>
<tr><td>Closing within 7 days</td><td>{k['closing7']}</td><td>{ka['closing7']}</td></tr></table>
<p><b>By profession:</b> {"; ".join(f"{a}: {b}" for a, b in by_cat.most_common()) or "none"}<br>
<b>By province:</b> {"; ".join(f"{a}: {b}" for a, b in by_prov.most_common()) or "none"}</p>
<h2>Communications</h2><p>Posters generated: {n_posters}. X publication status: <b>{pubrow['status'] if pubrow else 'not built'}</b>
{(' &middot; ' + pubrow['x_urls']) if pubrow and pubrow['x_urls'] else ''}. Mode {SETTINGS['publication']['mode']}; X integration {'enabled' if SETTINGS['publication']['x_enabled'] else 'not yet enabled'}.</p>
<h2>Data quality and outstanding verification</h2><ul>{li([f"{v['vacancy_id']} {v['job_title']} ({v['province']}): {v['flags_text']}" for v in withheld[:15]])}</ul>
<h2>Emerging workforce observations</h2><ul>{li(obs)}</ul>
<p style="font-size:12px;color:#4F5F69">Advertised vacancies are not equivalent to funded vacancies, appointments or workforce shortages. Generated {now():%d %B %Y %H:%M} SAST.</p>
</body></html>"""
    d = path_for("report_dir") / wk[:4]
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"POHF_OHJobs_ExecutiveReport_{wk}.html"
    p.write_text(h, encoding="utf-8")
    sent = _email(f"Oral Health Jobs Observatory: weekly report {label}", h)
    return f"report written: {p.relative_to(ROOT)}; email: {sent}"


def _email(subject, html_body):
    cfg = SETTINGS["email_report"]
    if not cfg["enabled"]:
        return "disabled"
    host, port, user, pw = (os.getenv(cfg[k]) for k in ("smtp_host_env", "smtp_port_env", "smtp_user_env", "smtp_password_env"))
    if not all([host, port, user, pw]):
        return "not configured"
    msg = MIMEText(html_body, "html", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = subject, user, ", ".join(cfg["to"])
    with smtplib.SMTP(host, int(port)) as s:
        s.starttls()
        s.login(user, pw)
        s.sendmail(user, cfg["to"], msg.as_string())
    return "sent"
