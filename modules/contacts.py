'''
Author:     Mohd Rizwan
License:    MIT License
            https://opensource.org/license/mit
GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

Where every hiring contact stands: combines the bot's own outreach history, the applied-jobs
history and what LinkedIn showed at the last refresh. Used by the web panel (app.py) and by
runOutreach.py, so both agree on what may be done with a person. No Selenium in here.
'''

import json
import os
import time
from datetime import datetime, timedelta
from urllib.parse import unquote, urlsplit


# Values of the Status column in outreach_history.csv.
INVITED_WITH_NOTE = "Invited with note"
INVITED = "Invited without note"
MESSAGED = "Messaged"
FOLLOWED_UP = "Followed up"
REPLIED = "Replied"                 # they wrote back after our message
WITHDRAWN = "Withdrawn"
ALREADY_CONTACTED = "Already contacted"
NOT_CONTACTED = "Not contacted"
FAILED = "Failed"
UNCONFIRMED = "Unconfirmed"         # Send was clicked, but LinkedIn never showed the result
# Never written to the file, only worked out from a refresh.
PENDING = "Request pending"         # sent by hand, so the bot can't tell whether it had a note
CONNECTED = "Connected"

# Things that really happened. A later "Failed" or "Not contacted" row never hides one of these.
_EVENTS = {INVITED_WITH_NOTE, INVITED, MESSAGED, FOLLOWED_UP, REPLIED, WITHDRAWN, UNCONFIRMED}
_IN_CONVERSATION = (MESSAGED, FOLLOWED_UP, REPLIED)

FOLLOW_UP_DAYS = 3                  # no follow-up sooner than this after the last message
RESEND_DAYS = 21                    # LinkedIn blocks a new request for up to 3 weeks after withdrawing


def profile_key(link: str) -> str:
    '''The same person's link is written in several ways; this is equal for all of them.'''
    path = unquote(urlsplit(link or "").path).strip("/").lower()
    return "/".join(path.split("/")[:2]) if path.startswith("in/") else (link or "").strip().lower()


def is_profile(link: str) -> bool:
    parts = urlsplit(link or "")
    return parts.scheme == "https" and (parts.hostname or "").endswith("linkedin.com") and parts.path.startswith("/in/")


def _allowed(person: dict, now: datetime) -> tuple[list[str], str, str]:
    '''
    What the panel may offer for this person: (actions, why there are none, when that ends).
    Why is "no_profile", "no_job", "replied" or "wait"; only "wait" has an end.
    '''
    if not is_profile(person["Link"]): return [], "no_profile", ""
    status = person["Status"]
    if status in (INVITED_WITH_NOTE, INVITED, PENDING, UNCONFIRMED): return ["withdraw"], "", ""
    if not person["Jobs"]: return [], "no_job", ""      # the texts are about a job
    if status == CONNECTED: return ["message"], "", ""
    if status == REPLIED: return [], "replied", ""      # a real conversation: answer that yourself
    wait = {WITHDRAWN: RESEND_DAYS, MESSAGED: FOLLOW_UP_DAYS, FOLLOWED_UP: FOLLOW_UP_DAYS}.get(status)
    if wait and person["Date"] > (now - timedelta(days=wait)).strftime("%Y-%m-%d %H:%M:%S"):
        return [], "wait", (datetime.fromisoformat(person["Date"]) + timedelta(days=wait)).strftime("%Y-%m-%d %H:%M")
    return ["follow_up" if status in (MESSAGED, FOLLOWED_UP) else "connect"], "", ""


