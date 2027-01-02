"""Offline tests. Run: python -m pytest tests  (or: python tests/test_pipeline.py)"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from observatory import core  # noqa: E402

SAMPLE = """
PROVINCIAL ADMINISTRATION: WESTERN CAPE DEPARTMENT OF HEALTH AND WELLNESS
APPLICATIONS : Only applications submitted online will be accepted. Please visit www.westerncapegov.erecruit.co
CLOSING DATE : 11 December 2026, 17:00PM
NOTE : It will be expected of candidates to be available for selection interviews.
OTHER POSTS
POST 43/301 : DENTAL THERAPIST GRADE 1 TO 3 (X2 POSTS) Garden Route District
SALARY : Grade 1: R413 121 per annum Grade 3: R564 822 per annum (plus a non-pensionable rural allowance of 22%)
CENTRE : George Sub-district
REQUIREMENTS : Appropriate qualification that allows registration with the HPCSA as a Dental Therapist.
DUTIES : Render oral health services.
ENQUIRIES : Ms A Person Tel No: (044) 000 0000
POST 43/302 : PROFESSIONAL NURSE GRADE 1 (GENERAL)
SALARY : R307 473 per annum
CENTRE : George Hospital
POST 43/303 : DENTAL ASSISTANT GRADE 1 REF NO: WC123/2026
SALARY : R225 777 per annum
CENTRE : Knysna Clinic
REQUIREMENTS : Registration with the HPCSA as Dental Assistant. Applicants must pay an application fee.
"""


def setup_db():
    d = tempfile.mkdtemp()
    core.SETTINGS["paths"]["database"] = os.path.join(d, "t.sqlite")
    return core.connect()


def test_parser_and_classification():
    from observatory.adapters import parse_post_blocks
    v = parse_post_blocks(SAMPLE, employer="WC Health", province="Western Cape", source_id="dpsa_psvc",
                          source_url="https://example/cc.pdf", circular="DPSA 43/2026")
    assert [x.professional_category for x in v] == ["dental_therapist", "dental_assistant"], v
    t = v[0]
    assert t.number_of_posts == 2 and t.posts_confirmed
    assert t.closing_date == "2026-12-11" and t.closing_time == "17:00"
    assert t.salary_min == 413121 and t.salary_max == 564822
    assert t.location_classification == "rural"
    assert "Garden Route" in t.directorate
    assert v[1].reference_number == "WC123/2026" and v[1].number_of_posts is None   # never assume 1
    assert "RISK_unusual_or_fraud_signal" in core.validate(v[1])


def test_negatives():
    for t in ["Professional Nurse", "Medical Officer", "Doctoral researcher", "Electoral officer",
              "Lecturer (Professional Officer Academic and Student Examination)"]:
        assert core.classify(t, "Gauteng College of Nursing")[0] is None, t


def test_dedupe_official_overrides_aggregator_and_conflicts():
    db = setup_db()
    base = dict(job_title="Dentist Grade 1", employer="KZN Health", province="KwaZulu-Natal",
                reference_number="REF 1/2026", closing_date="2099-01-10", professional_category="dentist")
    agg = core.Vacancy(source_id="govpage", source_url="https://govpage/x", employment_class="secondary_aggregator", **base)
    vid, st = core.upsert(db, agg)
    assert st == "new"
    assert db.execute("select publication_status from vacancies").fetchone()[0] == "withheld"
    off = core.Vacancy(source_id="kzn_health", source_url="https://kznhealth/x.pdf", **base)
    vid2, st2 = core.upsert(db, off)
    row = db.execute("select * from vacancies").fetchone()
    assert vid2 == vid and row["publication_status"] == "pending" and "govpage" in row["also_seen_at"]
    later = core.Vacancy(source_id="govpage", source_url="https://govpage/y", employment_class="secondary_aggregator",
                         **{**base, "closing_date": "2099-01-17"})
    core.upsert(db, later)
    row = db.execute("select * from vacancies").fetchone()
    assert "conflicting_closing_date" in row["review_flags"] and row["publication_status"] == "withheld"


def test_expiry_keeps_history():
    db = setup_db()
    v = core.Vacancy(job_title="Oral Hygienist", employer="X", province="Gauteng", source_id="s", source_url="u",
                     reference_number="A1", closing_date="2000-01-01", professional_category="oral_hygienist")
    core.upsert(db, v)
    db.execute("update vacancies set vacancy_status='active'")
    assert core.expire_closed(db) == 1
    assert db.execute("select vacancy_status from vacancies").fetchone()[0] == "closed"
    assert db.execute("select count(*) from audit_log where action='expired'").fetchone()[0] == 1



def test_gauteng_adapter_on_saved_page():
    """Uses real page structure captured from jobs.gauteng.gov.za on 2026-11-30."""
    from observatory import adapters
    fx = Path(__file__).parent / "fixtures"
    def fake_get(url, binary=False):
        if "ViewJob" not in url:
            return (fx / "gp_jobs.html").read_text()
        return (fx / ("gp_job_detail_psychiatry.html" if "AAA" in url else "gp_job_detail.html")).read_text()
    adapters.get = fake_get
    src = {"id": "gp_jobcentre", "url": "https://jobs.gauteng.gov.za/Public/Jobs.aspx", "employment_class": "core_government"}
    log = {"items_seen": 0}
    out = adapters.gauteng_jobcentre(src, log)
    assert log["items_seen"] == 2 and len(out) == 1
    v = out[0]
    assert v.reference_number == "REFS/057509" and v.number_of_posts == 1 and v.directorate == "ORAL HEALTH"
    assert v.closing_date == "2026-12-07" and v.salary_min == 413121 and v.professional_category == "oral_hygienist"
    assert v.source_url == "https://jobs.gauteng.gov.za/Public/ViewJob.aspx?u=9GxFZ3cHtSV6lKtM6BZh0g=="


def test_no_false_matches_inside_words():
    """2 Jan 2027: 'Medical Specialist: Accident and Emergency' was listed as a dental specialist
    because 'acciDENT' contains 'dent'. Whole-word matching only."""
    for title, ctx in [("Medical Specialist: Accident and Emergency", "Tembisa Provincial Tertiary Hospital Accident and Emergency"),
                       ("Medical Officer: Accident and Emergency", ""), ("Incidental Worker", ""),
                       ("Registrar (Medical): various disciplines", ""), ("Medical Specialist (ENT)", ""),
                       ("Administration Clerk", "Tembisa Hospital"), ("Electoral Officer", "")]:
        assert core.classify(title, ctx)[0] is None, title


def test_management_admin_clinical_posts_in_oral_health_services():
    cases = {("Administration Clerk", "Oral Health Centre, Tygerberg"): "oral_health_admin_support",
             ("Data Capturer", "Dental Clinic"): "oral_health_admin_support",
             ("Head Clinical Unit Grade 1-2", "University of Pretoria Oral Health Centre Oral and Maxillofacial Pathology"): "oral_health_manager",
             ("Assistant Director: Oral Health", "Head Office"): "oral_health_manager",
             ("Professional Nurse", "Maxillofacial and Oral Surgery"): "oral_health_services_other",
             ("Oral Health Promoter", ""): "oral_health_promotion",
             ("Dental Therapy (12 Months Contract)", ""): "dental_therapist"}
    for (title, ctx), want in cases.items():
        assert core.classify(title, ctx)[0] == want, (title, core.classify(title, ctx))
    # context-inferred posts are published, with a review flag
    assert core.publishable(["category_inferred_from_context"])


def test_reclassify_excludes_non_oral_health_record():
    db = setup_db()
    v = core.Vacancy(job_title="Medical Specialist: Accident and Emergency", employer="Gauteng Department of Health",
                     province="Gauteng", source_id="gp_jobcentre", source_url="u", reference_number="R1",
                     facility="Tembisa Provincial Tertiary Hospital", directorate="Accident and Emergency",
                     closing_date="2099-01-15", professional_category="dental_specialist")
    core.upsert(db, v)
    res = core.reclassify_active(db)
    row = db.execute("select vacancy_status, publication_status from vacancies").fetchone()
    assert res["excluded"] and tuple(row) == ("excluded", "withheld")


def test_kzn_multi_post_row_keeps_only_oral_health_post():
    from observatory.adapters import _kzn_oral_post
    t, f = _kzn_oral_post("KH04/2026 Dentist (grade 1 and 2) Chief Diagnostic radiographer (grade 1 and 2) "
                          "Professional nurse (speciality: advanced midwife) (grade 1-2) KwaMagwa")
    assert t == "Dentist (grade 1 and 2)" and f == "KwaMagwa"
    t, f = _kzn_oral_post("UMZIN06/2026 Clinical Programme Coordinator - Health lifestyle School & Oral Health "
                          "uMzinyathi Health District Office")
    assert core.classify(t, f)[0] == "oral_health_manager" and "District Office" in f, (t, f)


def test_same_advert_stored_twice_is_marked_duplicate():
    db = setup_db()
    base = dict(job_title="Dentist (grade 1 and 2)", employer="KwaZulu-Natal Department of Health", province="KwaZulu-Natal",
                source_id="kzn_health", source_url="https://www.kznhealth.gov.za/KH04.2026.pdf", closing_date="2099-02-05",
                professional_category="dentist")
    core.upsert(db, core.Vacancy(facility="KwaMagwa", **base))
    core.upsert(db, core.Vacancy(facility="KwaMagwaza Hospital", **base))
    res = core.reclassify_active(db)
    rows = dict(db.execute("select facility, vacancy_status from vacancies").fetchall())
    assert rows == {"KwaMagwa": "duplicate", "KwaMagwaza Hospital": "active"} and res["duplicates"]


DPSA_LIMPOPO = """
PROVINCIAL ADMINISTRATION: LIMPOPO
DEPARTMENT OF HEALTH
CLOSING DATE : 21 December 2026
OTHER POSTS
POST 44/638 : DENTAL ASSISTANT GRADE 1 (X4 POSTS)
SALARY : R225 777 per annum
CENTRE : Malamulele Hospital (1 Post)
412
Elim Hospital (1 Post)
Mankweng Hospital (1 Post)
Philadelphia Hospital (1 Post)
REQUIREMENTS : Registration with the HPCSA as Dental Assistant.
"""


def test_dpsa_section_heading_decides_province_and_facilities_are_clean():
    from observatory.adapters import parse_post_blocks, section_province
    assert section_province(DPSA_LIMPOPO) == "Limpopo"
    assert section_province("PROVINCIAL ADMINISTRATION: KWAZULU-NATAL") == "KwaZulu-Natal"
    v = parse_post_blocks(DPSA_LIMPOPO, employer="Limpopo Provincial Government", province="Limpopo",
                          source_id="dpsa_psvc", source_url="https://dpsa/44/bb.pdf", circular="DPSA 44/2026")[0]
    assert v.facility == "Malamulele Hospital, Elim Hospital, Mankweng Hospital, Philadelphia Hospital", v.facility
    assert v.number_of_posts == 4 and "412" not in v.facility
    assert "province_mismatch_check" not in v.review_flags
    # A section wrongly labelled Mpumalanga: the Limpopo hospitals trigger a blocking province check
    w = parse_post_blocks(DPSA_LIMPOPO, employer="x", province="Mpumalanga", source_id="dpsa_psvc",
                          source_url="u", circular="DPSA 44/2026")[0]
    assert "province_mismatch_check" in w.review_flags and not core.publishable(w.review_flags)


def _cross_source_setup(portal_closing):
    db = setup_db()
    core.upsert(db, core.Vacancy(job_title="Dental Assistant Grade 1", employer="Limpopo Provincial Government", province="Limpopo",
                                 source_id="dpsa_psvc", source_url="https://dpsa/44/bb.pdf", official_source_ref="DPSA 44/2026 post 44/638",
                                 facility="Malamulele Hospital, Elim Hospital, Mankweng Hospital, Philadelphia Hospital",
                                 number_of_posts=4, closing_date="2099-12-21", professional_category="dental_assistant"))
    for i, h in enumerate(["Mankweng Hospital", "Philadelphia Hospital", "Malamulele Hospital", "Elim Hospital"]):
        core.upsert(db, core.Vacancy(job_title="Dental Assistant Grade 1", employer="Limpopo Department of Health", province="Limpopo",
                                     source_id="lp_health", source_url=f"https://erecruitment.limpopo.gov.za/job.php?id={i}",
                                     reference_number=f"81/53/{h}", facility=h, number_of_posts=1,
                                     closing_date=portal_closing, professional_category="dental_assistant"))
    return db


def test_circular_advert_covered_by_portal_listings_is_a_duplicate():
    db = _cross_source_setup("2099-12-21")
    res = core.reclassify_active(db)
    st = dict(db.execute("select source_id, vacancy_status from vacancies where source_id='dpsa_psvc'").fetchall())
    assert st["dpsa_psvc"] == "duplicate" and res["cross_source"]
    assert db.execute("select count(*) from vacancies where vacancy_status='active'").fetchone()[0] == 4


def test_cross_source_closing_date_conflict_is_withheld():
    db = _cross_source_setup("2099-12-18")
    core.reclassify_active(db)
    rows = db.execute("select publication_status, review_flags from vacancies").fetchall()
    assert all(r[0] == "withheld" and "conflicting_closing_date" in r[1] for r in rows)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
