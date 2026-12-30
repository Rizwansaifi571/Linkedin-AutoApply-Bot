'''
Tests for contacting people from the applied-jobs page: who may get what (modules/contacts.py),
the API (app.py) and the worker (runOutreach.py). No browser and nothing is sent.

License: MIT  (https://opensource.org/license/mit)
'''

from datetime import datetime

import pytest

import runOutreach
from modules import contacts, outreach

NOW = datetime(2026, 12, 28, 12, 0)
JOB = {"Job ID": "1", "Title": "Dev", "Company": "Acme", "HR Name": "Unknown", "HR Link": "Unknown"}
LINK = "https://www.linkedin.com/in/jane-doe/"


def row(status, date="2026-12-01 10:00:00", link=LINK, job="1", message=""):
    return {"Job ID": job, "Name": "Jane Doe", "Link": link, "Status": status, "Date": date, "Message": message}


def jane(rows, network=None, jobs=(JOB,)):
    return contacts.build_people(list(jobs), rows, network or {}, NOW)["in/jane-doe"]


# ---------------------------- where a person stands ------------------------
@pytest.mark.parametrize("statuses, expected, can", [
    (["Not contacted"], "Not contacted", ["connect"]),
    (["Failed"], "Failed", ["connect"]),
    (["Invited with note"], "Invited with note", ["withdraw"]),
    (["Invited without note", "Failed", "Already contacted"], "Invited without note", ["withdraw"]),
    (["Messaged"], "Messaged", ["follow_up"]),
    (["Messaged", "Followed up"], "Followed up", ["follow_up"]),
    (["Messaged", "Replied"], "Replied", []),
    (["Invited with note", "Withdrawn"], "Withdrawn", ["connect"]),
])
def test_status_is_the_last_thing_that_really_happened(statuses, expected, can):
    p = jane([row(s) for s in statuses])
    assert (p["Status"], p["Can"]) == (expected, can)


def test_no_new_request_within_three_weeks_of_withdrawing():
    assert jane([row("Withdrawn", "2026-12-20 10:00:00")])["Can"] == []


def test_refresh_shows_requests_sent_by_hand_and_accepted_ones():
    pending = {"synced_at": "2026-12-27 10:00:00", "pending": [{"name": "Jane Doe", "link": LINK, "sent_on": "2026-11-01"}]}
    p = jane([], pending)
    assert (p["Status"], p["Sent"], p["Can"]) == (contacts.PENDING, "2026-11-01", ["withdraw"])
    assert jane([row("Invited with note")], pending)["Status"] == "Invited with note"
    assert jane([row("Withdrawn", "2026-12-28 09:00:00")], pending)["Status"] == "Withdrawn"     # newer than the refresh
    accepted = {"connections": [{"link": LINK.lower().rstrip("/") + "?x=1", "message_url": "m"}]}
    p = jane([row("Invited with note")], accepted)
    assert (p["Status"], p["Can"], p["MessageUrl"]) == (contacts.CONNECTED, ["message"], "m")


@pytest.mark.parametrize("link", ["javascript:alert(1)", "https://evil.example/in/jane-doe/", "Unknown", ""])
def test_only_linkedin_profiles_can_be_acted_on(link):
    assert [p["Can"] for p in contacts.build_people([JOB], [row("Not contacted", link=link)], {}, NOW).values()] == [[]]


@pytest.mark.parametrize("text, day", [("Sent today", "2026-12-28"), ("Sent 3 hours ago", "2026-12-28"), ("Sent yesterday", "2026-12-27"),
                                       ("Sent 2 weeks ago", "2026-12-14"), ("Sent 1 month ago", "2026-11-28"), ("?", "")])
def test_sent_date(text, day):
    assert outreach._sent_on(text, NOW) == day


# --------------------------------- the API ---------------------------------
@pytest.fixture
def api(client, tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "PATH", str(tmp_path) + "/")
    monkeypatch.setattr(app, "_is_running", lambda: False)
    launched = []
    monkeypatch.setattr(app, "_launch", lambda *args: launched.append(args))
    people = "".join(f"{i},Dev,Acme,Person {i},https://www.linkedin.com/in/p{i}/\n" for i in range(15))
    (tmp_path / "all_applied_applications_history.csv").write_text("Job ID,Title,Company,HR Name,HR Link\n" + people, encoding="utf-8")
    client.launched, client.folder, client.app_module = launched, tmp_path, app
    return client


