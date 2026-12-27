'''
Tests for contacting the hiring team (modules/outreach.py and its use in runAiBot.py).
No browser: the driver is a stub. The live page structure was checked on 2026-12-28.

License: MIT  (https://opensource.org/license/mit)
'''

import sys
import types

import pytest

from modules import outreach

NOTE = ("Hi {first_name}, I just applied for the {job_title} role at {company} and would love to connect. "
        "Happy to share more about my experience. Thanks, {my_name}")


def person(**extra):
    return {"name": "Jane Doe", "link": "https://www.linkedin.com/in/jane-doe/", "degree": "2nd",
            "role": "Job poster", "headline": "Recruiter", "message_url": "https://www.linkedin.com/messaging/compose/?x", **extra}


@pytest.fixture(scope="module")
def bot():
    fake_chrome = types.ModuleType("modules.open_chrome")
    fake_chrome.options = fake_chrome.driver = fake_chrome.actions = fake_chrome.wait = None
    sys.modules["modules.open_chrome"] = fake_chrome
    import runAiBot
    return runAiBot


# ------------------------------- the text ---------------------------------
@pytest.mark.parametrize("name, expected", [
    ("Jane Doe", "Jane"), ("Dr. JANE DOE", "Jane"), ("B RAHUL KUMAR", "Rahul"), ("A.K. Singh", "Singh"),
    ("\U0001d409\U0001d41a\U0001d427\U0001d41e Doe \U0001f680", "Jane"),     # bold letters + emoji
    ("\U0001f680", "there"), ("", "there"),
])
def test_first_name(name, expected):
    assert outreach.first_name_of(name) == expected


def test_note_names_the_person_role_and_company():
    note = outreach.personalise(NOTE, person(), "Data Analyst", "Acme | AI + Digital Partner", "Sam Lee", 200)
    assert note.startswith("Hi Jane, I just applied for the Data Analyst role at Acme and")
    assert note.endswith("Sam Lee") and len(note) <= 200


def test_long_titles_are_shortened_before_the_sentence_is_cut():
    title = "Senior Artificial Intelligence and Machine Learning Engineer (Remote, India) - Immediate Joiners Preferred"
    note = outreach.personalise(NOTE, person(), title, "Acme Technology Solutions and Services Private Limited", "Sam Lee", 200)
    assert len(note) <= 200 and "Senior Artificial Intelligence" in note and "{" not in note


def test_direct_message_has_no_length_limit_and_text_is_typeable():
    text = outreach.personalise("x" * 500 + " {job_title}", person(), "Dev \U0001f680", "Acme", "Sam")
    assert text.endswith("Dev") and all(ord(c) <= 0xFFFF for c in text)


# ------------------------------- the file ---------------------------------
def test_record_and_dedupe(tmp_path):
    path = str(tmp_path / "outreach_history.csv")
    assert outreach.load_outreach(path) == []
    outreach.record_outreach(path, "1", person(), outreach.INVITED_WITH_NOTE, "Hi, Jane")
    outreach.record_outreach(path, "2", person(link="b"), outreach.FAILED)
    outreach.record_outreach(path, "3", person(link="c", degree="1st"), outreach.MESSAGED)
    rows = outreach.load_outreach(path)
    assert rows[0]["Message"] == "Hi, Jane"
    assert outreach.contacted_links(rows) == {person()["link"], "c"}       # a failure may be retried
    assert outreach.invites_sent_on(rows, rows[0]["Date"][:10]) == 1        # messages don't count


# ----------------------------- who is contacted ----------------------------
class Tabs:
    '''Just enough driver to see that every opened tab is closed again.'''
    def __init__(self):
        self.window_handles, self.current_window_handle, self.switch_to = ["main"], "main", self
    def new_window(self, _kind):
        self.window_handles.append("new"); self.current_window_handle = "new"
    def window(self, handle): self.current_window_handle = handle
    def close(self): self.window_handles.remove(self.current_window_handle)
    def execute_cdp_cmd(self, *_): pass


