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
    (["Messaged"], "Messaged", ["message"]),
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


def test_other_websites_cannot_start_it(api):
    assert api.post("/api/outreach", json={"action": "refresh"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert api.launched == []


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
    monkeypatch.setattr(outreach, "contact_person", lambda *a: (outreach.INVITED, ""))
    message, shown, saved = work("connect", limit=2)
    assert "limit" in message and shown == saved == [outreach.INVITED] * 2


def test_worker_records_only_real_withdrawals(work, monkeypatch):
    answers = iter([True, None, False])
    monkeypatch.setattr(outreach, "withdraw_invite", lambda *a: next(answers))
    assert work("withdraw") == ("", ["Withdrawn", "Not pending any more", "Failed"], ["Withdrawn"])


def test_worker_messages_only_connections(work, monkeypatch):
    monkeypatch.setattr(outreach, "find_message_url", lambda _d, link: "url" if "p1" in link else "")
    monkeypatch.setattr(outreach, "contact_person", lambda _d, contact, *a: (outreach.MESSAGED, contact["message_url"]))
    assert work("message")[1:] == (["Not a connection yet", "Messaged", "Not a connection yet"], ["Messaged"])


def test_worker_stops_when_asked(work, monkeypatch):
    monkeypatch.setattr(outreach, "contact_person", lambda *a: (outreach.INVITED, ""))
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