def test_requests_never_exceed_todays_limit(api):
    outreach.record_outreach(str(api.folder / "outreach_history.csv"), "99", {"name": "x", "link": "x"}, outreach.INVITED)
    limit = api.get("/api/outreach").get_json()["daily_limit"]
    reply = api.post("/api/outreach", json={"action": "connect", "keys": [f"in/p{i}" for i in range(15)], "template": "Hi"})
    assert reply.status_code == 200 and len(api.launched) == 1
    assert len(contacts.load_json(str(api.folder / "outreach_task.json"))["people"]) == min(15, limit - 1)


@pytest.mark.parametrize("body, code", [
    ({"action": "withdraw", "keys": ["in/p1"]}, 400),                     # nothing pending
    ({"action": "connect", "keys": ["in/stranger"], "template": "Hi"}, 400),
    ({"action": "delete", "keys": ["in/p1"]}, 400), ([], 400),
])
def test_bad_requests_start_nothing(api, body, code):
    assert api.post("/api/outreach", json=body).status_code == code and api.launched == []


def test_never_together_with_the_bot(api, monkeypatch):
    monkeypatch.setattr(api.app_module, "_is_running", lambda: True)
    assert api.post("/api/outreach", json={"action": "refresh"}).status_code == 409
    monkeypatch.setattr(api.app_module, "_bot_kind", "outreach")
    assert api.post("/api/run").status_code == 409 and api.launched == []
    assert api.post("/api/stop").get_json()["stopping"] and (api.folder / "outreach_stop").exists()


# -------------------------------- the worker -------------------------------
class Driver:
    current_window_handle = "main"


@pytest.fixture
def work(tmp_path, monkeypatch):
    def run(action, count=3, limit=10, stopped=lambda: False, template="Hi"):
        people = [{"Key": f"in/p{i}", "Name": f"P{i}", "Link": f"https://www.linkedin.com/in/p{i}/", "Degree": "", "Headline": "", "MessageUrl": "",
                   "Jobs": [{"Job_ID": str(i), "Title": "Dev", "Company": "Acme"}]} for i in range(count)]
        progress = runOutreach.Progress(str(tmp_path / "p.json"), action, count)
        message = runOutreach.run_task(Driver(), {"action": action, "template": template, "allow_without_note": True}, people, progress,
                                       str(tmp_path), "Sam", limit, stopped, wait=lambda _: None)
        return message, [r["status"] for r in progress.data["results"]], [r["Status"] for r in outreach.load_outreach(str(tmp_path / "outreach_history.csv"))]
    return run


def test_worker_stops_at_the_daily_limit(work, monkeypatch):
    monkeypatch.setattr(outreach, "contact_person", lambda *a, **k: (outreach.INVITED, ""))
    message, shown, saved = work("connect", limit=2)
    assert "limit" in message and shown == saved == [outreach.INVITED] * 2


def test_worker_records_only_real_withdrawals(work, monkeypatch):
    answers = iter([True, None, False])
    monkeypatch.setattr(outreach, "withdraw_invite", lambda *a: next(answers))
    assert work("withdraw") == ("", ["Withdrawn", "Not pending any more", "Failed"], ["Withdrawn"])


def test_worker_messages_only_connections(work, monkeypatch):
    monkeypatch.setattr(outreach, "find_message_url", lambda _d, link: "url" if "p1" in link else "")
    monkeypatch.setattr(outreach, "contact_person", lambda _d, contact, *a, **k: (outreach.MESSAGED, contact["message_url"]))
    assert work("message")[1:] == (["Not a connection yet", "Messaged", "Not a connection yet"], ["Messaged"])


def test_worker_stops_when_asked(work, monkeypatch):
    monkeypatch.setattr(outreach, "contact_person", lambda *a, **k: (outreach.INVITED, ""))
    assert work("connect", stopped=lambda: True)[1:] == ([], [])


