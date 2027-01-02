"""Source adapters. Each adapter yields Vacancy objects (oral health posts only) and returns a scan summary.

Adapters map 1:1 to `adapter:` values in config/sources.yaml. Adding a new source = add a register
entry and (if its structure is new) one function here.
"""
from __future__ import annotations

import csv
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .core import ROOT, PROVINCES, TAXONOMY, Vacancy, classify, smart_title, employment_type, location_class, parse_date, \
    parse_posts, parse_salary, parse_time
from .fetch import archive, get, pdf_text, post_form

FIELD_LABELS = ["SALARY", "CENTRE", "REQUIREMENTS", "DUTIES", "ENQUIRIES", "APPLICATIONS", "FOR ATTENTION",
                "CLOSING DATE", "NOTE", "NOTES", "REF NO", "REFERENCE NO"]

PROVINCE_WORDS = {
    "Gauteng": ["gauteng", "johannesburg", "tshwane", "pretoria", "ekurhuleni", "sedibeng", "west rand", "soweto",
                "tembisa", "kalafong", "steve biko", "chris hani baragwanath", "charlotte maxeke", "helen joseph", "george mukhari"],
    "Western Cape": ["western cape", "cape town", "overberg", "karoo", "winelands", "west coast", "garden route",
                     "tygerberg", "mitchells plain", "mitchell's plain", "groote schuur", "worcester", "paarl"],
    "KwaZulu-Natal": ["kwazulu", "kzn", "durban", "ethekwini", "pietermaritzburg", "umgungundlovu", "umzinyathi",
                      "ngwelezana", "ugu", "ilembe", "zululand", "amajuba", "uthukela", "king cetshwayo", "harry gwala"],
    "Eastern Cape": ["eastern cape", "gqeberha", "port elizabeth", "east london", "mthatha", "buffalo city",
                     "nelson mandela bay", "or tambo", "amathole", "chris hani district", "sarah baartman", "joe gqabi"],
    "Free State": ["free state", "bloemfontein", "mangaung", "welkom", "lejweleputswa", "thabo mofutsanyana", "fezile dabi", "xhariep"],
    "Limpopo": ["limpopo", "polokwane", "mankweng", "thohoyandou", "vhembe", "capricorn", "malamulele", "tzaneen",
                "letaba", "sekhukhune", "waterberg", "mopani", "seshego", "giyani", "lebowakgomo", "elim hospital",
                "philadelphia hospital", "dennilton", "mokopane", "siloam"],
    "Mpumalanga": ["mpumalanga", "mbombela", "nelspruit", "witbank", "emalahleni", "ehlanzeni", "gert sibande",
                   "nkangala", "rob ferreira", "themba hospital", "middelburg", "ermelo", "piet retief", "barberton"],
    "North West": ["north west", "mahikeng", "mafikeng", "rustenburg", "klerksdorp", "bojanala", "dr kenneth kaunda",
                   "ngaka modiri molema", "dr ruth segomotsi mompati", "potchefstroom", "brits"],
    "Northern Cape": ["northern cape", "kimberley", "upington", "frances baard", "namakwa", "pixley ka seme",
                      "zf mgcawu", "john taolo gaetsewe", "kuruman", "springbok", "de aar"],
}


def guess_province(text: str, default: str | None = "National") -> str | None:
    """Province named in free text (facility, district, town). Whole-word matches only."""
    t = (text or "").lower()
    for prov, words in PROVINCE_WORDS.items():
        if any(re.search(r"\b" + re.escape(w) + r"\b", t) for w in words):
            return prov
    return default


_SECTION_RX = re.compile(r"PROVINCIAL\s+ADMINISTRATION\s*:\s*(EASTERN\s+CAPE|FREE\s+STATE|GAUTENG|KWAZULU[\s-]*NATAL|"
                         r"LIMPOPO|MPUMALANGA|NORTH\s+WEST|NORTHERN\s+CAPE|WESTERN\s+CAPE)", re.I)


def section_province(text: str) -> str | None:
    """Province stated in a DPSA circular section heading ('PROVINCIAL ADMINISTRATION: LIMPOPO').
    The heading inside the PDF is more reliable than the link label on the DPSA page."""
    m = _SECTION_RX.search(text or "")
    if not m:
        return None
    key = re.sub(r"[\s-]+", " ", m.group(1).lower())
    return {"kwazulu natal": "KwaZulu-Natal"}.get(key, key.title())