def build_people(jobs: list[dict], rows: list[dict], network: dict, now: datetime | None = None) -> dict[str, dict]:
    '''
    {profile key: person} for everyone known.
    - `jobs`: rows of the applied-jobs history, `rows`: rows of the outreach history.
    - `network`: what runOutreach.py saved at the last refresh, `{}` before the first one.
    '''
    people: dict[str, dict] = {}
    titles = {job.get("Job ID"): job for job in jobs}

    def person(name: str, link: str) -> dict:
        key = profile_key(link) or name.lower()
        return people.setdefault(key, {"Key": key, "Name": name, "Link": link, "Degree": "", "Headline": "", "Status": NOT_CONTACTED,
                                       "Message": "", "Date": "", "Sent": "", "Jobs": [], "MessageUrl": ""})

    def add_job(p: dict, job_id: str) -> None:
        job = titles.get(job_id)
        if job and all(j["Job_ID"] != job_id for j in p["Jobs"]):
            p["Jobs"].append({"Job_ID": job_id, "Title": job.get("Title") or "", "Company": job.get("Company") or ""})

    for row in rows:
        p = person(row.get("Name") or "", row.get("Link") or "")
        p["Degree"], p["Headline"] = row.get("Degree") or p["Degree"], row.get("Headline") or p["Headline"]
        add_job(p, row.get("Job ID"))
        status = row.get("Status") or ""
        if status == UNCONFIRMED and row.get("Degree") == "1st": status = MESSAGED     # only connections get messages
        if status in _EVENTS:
            p["Status"], p["Date"] = status, row.get("Date") or ""
            if status in (INVITED, INVITED_WITH_NOTE, UNCONFIRMED): p["Sent"] = p["Date"][:10]
            if status not in (WITHDRAWN, REPLIED): p["Message"] = row.get("Message") or ""
        elif status == FAILED and p["Status"] == NOT_CONTACTED:
            p["Status"], p["Date"] = status, row.get("Date") or ""

    recorded = {row.get("Job ID") for row in rows}
    for job in jobs:                                    # applied before the bot kept an outreach history
        if job.get("Job ID") not in recorded and job.get("HR Name") not in ("", None, "Unknown"):
            add_job(person(job["HR Name"], job.get("HR Link") or ""), job.get("Job ID"))

    synced = network.get("synced_at") or ""
    for seen in network.get("pending", []):
        p = person(seen["name"], seen["link"])
        p["Headline"] = p["Headline"] or seen.get("headline", "")
        if p["Date"] > synced and p["Status"] in _EVENTS: continue       # something happened after the refresh
        if p["Status"] == UNCONFIRMED: p["Status"] = INVITED_WITH_NOTE if p["Message"] else INVITED
        elif p["Status"] not in (INVITED, INVITED_WITH_NOTE): p["Status"], p["Date"] = PENDING, ""
        p["Sent"] = p["Sent"] if p["Status"] != PENDING else seen.get("sent_on", "")
    for seen in network.get("connections", []):
        p = people.get(profile_key(seen["link"]))
        if not p: continue
        p["Degree"], p["MessageUrl"] = "1st", seen.get("message_url", "")
        if p["Status"] not in _IN_CONVERSATION: p["Status"], p["Date"] = CONNECTED, seen.get("connected_on", "")
    now = now or datetime.now()
    for p in people.values():
        if p["Degree"] == "1st" and p["Status"] in (NOT_CONTACTED, FAILED): p["Status"] = CONNECTED
        p["Can"], p["Why"], p["From"] = _allowed(p, now)
    return people


def invites_sent_on(rows: list[dict], day: str) -> int:
    '''How many connection requests were sent on `day` (YYYY-MM-DD).'''
    return sum(1 for row in rows if row.get('Status') in (INVITED, INVITED_WITH_NOTE, UNCONFIRMED)
               and str(row.get('Date', '')).startswith(day))


#< Files shared between the panel and runOutreach.py
def load_json(path: str) -> dict:
    '''The saved object, `{}` when the file is missing or unreadable.'''
    try:
        with open(path, encoding="utf-8") as file: data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_json(path: str, data: dict) -> None:
    '''Replace the file in one step, so a reader never sees half of it.'''
    with open(path + ".tmp", "w", encoding="utf-8") as file: json.dump(data, file, ensure_ascii=False)
    for attempt in range(20):
        try: return os.replace(path + ".tmp", path)
        except PermissionError:                         # Windows: the panel is reading it right now
            if attempt == 19: raise
            time.sleep(0.05)
#>