def test_withdraw_clicks_the_button_of_exactly_that_person(monkeypatch):
    # The first request went to an email address, so it has no profile link.
    listed = [{"link": "", "name": "a@example.com"}, {"link": LINK, "name": "Jane Doe"}]
    clicked = []

    class Button:
        def __init__(self, name): self.name = name
        def get_attribute(self, _): return self.name
        def click(self):
            clicked.append(self.name)
            if clicked.count(self.name) == 2: listed.pop(1)

    class Page:
        current_url = outreach.SENT_PAGE
        def execute_script(self, script, *_): return list(listed) if script == outreach._READ_SENT_JS else None
        def find_elements(self, _by, css):
            if css == outreach._confirm_withdraw_css: return [Button("Jane Doe")]
            return [] if css.startswith("dialog") else [Button(p["name"]) for p in listed]

    monkeypatch.setattr(outreach, "buffer", lambda *_: None)
    assert outreach.withdraw_invite(Page(), LINK) is True
    assert clicked == ["Jane Doe", "Jane Doe"]


# -------------------------------- follow-ups -------------------------------
def test_no_follow_up_within_three_days():
    p = jane([row("Messaged", "2026-12-27 10:00:00")])
    assert (p["Can"], p["Why"], p["From"]) == ([], "wait", "2026-12-30 10:00")


@pytest.mark.parametrize("rows, jobs, why", [([row("Replied")], [JOB], "replied"), ([row("Withdrawn")], [], "no_job"),
                                             ([row("Messaged", link="https://x.example/in/jane-doe/")], [JOB], "no_profile"), ([row("Messaged")], [JOB], "")])
def test_the_page_can_say_why_nothing_is_offered(rows, jobs, why):
    p = jane(rows, jobs=jobs)
    assert (p["Why"], p["From"], bool(p["Can"])) == (why, "", not why)


def test_unconfirmed_message_counts_as_sent():
    p = jane([{**row("Unconfirmed"), "Degree": "1st"}], {"connections": [{"link": LINK}]})
    assert p["Status"] == "Messaged"                    # not "Connected", which would offer the first message again


@pytest.mark.parametrize("last_writer, expected, typed", [("them", outreach.REPLIED, False), ("", outreach.NOT_CONTACTED, False), ("me", outreach.MESSAGED, True)])
def test_follow_up_only_when_our_message_is_the_last(monkeypatch, last_writer, expected, typed):
    class Box:
        text = ""
        def click(self): pass
    class Page:
        def get(self, _): pass
        def execute_script(self, *_): return last_writer
        def find_element(self, *_): return Box()
    class Wait:
        def __init__(self, driver, _): self.driver = driver
        def until(self, check):
            if not check(self.driver): raise outreach.TimeoutException()
            return check(self.driver)
    written = []
    monkeypatch.setattr(outreach, "WebDriverWait", Wait)
    monkeypatch.setattr(outreach, "wait_for_displayed", lambda *_: Box())
    monkeypatch.setattr(outreach, "human_type", lambda _box, text: written.append(text))
    assert outreach.send_message(Page(), {"message_url": "u", "name": "Jane"}, "Hi", follow_up=True) == expected
    assert bool(written) == typed


def test_worker_records_a_follow_up(work, monkeypatch):
    monkeypatch.setattr(outreach, "find_message_url", lambda *_: "url")
    monkeypatch.setattr(outreach, "contact_person", lambda *a, follow_up: (outreach.MESSAGED if follow_up else "wrong", "Hi"))
    assert work("follow_up", count=1)[1:] == (["Followed up"], ["Followed up"])


