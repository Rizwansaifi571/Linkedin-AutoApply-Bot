'''
Author:   Mohd Rizwan
License:  MIT License  (https://opensource.org/license/mit)
GitHub:   https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

The LinkedIn search built from the settings (modules/job_search.py), and that no setting on
the panel is silently ignored. The codes were read from LinkedIn's own filter panel.
'''

import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import config_schema
from modules import job_search

ROOT = Path(__file__).parent.parent
ENTRY, FULL_TIME, INTERN, REMOTE = "276001", "272015", "275001", "272001"


def params(term="Python", **options):
    return {key: value[0] for key, value in parse_qs(urlsplit(job_search.search_url(term, options)).query).items()}


def test_experience_job_type_and_workplace_share_one_parameter():
    url = params(experience_level=["Entry level", "Senior"], job_type=["Full-time"], on_site=["Remote"])
    assert url["f_SAL"] == "f_SA_id_227001:276001,277001$f_SA_id_226001:272015$f_SA_id_225001:272001"
    assert not {"f_E", "f_JT", "f_WT"} & set(url)      # LinkedIn ignores these now


def test_every_choice_on_the_panel_has_a_code():
    page = (ROOT / "templates/control_panel.html").read_text(encoding="utf-8")
    block = re.search(r"var CHOICES = \{(.*?)\};", page, re.S).group(1)
    for key, values in re.findall(r"(\w+): \[(.*?)\]", block):
        for value in re.findall(r"'(.*?)'", values):
            assert value in job_search.FACETS[key][1], (key, value)
    assert len(re.findall(r"(\w+): \[", block)) == 3


def test_old_saved_experience_names_still_work():
    assert params(experience_level=["Associate", "Entry level"])["f_SAL"] == f"{job_search.EXPERIENCE}:{ENTRY}"
    assert params(experience_level=["Mid-Senior level"])["f_SAL"].endswith("277001")


@pytest.mark.parametrize("options, expected", [
    ({"experience_level": ["Internship"]}, f"f_SA_id_226001:{INTERN}"),
    ({"experience_level": ["Internship", "Entry level"], "job_type": ["Full-time"]}, f"f_SA_id_227001:{ENTRY}$f_SA_id_226001:{FULL_TIME},{INTERN}"),
    # Asking for internships as well must not leave ONLY internships.
    ({"experience_level": ["Internship", "Entry level"]}, f"f_SA_id_227001:{ENTRY}"),
])
def test_internship_moved_from_experience_to_employment_type(options, expected):
    assert params(**options)["f_SAL"] == expected


def test_switches_date_and_sort():
    url = params(easy_apply_only=True, under_10_applicants=True, in_your_network=True, verified_jobs_only=True, date_posted="Past 24 hours", sort_by="Most recent")
    assert {k: url[k] for k in ("f_AL", "f_EA", "f_JIYN", "f_VJ", "f_TPR", "sortBy")} == \
        {"f_AL": "true", "f_EA": "true", "f_JIYN": "true", "f_VJ": "true", "f_TPR": "r86400", "sortBy": "DD"}
    assert set(params(date_posted="Any time", sort_by="")) == {"keywords"}


@pytest.mark.parametrize("place, words, geo", [
    ("India", "Python", "102713980"), (" united states ", "Python", "103644278"),
    ("Bengaluru, Karnataka, India", "Python in Bengaluru, Karnataka, India", None),     # location= is ignored
    ("", "Python", None),
])
def test_location(place, words, geo):
    url = params(search_location=place)
    assert url["keywords"] == words and url.get("geoId") == geo and "location" not in url


def test_companies_and_industries_go_into_the_search_text():
    assert params(companies=["Infosys", "Accenture"])["keywords"] == "Python at Infosys or Accenture"
    assert params(industry=["healthcare"], search_location="Pune")["keywords"] == "Python in healthcare industry in Pune"


def test_pasted_filters_win_one_filter_at_a_time():
    options = {"linkedin_filter_query": f"https://www.linkedin.com/jobs/search-results/?keywords=X&currentJobId=1&f_TPR=r86400&f_SAL=f_SA_id_226001:{INTERN}",
               "date_posted": "Past week", "job_type": ["Full-time"], "on_site": ["Remote"], "easy_apply_only": True}
    url = params(**options)
    assert url == {"keywords": "Python", "f_TPR": "r86400", "f_AL": "true", "f_SAL": f"f_SA_id_226001:{INTERN}$f_SA_id_225001:{REMOTE}"}
    assert job_search.replaced_by_pasted(options) == ["date_posted", "job_type"]
    assert job_search.describe(options) == ["Past 24 hours", "Internship", "Remote", "Easy Apply"]


def test_filters_pasted_from_an_old_url_are_translated():
    assert params(linkedin_filter_query="?f_E=2,3&f_JT=F&f_WT=2")["f_SAL"] == \
        "f_SA_id_227001:276001$f_SA_id_226001:272015$f_SA_id_225001:272001"


@pytest.mark.parametrize("remove, on_site, left", [
    (["f_WT=2"], ["On-site", "Remote", "Hybrid"], "f_SA_id_225001:296001,1621001"),
    (["f_wt", "keywords"], ["Remote"], None), (["f_WT=2"], ["Remote"], None), (["f_SAL"], ["Remote"], None), ([""], ["Remote"], "f_SA_id_225001:272001"),
])
def test_remove_url_filters(remove, on_site, left):
    url = params(remove_url_filters=remove, on_site=on_site, easy_apply_only=True)
    assert url.get("f_SAL") == left and url["f_AL"] == "true" and url["keywords"] == "Python"


def test_remove_other_filters_by_name():
    assert "f_TPR" not in params(date_posted="Past week", remove_url_filters=["F_TPR"])


def test_describe_shows_filters_it_does_not_know():
    assert job_search.describe({"linkedin_filter_query": "f_C=157240&f_TPR=r3600"}) == ["f_C=157240", "f_TPR=r3600"]


def test_company_wanted():
    assert job_search.company_wanted("Anything", [])
    assert job_search.company_wanted("Capgemini Engineering", ["capgemini"])
    assert not job_search.company_wanted("Metalworks", ["Meta"])


def test_every_setting_on_the_panel_is_used_by_the_tool():
    '''A setting that nothing reads looks like it works and does not.'''
    files = [ROOT / "runAiBot.py", ROOT / "runOutreach.py", ROOT / "app.py", *(ROOT / "modules").rglob("*.py")]
    source = "\n".join(f.read_text(encoding="utf-8") for f in files if f.name != "validator.py")
    unused = [f["key"] for f in config_schema.iter_fields() if not re.search(rf"\b{f['key']}\b", source)]
    assert unused == []