@pytest.fixture
def reach(bot, monkeypatch, tmp_path):
    path, sent, driver = str(tmp_path / "outreach_history.csv"), [], Tabs()
    def contact_person(_driver, contact, *_args):
        sent.append(contact["name"])
        return (outreach.MESSAGED if contact["degree"] == "1st" else outreach.INVITED), "text"
    for name, value in {"driver": driver, "linkedIn_tab": "main", "outreach_file_name": path, "connect_hr": True,
                        "invite_limit_reached": False, "max_connect_requests_per_day": 10,
                        "print_lg": lambda *a, **k: None}.items():
        monkeypatch.setattr(bot, name, value, raising=False)
    monkeypatch.setattr(outreach, "contact_person", contact_person)
    def run(*contacts, applied=True, job="1"):
        bot.reach_out_to_hiring_team(job, "Dev", "Acme", list(contacts), applied)
        assert driver.window_handles == ["main"] and driver.current_window_handle == "main"
        return [row["Status"] for row in outreach.load_outreach(path)]
    run.sent, run.path = sent, path
    return run


def test_same_person_is_contacted_once(reach):
    reach(person())
    assert reach(person(), job="2") == [outreach.INVITED, outreach.ALREADY_CONTACTED]
    assert reach.sent == ["Jane Doe"]


def test_nobody_is_contacted_when_not_applied_or_switched_off(reach, bot, monkeypatch):
    assert reach(person(), applied=False) == [outreach.NOT_CONTACTED]
    monkeypatch.setattr(bot, "connect_hr", False)
    reach(person())
    assert reach.sent == []                         # recorded for the list, never contacted


def test_only_job_posters_are_contacted(reach):
    assert reach(person(role="")) == [outreach.NOT_CONTACTED]


def test_daily_limit_stops_invites_but_not_messages(reach, bot, monkeypatch):
    monkeypatch.setattr(bot, "max_connect_requests_per_day", 1)
    people = [person(link=str(i), name=str(i)) for i in range(2)] + [person(link="c", name="friend", degree="1st")]
    assert reach(*people) == [outreach.INVITED, outreach.NOT_CONTACTED, outreach.MESSAGED]


def test_linkedin_limit_stops_further_invites(reach, monkeypatch):
    def refuse(*_): reach.sent.append("try"); raise outreach.InviteLimitReached("weekly limit")
    monkeypatch.setattr(outreach, "contact_person", refuse)
    assert reach(person(link="a"), person(link="b")) == [outreach.NOT_CONTACTED] * 2
    assert reach.sent == ["try"]


def test_nothing_is_sent_when_the_result_cannot_be_saved(reach, bot, monkeypatch, tmp_path):
    monkeypatch.setattr(bot, "outreach_file_name", str(tmp_path / "missing" / "x.csv"))
    reach(person())
    assert reach.sent == []


def test_the_bot_passes_the_job_for_its_link(reach, monkeypatch):
    seen = []
    monkeypatch.setattr(outreach, "contact_person", lambda _d, contact, *a: (seen.append(contact["job_id"]), (outreach.INVITED, ""))[1])
    reach(person(), job="77")
    assert seen == ["77"]


# --------------------------------- the list --------------------------------
def test_applied_jobs_include_the_people(client, tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "PATH", str(tmp_path) + "/")
    (tmp_path / "all_applied_applications_history.csv").write_text(
        "Job ID,Title,Company,HR Name,HR Link\n1,Dev,Acme,Jane Doe,l\n2,Dev,Old,Old Contact,o\n3,Dev,None,Unknown,Unknown\n", encoding="utf-8")
    outreach.record_outreach(str(tmp_path / "outreach_history.csv"), "1", person(), outreach.INVITED)
    jobs = client.get("/applied-jobs").get_json()
    assert [[(p["Name"], p["Status"]) for p in job["People"]] for job in jobs] == [
        [("Jane Doe", outreach.INVITED)], [("Old Contact", outreach.NOT_CONTACTED)], []]