# --------------------- the LinkedIn window that stays open ------------------
def test_open_window_gets_the_next_task_and_bot_can_take_over(api, monkeypatch):
    app = api.app_module
    folder, state = str(api.folder), {"alive": True}
    monkeypatch.setattr(app, "_is_running", lambda: state["alive"])
    monkeypatch.setattr(app, "_bot_kind", "outreach")
    monkeypatch.setattr(app, "_terminate", lambda _: None)
    progress = folder + "/outreach_progress.json"
    contacts.save_json(progress, {"action": "refresh", "finished": True})
    info = api.get("/api/outreach").get_json()
    assert (info["running"], info["browser_open"], api.get("/api/status").get_json()["running"]) == (False, True, False)
    assert api.post("/api/stop").get_json() == {"running": False} and not (api.folder / "outreach_stop").exists()
    # The open window picks the task up: nothing new is launched.
    monkeypatch.setattr(app.time, "sleep", lambda _: contacts.save_json(progress, {"action": "refresh", "started": True}))
    assert api.post("/api/outreach", json={"action": "refresh"}).status_code == 200 and api.launched == []
    assert api.post("/api/outreach", json={"action": "refresh"}).status_code == 409         # busy now
    # The window was closed just before the task arrived: a new one is opened.
    contacts.save_json(progress, {"action": "refresh", "finished": True})
    monkeypatch.setattr(app.time, "sleep", lambda _: state.update(alive=False))
    assert api.post("/api/outreach", json={"action": "refresh"}).status_code == 200 and len(api.launched) == 1
    # The bot starts: the waiting window is asked to close first.
    state["alive"] = True
    contacts.save_json(progress, {"action": "refresh", "finished": True})
    monkeypatch.setattr(app, "_bot_proc", type("P", (), {"pid": 1}))
    assert api.post("/api/run").status_code == 200 and (api.folder / "outreach_quit").exists() and len(api.launched) == 2


# ------------------------------- the job link ------------------------------
JOB_LINK = "https://www.linkedin.com/jobs/view/4506175967"


def test_every_default_text_has_the_job_link():
    from config import settings
    for name in ("connect_request_message", "hr_direct_message", "hr_referral_message", "hr_follow_up_message"):
        assert "{job_link}" in getattr(settings, name), name


@pytest.mark.parametrize("template", ["Hi {first_name}, about {job_title} at {company}: {job_link} Thanks, {my_name}", "{job_link} " + "word " * 80, "word " * 80 + "{job_link}"])
def test_a_note_that_is_too_long_never_cuts_the_link(template):
    contact = {"name": "Jane Doe", "job_id": "4506175967"}
    note = outreach.personalise(template, contact, "Senior Machine Learning Engineer, Remote " * 3, "Acme Technology Solutions Private Limited " * 2, "Sam Lee", 200)
    assert JOB_LINK in note.split() and len(note) <= 200


def test_worker_passes_the_job(work, monkeypatch):
    seen = []
    monkeypatch.setattr(outreach, "contact_person", lambda _d, contact, *a, **k: (seen.append(contact["job_id"]), (outreach.INVITED, ""))[1])
    work("connect", count=2)
    assert seen == ["0", "1"]


# --------------------------------- replies ---------------------------------
def test_refresh_moves_people_who_wrote_back_to_replied(api, monkeypatch):
    path = str(api.folder / "outreach_history.csv")
    for i in range(3):
        outreach.record_outreach(path, str(i), {"name": f"P{i}", "link": f"https://www.linkedin.com/in/p{i}/", "degree": "1st"}, outreach.MESSAGED, "Hi")
    assert api.post("/api/outreach", json={"action": "refresh"}).status_code == 200
    task = contacts.load_json(str(api.folder / "outreach_task.json"))
    answers = {"u0": True, "u1": False, "u2": None}                    # None: the conversation did not load
    monkeypatch.setattr(outreach, "read_pending_invites", lambda _: [{"name": "x", "link": "https://www.linkedin.com/in/x/"}])
    monkeypatch.setattr(outreach, "read_connections", lambda *_: [{"link": f"https://www.linkedin.com/in/p{i}/", "message_url": f"u{i}"} for i in range(3)])
    monkeypatch.setattr(outreach, "has_replied", lambda _d, url, sent: answers[url])
    monkeypatch.setattr(outreach, "buffer", lambda *_: None)
    message = runOutreach.refresh(Driver(), str(api.folder), set(task["known"]), task["messaged"])
    assert "New replies: P0." in message and "did not load: 1" in message
    people = {p["Key"]: p for p in api.get("/api/outreach").get_json()["people"]}
    assert [people[f"in/p{i}"]["Status"] for i in range(3)] == ["Replied", "Messaged", "Messaged"]
    assert people["in/p0"]["Message"] == "Hi"                          # what was sent can still be read