def _split_facilities(centre: str) -> tuple[str, int | None]:
    """'Malamulele Hospital (1 Post) Elim Hospital (1 Post) ...' -> ('Malamulele Hospital, Elim Hospital, ...', 2).
    Returns (facility text, total posts stated per facility or None)."""
    parts = re.findall(r"([A-Z][^()]*?)\s*\((\d{1,3})\s*posts?\)", centre or "", re.I)
    if len(parts) < 2:
        return (centre or "").strip(), None
    return ", ".join(p[0].strip(" ,;&-") for p in parts), sum(int(p[1]) for p in parts)


# ---------------------------------------------------------------- DPSA-style post block parser

_POST_SPLIT = re.compile(r"(?=\bPOST\s+\d{1,3}\s*/\s*\d{1,4}\s*:)")
_FIELD_RX = re.compile(r"\b(" + "|".join(re.escape(f) for f in FIELD_LABELS) + r")\s*:", re.I)


def _fields(block: str) -> dict:
    out = {}
    parts = _FIELD_RX.split(block)
    # parts = [pre, LABEL, value, LABEL, value, ...]
    for i in range(1, len(parts) - 1, 2):
        out.setdefault(parts[i].upper().strip(), " ".join(parts[i + 1].split()))
    out["_head"] = " ".join(parts[0].split())
    return out


def parse_post_blocks(text: str, *, employer: str, province: str, source_id: str, source_url: str,
                      source_document: str = "", employment_class: str = "core_government",
                      circular: str = "") -> list[Vacancy]:
    """Parse DPSA-format text (DPSA PDFs, GovPage mirrors, many provincial circulars)."""
    results = []
    chunks = _POST_SPLIT.split(text)
    header_closing = ""
    for chunk in chunks:
        if not re.match(r"\s*POST\s+\d", chunk):
            m = re.search(r"CLOSING DATE\s*:\s*([^\n]{0,80})", chunk, re.I)
            if m:
                header_closing = m.group(1)
            continue
        chunk = re.sub(r"\n\s*\d{1,4}\s*(?=\n)", "", chunk)      # page numbers left in the PDF text layer
        f = _fields(chunk[:6000])
        head = f["_head"]
        m = re.match(r"POST\s+(\d{1,3}\s*/\s*\d{1,4})\s*:\s*(.*)", head)
        if not m:
            continue
        post_no, rest = m.group(1).replace(" ", ""), m.group(2)
        ref = f.get("REF NO") or f.get("REFERENCE NO") or ""
        ref = ref.split(" ")[0].strip(" ,;()") if ref else ""
        title = re.split(r"\s{2,}|(?<=[A-Z0-9\)])\s+(?=[A-Z][a-z])", rest, maxsplit=1)[0].strip()
        context = f"{rest} {f.get('CENTRE', '')}"
        cat, flags, acad, mgmt = classify(title, context)
        if not cat:
            continue
        closing_raw = f.get("CLOSING DATE") or header_closing
        sal = f.get("SALARY", "")
        smin, smax, basis = parse_salary(sal)
        req = f.get("REQUIREMENTS", "")
        centre, facility_posts = _split_facilities(f.get("CENTRE", ""))
        posts = parse_posts(title + " " + rest) or facility_posts
        prov = province if province != "National" else guess_province(centre + " " + rest)
        named = guess_province(centre + " " + rest, None)
        if named and prov != "National" and named != prov:
            flags = flags + ["province_mismatch_check"]   # e.g. Limpopo hospitals in a section labelled Mpumalanga
        v = Vacancy(
            job_title=smart_title(re.sub(r"\s*\(?x\s?\d+\s*posts?\)?", "", title, flags=re.I).strip()),
            employer=employer, province=prov, source_id=source_id, source_url=source_url,
            facility=centre[:200], directorate=rest[len(title):].strip()[:200],
            district=_district(rest + " " + centre), location_classification=location_class(sal + " " + centre + " " + rest),
            reference_number=ref, official_source_ref=f"{circular} post {post_no}".strip(),
            number_of_posts=posts if posts else None, posts_confirmed=bool(posts),
            employment_type=employment_type(title + " " + sal), grade=_grade(title),
            salary_min=smin, salary_max=smax, salary_basis=basis, salary_text=sal[:300],
            qualifications=req[:600], experience=_experience(req), registration=_registration(req),
            closing_date=parse_date(closing_raw), closing_time=parse_time(closing_raw),
            application_method=_app_method(f.get("APPLICATIONS", "")), application_link=_first_url(f.get("APPLICATIONS", "")),
            enquiries=f.get("ENQUIRIES", "")[:200], source_document=source_document,
            employment_class=employment_class, professional_category=cat, is_academic=acad, is_management=mgmt,
            raw_text=chunk[:4000], review_flags=flags)
        results.append(v)
    return results


def _grade(t):
    m = re.search(r"grade\s*\d(\s*(-|to)\s*\d)?", t, re.I)
    return m.group(0).title() if m else ""


def _district(t):
    m = re.search(r"([A-Z][A-Za-z\s-]{2,40}?)\s+(Health\s+)?District", t)
    return (m.group(1).strip() + " District") if m else ""


def _experience(req):
    m = re.search(r"(Experience\s*:.*?)(Inherent|Competenc|Knowledge|$)", req, re.I)
    return m.group(1)[:300] if m else ""


def _registration(req):
    m = re.search(r"(registration with (the )?(HPCSA|Health Professions Council|SADTC|South African Dental Technicians Council)[^.]*)", req, re.I)
    return m.group(1)[:200] if m else ""


def _app_method(t):
    t = t.lower()
    if "online" in t or "e-recruit" in t or "http" in t:
        return "Online"
    if "@" in t:
        return "Email"
    if "hand deliver" in t or "post to" in t or "private bag" in t:
        return "Hand delivery / post"
    return ""


def _first_url(t):
    m = re.search(r"https?://[^\s,;)]+", t or "")
    return m.group(0).rstrip(".") if m else ""


# ---------------------------------------------------------------- Adapters

def dpsa_circular(src, log):
    """Latest DPSA Public Service Vacancy Circular: Health + all provincial administration sections."""
    soup = BeautifulSoup(get(src["url"]), "lxml")
    links = [a for a in soup.select("a[href]") if re.search(r"circular-\d+-of-\d{4}", a["href"])]
    if not links:
        raise RuntimeError("No circular links found on DPSA index - layout may have changed")
    latest = urljoin(src["url"], links[0]["href"])
    circ = re.search(r"circular-(\d+)-of-(\d{4})", latest)
    circ_label = f"DPSA {circ.group(1)}/{circ.group(2)}"
    page = BeautifulSoup(get(latest), "lxml")
    posted = parse_date((page.find(string=re.compile("Posting Date")) or ""))
    out = []
    for a in page.select("a[href$='.pdf']"):
        name = a.get_text(" ", strip=True)
        if "full document" in name.lower():
            continue
        prov = name if name in PROVINCES else ("KwaZulu-Natal" if "kwazulu" in name.lower() else None)
        national = prov is None
        # Scan every national section: Health, Defence (SAMHS), Correctional Services, Higher Education, etc.
        url = urljoin(latest, a["href"])
        data = get(url, binary=True)
        doc = archive(data, src["id"], f"{circ.group(1)}_{name.replace(' ', '_')}.pdf",
                      scope="National" if national else "Provincial")
        text, method = pdf_text(data)
        log["items_seen"] += 1
        heading = section_province(text)
        if heading and heading != prov:
            log.setdefault("notes", []).append(f"section '{name}' ({url.rsplit('/', 1)[-1]}) heading says {heading}")
            prov, national = heading, False
        employer = (f"National Department: {name}" if national else f"{prov} Provincial Government")
        hits = parse_post_blocks(text, employer=employer, province="National" if national else prov,
                                 source_id=src["id"], source_url=url, source_document=str(doc.name),
                                 circular=circ_label)
        for v in hits:
            v.publication_date = posted
            if method == "ocr":
                v.review_flags.append("ocr_extracted_check_text")
        out.extend(hits)
    return out


_OH_FACILITY = re.compile(r"\b(oral health|dental|dentistry|maxillo-?\s?facial|odontolog\w*)\b", re.I)


def _generic_title(title: str) -> bool:
    """True for management / administrative / academic / clinical titles that are oral health posts only when
    the directorate says so (e.g. 'Administration Clerk', directorate 'Oral Health')."""
    ct = TAXONOMY["context_titles"]
    return any(re.search(p, title, re.I) for k in ("admin_patterns", "management_patterns", "academic_patterns",
                                                    "clinical_patterns") for p in ct[k])


def _gauteng_rows(src):
    """Yield (title, department, institution, package, closing, detail_url) from the all-jobs grid and from
    each department grid in extra_urls (e.g. DepartmentJobs.aspx?dept=6, Department of Health).
    The two grids have different columns; the same advert is only returned once."""
    seen = set()
    for page in [src["url"]] + list(src.get("extra_urls") or []):
        soup = BeautifulSoup(get(page), "lxml")
        dept_page = "DepartmentJobs" in page
        heading = soup.find(string=re.compile(r"Available Jobs At", re.I))
        dept_name = re.sub(r"(?i).*available jobs at\s*", "", heading).strip() if heading else ""
        for tr in soup.select("table tbody tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
            a = tr.find("a", href=True)
            if not a:
                continue
            url = urljoin(page, a["href"])
            if dept_page and len(cells) >= 4:      # Position | Location | Package | Closing | Action
                title, inst, pkg, close = cells[:4]
                dept = re.sub(r"(?i)^department of\s*", "Department of ", dept_name) or "Department of Health"
            elif len(cells) >= 5:                   # Position | Department | Institution | Package | Closing
                title, dept, inst, pkg, close = cells[:5]
            else:
                continue
            if url in seen:
                continue
            seen.add(url)
            yield title, dept, inst, pkg, close, url


def gauteng_jobcentre(src, log):
    out = []
    for title, dept, inst, pkg, close, url in _gauteng_rows(src):
        log["items_seen"] += 1
        cat, flags, acad, mgmt = classify(title, inst)
        if not cat and not _generic_title(title):
            continue
        d = BeautifulSoup(get(url), "lxml")
        for s in d(["script", "style"]):
            s.decompose()
        t = " ".join(d.get_text(" ").split())

        def lab(a_, b_):
            m = re.search(re.escape(a_) + r"\s*:\s*(.*?)\s*" + re.escape(b_) + r"\s*:", t)
            return m.group(1).strip() if m else ""
        ref = lab("Reference Number", "Directorate")
        directorate = lab("Directorate", "Number of Posts")
        posts = parse_posts(lab("Number of Posts", "Package"))
        req = lab("Requirements", "Duties")
        notes = t[t.find("Notes"):t.find("Notes") + 3000] if "Notes" in t else ""
        if not cat or "category_inferred_from_context" in flags:
            # Generic management / administrative / clinical title: decide from the directorate too
            cat, flags, acad, mgmt = classify(title, directorate + " " + inst)
            if not cat:
                continue
        if "category_inferred_from_context" in flags and _OH_FACILITY.search(inst):
            # Generic title (e.g. Head Clinical Unit, Lecturer) at a named oral health facility: the facility
            # itself establishes the post as oral health. Published, but kept visible for review.
            flags = [f for f in flags if f != "category_inferred_from_context"] + ["category_from_oral_health_facility"]
        smin, smax, basis = parse_salary(pkg)
        out.append(Vacancy(
            job_title=smart_title(title),
            employer=f"Gauteng {dept}", province="Gauteng", source_id=src["id"], source_url=url,
            facility=inst.title() if inst.isupper() else inst, directorate=directorate,
            district=inst.title() if "district" in inst.lower() else "",
            location_classification=location_class(inst + " " + directorate),
            reference_number=ref, number_of_posts=posts, posts_confirmed=posts is not None,
            employment_type=employment_type(title + " " + pkg), grade=_grade(title),
            salary_min=smin, salary_max=smax, salary_basis=basis, salary_text=pkg,
            qualifications=req[:600], experience=_experience(req), registration=_registration(req),
            closing_date=parse_date(close), application_method="Online",
            application_link="https://jobs.gauteng.gov.za", enquiries=lab("Enquiries", "Requirements")[:200],
            employment_class=src["employment_class"], professional_category=cat, is_academic=acad,
            is_management=mgmt, raw_text=(t[:2500] + " " + notes[:1500]), review_flags=flags))
    return out


_KZN_FACILITY = re.compile(r"\s((?:(?!Oral\b|Health\b|School\b|Dental\b)(?:[A-Z]|[a-z]{1,2}[A-Z])[\w'-]*\s){1,3}(?:Health District Office|District Office|Regional Hospital|"
                           r"Provincial Hospital|Hospital|CHC|Community Health Centre|Clinic|Gateway Clinic))\s*$")


def _kzn_oral_post(desc: str) -> tuple[str, str]:
    """KZN index rows list several posts in one description, e.g.
    'KH04/2026 Dentist (grade 1 and 2) Chief Diagnostic radiographer (grade 1 and 2) ... KwaMagwa'.
    Return (oral health post title, facility) so the listing shows only the oral health post."""
    body = re.sub(r"^[A-Z]{1,8}\s?\d+[./]\d{4}\s*", "", desc).strip()   # drop circular number
    facility = ""
    m = _KZN_FACILITY.search(body)
    if m:
        facility, body = m.group(1).strip(), body[:m.start()].strip()
    else:
        tail = re.search(r"\)\s*([A-Z][A-Za-z' -]{2,60})$", body)      # facility after the last post
        if tail:
            facility, body = tail.group(1).strip(), body[:tail.start() + 1].strip()
    segments = re.split(r"(?<=\))\s+(?=[A-Z])", body)
    title = next((seg for seg in segments if classify(seg, facility)[0]), body)
    title = smart_title(title.strip(" -"))
    return title[:1].upper() + title[1:], facility


def kzn_index(src, log):
    soup = BeautifulSoup(get(src["url"]), "lxml")
    out = []
    for tr in soup.select("table tr"):
        text = " ".join(tr.get_text(" ").split())
        log["items_seen"] += 1
        if not re.search(r"\b(dental|dentist|dentists|dentistry|oral health|oral hygien\w*|maxillo-?\s?facial|orthodont\w*|prosthodont\w*|periodont\w*)\b", text, re.I):
            continue
        cat, *_ = classify(text, text)
        pdf = tr.find("a", href=re.compile(r"\.pdf$", re.I))
        if not cat or not pdf:
            continue
        url = urljoin(src["url"], pdf["href"])
        data = get(url, binary=True)
        doc = archive(data, src["id"], url.rsplit("/", 1)[-1])
        body, method = pdf_text(data)
        hits = parse_post_blocks(body, employer="KwaZulu-Natal Department of Health", province="KwaZulu-Natal",
                                 source_id=src["id"], source_url=url, source_document=doc.name)
        if not hits:   # KZN facility circulars are not always in DPSA format -> manual review lead
            desc = re.sub(r"\s+\d{2}/\d{2}/\d{4}.*$", "", text)
            title, facility = _kzn_oral_post(desc)
            c, fl, a_, m_ = classify(title, facility)
            if not c:
                continue
            hits = [Vacancy(job_title=title[:150], employer="KwaZulu-Natal Department of Health",
                            province="KwaZulu-Natal", source_id=src["id"], source_url=url, facility=facility,
                            closing_date=parse_date(text), professional_category=c or "dentist",
                            source_document=doc.name, raw_text=body[:4000],
                            review_flags=["manual_extraction_required"] + fl)]
        out.extend(hits)
    return out


def html_title_table(src, log):
    """Generic: table/list of post titles linking to PDF adverts (e.g. National Department of Health)."""
    soup = BeautifulSoup(get(src["url"]), "lxml")
    out = []
    for a in soup.select("a[href$='.pdf']"):
        title = a.get_text(" ", strip=True)
        log["items_seen"] += 1
        cat, flags, acad, mgmt = classify(title)
        if not cat:
            continue
        row = a.find_parent("tr")
        ctx = " ".join(row.get_text(" ").split()) if row else title
        url = urljoin(src["url"], a["href"])
        data = get(url, binary=True)
        doc = archive(data, src["id"], url.rsplit("/", 1)[-1], scope="National")
        body, _ = pdf_text(data)
        hits = parse_post_blocks(body, employer=src["institution"], province=src["province"],
                                 source_id=src["id"], source_url=url, source_document=doc.name)
        out.extend(hits or [Vacancy(job_title=title, employer=src["institution"], province=src["province"],
                                    source_id=src["id"], source_url=url, closing_date=parse_date(ctx),
                                    professional_category=cat, raw_text=body[:4000], source_document=doc.name,
                                    review_flags=["manual_extraction_required"] + flags)])
    return out


def pdf_listing(src, log):
    """Listing page of downloadable PDF circulars (e.g. Eastern Cape jDownloads). Parses each new PDF."""
    soup = BeautifulSoup(get(src["url"]), "lxml")
    out = []
    seen = set()
    for a in soup.select("a[href]"):
        href = urljoin(src["url"], a["href"])
        if href in seen or not re.search(r"\.pdf$|/send/|download", href, re.I):
            continue
        seen.add(href)
        log["items_seen"] += 1
        if len(seen) > 25:
            break
        try:
            data = get(href, binary=True)
        except Exception:
            continue
        if not data[:5] == b"%PDF-":
            continue
        doc = archive(data, src["id"], re.sub(r"\W+", "_", a.get_text(strip=True))[:60] + ".pdf")
        body, _ = pdf_text(data)
        out.extend(parse_post_blocks(body, employer=src["institution"], province=src["province"],
                                     source_id=src["id"], source_url=href, source_document=doc.name))
    return out


def govpage(src, log):
    """Discovery only. Records are marked secondary_aggregator and withheld until matched to an official source."""
    out = []
    for tag in src.get("tags", []):
        soup = BeautifulSoup(get(urljoin(src["url"], f"/vacancies/t/{tag}")), "lxml")
        arts = []
        for a in soup.select("a[href]"):
            h = a["href"]
            if re.fullmatch(r"/vacancies/[a-z0-9-]+", h) and h not in ("/vacancies/archive",) and h not in arts:
                arts.append(h)
        for h in arts[:8]:
            url = urljoin(src["url"], h)
            page = BeautifulSoup(get(url), "lxml")
            for s in page(["script", "style"]):
                s.decompose()
            text = page.get_text("\n")
            log["items_seen"] += 1
            prov = guess_province(tag.replace("-", " "), "National")
            employer = page.title.get_text(strip=True).split(" Vacancies")[0][:100] if page.title else "Unknown"
            circ = re.search(r"circular[- ](?:no[- ])?(\d+)[- ]of[- ](\d{4})", h)
            label = (f"DPSA {circ.group(1)}/{circ.group(2)}" if "dpsa" in h and circ else
                     f"Departmental circular {circ.group(1)}/{circ.group(2)}" if circ else "")
            out.extend(parse_post_blocks(text, employer=employer, province=prov, source_id=src["id"],
                                         source_url=url, employment_class="secondary_aggregator", circular=label))
    return out


def keyword_page(src, log):
    """Sources without a dedicated adapter: scan the page for oral-health keywords and raise *leads*
    for manual verification. Leads are never published automatically."""
    if src["url"].startswith("REPLACE"):
        raise RuntimeError("Official URL not yet verified - manual check required")
    soup = BeautifulSoup(get(src["url"]), "lxml")
    out = []
    for a in soup.select("a[href]"):
        title = a.get_text(" ", strip=True)
        log["items_seen"] += 1
        cat, flags, acad, mgmt = classify(title)
        if cat and len(title) < 200:
            out.append(Vacancy(job_title=title, employer=src["institution"], province=src["province"],
                               source_id=src["id"], source_url=urljoin(src["url"], a["href"]),
                               employment_class=src["employment_class"], professional_category=cat,
                               is_academic=acad, is_management=mgmt,
                               review_flags=["lead_only_manual_extraction_required"] + flags))
    return out


def mpu_ehr(src, log):
    """Mpumalanga Department of Health e-recruitment advert grid (ASP.NET GridView: post number,
    post station, post name, closing date). Detail pages are postbacks, so requirements are not
    extracted: every post is flagged for manual completion from the official advert."""
    soup = BeautifulSoup(get(src["url"]), "lxml")
    out = []
    for tr in soup.select("table#GridView1 tr"):
        cells = [" ".join(td.get_text(" ").split()) for td in tr.find_all("td")]
        if len(cells) < 5:
            continue
        log["items_seen"] += 1
        _, ref, station, title, close = cells[:5]
        cat, flags, acad, mgmt = classify(title, station)
        if not cat:
            continue
        district = ""
        m = re.search(r"(Ehlanzeni|Gert Sibande|Nkangala)", station, re.I)
        if m:
            district = m.group(1).title() + " District"
        out.append(Vacancy(
            job_title=smart_title(title), employer="Mpumalanga Department of Health", province="Mpumalanga",
            source_id=src["id"], source_url=src["url"], facility=station, district=district,
            location_classification=location_class(station), reference_number=f"{' '.join(ref.split())} ({district or station})",
            employment_type=employment_type(title), grade=_grade(title), closing_date=parse_date(close),
            application_method="Online (Mpumalanga DoH e-recruitment)", application_link=src["url"],
            employment_class=src["employment_class"], professional_category=cat, is_academic=acad,
            is_management=mgmt, raw_text=f"{ref} | {station} | {title} | {close}",
            review_flags=["requirements_not_extracted_check_official_advert"]
                         + (["internship_or_training_contract"] if "intern" in ref.lower() else []) + flags))
    return out


ORAL_SEARCH_TERMS = ["dental", "oral", "hygien", "maxillo", "orthodont", "prosthodont", "periodont"]


def limpopo_erecruit(src, log):
    """Limpopo Provincial Government eRecruitment (LDOH). Uses the portal's own keyword search per oral
    health term instead of paging through ~75 pages; each job card gives title, posts, location,
    salary, reference and closing date."""
    out, seen = [], set()
    for kw in ORAL_SEARCH_TERMS:
        soup = BeautifulSoup(get(f"{src['url']}&q={kw}"), "lxml")
        for card in soup.select(".job-card"):
            a = card.select_one("a[href*='job.php']")
            title_el = card.select_one(".job-title")
            if not a or not title_el:
                continue
            url = urljoin(src["url"], a["href"])
            if url in seen:
                continue
            seen.add(url)
            log["items_seen"] += 1
            title = " ".join(title_el.get_text(" ").split())
            text = " ".join(card.get_text(" ").split())
            cat, flags, acad, mgmt = classify(title, text)
            if not cat:
                continue

            def lab(name):
                for row in card.select(".job-info-row"):
                    st = row.find("strong")
                    if st and st.get_text(strip=True).rstrip(":").lower() == name.lower():
                        return " ".join(row.get_text(" ").replace(st.get_text(), "", 1).split())
                return ""
            loc = re.search(r"Location:\s*(.+?)(?:\s+Salary Level:|$)", text)
            facility = loc.group(1).strip() if loc else ""
            posts_m = re.search(r"-\s*(\d+)\s+(\w+)\s+position", text)
            posts = int(posts_m.group(1)) if posts_m else None
            pkg = lab("Salary")
            smin, smax, basis = parse_salary(pkg)
            out.append(Vacancy(
                job_title=smart_title(title), employer="Limpopo Department of Health", province="Limpopo",
                source_id=src["id"], source_url=url, facility=facility,
                location_classification=location_class(facility), reference_number=lab("Reference No"),
                number_of_posts=posts, posts_confirmed=posts is not None,
                employment_type=(posts_m.group(2).lower() if posts_m else employment_type(title)),
                grade=_grade(title), salary_min=smin, salary_max=smax, salary_basis=basis, salary_text=pkg,
                closing_date=parse_date(lab("Closing Date")), application_method="Online (Limpopo eRecruitment)",
                application_link=url, employment_class=src["employment_class"], professional_category=cat,
                is_academic=acad, is_management=mgmt, raw_text=text[:2500],
                review_flags=["requirements_not_extracted_check_official_advert"] + flags))
    return out


def ec_erecruit(src, log):
    """Eastern Cape Provincial eRecruitment (all departments). ASP.NET GridView 'gvAllJobs', 10 per page,
    paged by postback. Walks every page (bounded) and keeps oral health posts."""
    html = get(src["url"])
    out, page, max_pages = [], 1, src.get("max_pages", 80)
    while True:
        soup = BeautifulSoup(html, "lxml")
        for tr in soup.select("#gvAllJobs tr"):
            def sp(suffix):
                el = tr.select_one(f"[id$='{suffix}']")
                return " ".join(el.get_text(" ").split()) if el else ""
            title = sp("lblJobTitle")
            if not title:
                continue
            log["items_seen"] += 1
            dept, city, desc = sp("lblDepartment"), sp("lblCity"), sp("lblDescription")
            cat, flags, acad, mgmt = classify(title, f"{dept} {city}")
            if not cat:
                continue
            pkg = " ".join(x for x in (sp("lblPackage"), ("Level " + sp("Label4")) if sp("Label4") else "") if x)
            smin, smax, basis = parse_salary(pkg)
            posts_m = re.search(r"\((\d+)\s*POSTS?\)", title, re.I)
            out.append(Vacancy(
                job_title=smart_title(re.sub(r"\s*\(\d+\s*POSTS?\)", "", title, flags=re.I)),
                employer=f"Eastern Cape Department of {dept}" if dept and not dept.lower().startswith("office") else (dept or "Eastern Cape Provincial Government"),
                province="Eastern Cape", source_id=src["id"], source_url=src["url"], facility=city,
                district=city if "district" in city.lower() else "", location_classification=location_class(city),
                number_of_posts=int(posts_m.group(1)) if posts_m else None, posts_confirmed=bool(posts_m),
                employment_type=employment_type(title + " " + desc), grade=_grade(title + " " + pkg),
                salary_min=smin, salary_max=smax, salary_basis=basis, salary_text=pkg,
                qualifications=desc[:600], experience=_experience(desc), registration=_registration(desc),
                publication_date=parse_date(sp("lblPostDate")), closing_date=parse_date(sp("lblClosingDate")),
                application_method="Online (EC Provincial eRecruitment)", application_link=src["url"],
                employment_class=src["employment_class"], professional_category=cat, is_academic=acad,
                is_management=mgmt, raw_text=f"{title} | {dept} | {city} | {pkg} | {desc}"[:2500],
                review_flags=["reference_number_not_on_listing"] + flags))
        nums = [int(m) for m in re.findall(r"Page\$(\d+)", html)]
        if page + 1 not in nums or page >= max_pages:
            if page >= max_pages:
                log.setdefault("warnings", []).append(f"stopped at max_pages={max_pages}")
            break
        form = {i.get("name"): i.get("value", "") for i in soup.select("form input[type=hidden]") if i.get("name")}
        for sel in soup.select("form select"):
            opt = sel.select_one("option[selected]") or sel.select_one("option")
            form[sel.get("name")] = opt.get("value", "") if opt else ""
        form.update({"__EVENTTARGET": "gvAllJobs", "__EVENTARGUMENT": f"Page${page + 1}"})
        html = post_form(src["url"], form)
        page += 1
    log["pages_scanned"] = page
    return out


def manual_csv(src, log):
    p = ROOT / src["url"]
    if not p.exists():
        return []
    out = []
    with open(p, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            if not r.get("job_title"):
                continue
            log["items_seen"] += 1
            cat, flags, acad, mgmt = classify(r["job_title"], r.get("facility", ""))
            smin, smax, basis = parse_salary(r.get("salary_text", ""))
            out.append(Vacancy(
                job_title=r["job_title"], employer=r.get("employer", ""), province=r.get("province", ""),
                source_id=src["id"], source_url=r.get("source_url", ""), facility=r.get("facility", ""),
                district=r.get("district", ""), reference_number=r.get("reference_number", ""),
                number_of_posts=parse_posts(r.get("number_of_posts", "")), posts_confirmed=bool(r.get("number_of_posts")),
                employment_type=r.get("employment_type", "") or "not stated", salary_text=r.get("salary_text", ""),
                salary_min=smin, salary_max=smax, salary_basis=basis, closing_date=parse_date(r.get("closing_date", "")),
                closing_time=r.get("closing_time", ""), application_method=r.get("application_method", ""),
                application_link=r.get("application_link", ""), qualifications=r.get("qualifications", ""),
                employment_class=r.get("employment_class", "core_government"), extraction_method="manual",
                professional_category=r.get("professional_category") or cat or "", is_academic=acad,
                is_management=mgmt, review_flags=flags))
    return out


ADAPTERS = {
    "dpsa_circular": dpsa_circular, "gauteng_jobcentre": gauteng_jobcentre, "kzn_index": kzn_index,
    "html_title_table": html_title_table, "pdf_listing": pdf_listing, "govpage": govpage,
    "keyword_page": keyword_page, "manual_csv": manual_csv,
    "mpu_ehr": mpu_ehr, "limpopo_erecruit": limpopo_erecruit, "ec_erecruit": ec_erecruit,
}
