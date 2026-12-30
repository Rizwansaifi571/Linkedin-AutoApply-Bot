'''
Author:     Mohd Rizwan
License:    MIT License
            https://opensource.org/license/mit
GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

Contacts the people picked on the applied-jobs page: sends connection requests or messages,
withdraws requests, or refreshes who is pending, who accepted and who replied. app.py starts this with a
task file; it is not meant to be run by hand. The LinkedIn window stays open and waits for the
next task until it is closed, or app.py ends or needs the browser for the bot: both use the
same browser profile, so they never run at the same time.
'''

import csv
import os
import random
import sys
import threading
import time
from datetime import datetime

from selenium.common.exceptions import NoSuchWindowException, WebDriverException

from modules import contacts, outreach

GAP = (8, 20)               # seconds between two people
MOST_REPLIES = 25           # conversations opened per refresh, newest first


class Progress:
    '''What the page shows while this runs. Saved after every person.'''
    def __init__(self, path: str, action: str, total: int):
        self.path, self.data = path, {"action": action, "total": total, "results": [], "started": True, "finished": False, "message": ""}
        self.save()

    def save(self) -> None: contacts.save_json(self.path, self.data)

    def add(self, person: dict, status: str, ok: bool) -> None:
        self.data["results"].append({"key": person["Key"], "name": person["Name"], "status": status, "ok": ok})
        self.save()

    def finish(self, message: str = "") -> None:
        self.data.update(finished=True, message=message)
        self.save()


def check_replies(driver, folder: str, messaged: list[dict], message_urls: dict[str, str]) -> str:
    '''Record which of the `messaged` people wrote back. Returns a sentence about it.'''
    replied, unread = [], 0
    newest = sorted(messaged, key=lambda p: p["Date"], reverse=True)[:MOST_REPLIES]
    for person in newest:
        url = message_urls.get(person["Key"]) or person["MessageUrl"] or outreach.find_message_url(driver, person["Link"])
        answer = outreach.has_replied(driver, url, person["Message"]) if url else None
        if answer is None: unread += 1
        if answer:
            contact = {"name": person["Name"], "link": person["Link"], "degree": "1st", "headline": person["Headline"]}
            outreach.record_outreach(os.path.join(folder, "outreach_history.csv"), person["Jobs"][-1]["Job_ID"] if person["Jobs"] else "",
                                     contact, contacts.REPLIED)
            replied.append(person["Name"].strip())
        outreach.buffer(2)
    text = f" New replies: {', '.join(replied) or 'none'}."
    if unread: text += f" Conversations that did not load: {unread}."
    if len(messaged) > len(newest): text += f" Only your {MOST_REPLIES} newest conversations were checked."
    return text


def refresh(driver, folder: str, wanted: set[str], messaged: list[dict]) -> str:
    '''Save who is pending, which of the `wanted` people are connections now and who of the `messaged` replied.'''
    started = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pending = outreach.read_pending_invites(driver)
    if not pending and "no sent invitations" not in outreach._visible_text(driver, "main").lower():
        return "LinkedIn's list of sent requests did not load. Nothing was changed, try again."
    connections = outreach.read_connections(driver, wanted)
    contacts.save_json(os.path.join(folder, "linkedin_network.json"), {"synced_at": started, "pending": pending, "connections": connections})
    return f"Pending requests on LinkedIn: {len(pending)}. Hiring contacts you are connected to: {len(connections)}." \
        + check_replies(driver, folder, messaged, {contacts.profile_key(c["link"]): c["message_url"] for c in connections})


def run_task(driver, task: dict, people: list[dict], progress: Progress, folder: str, my_name: str, daily_limit: int,
             stopped, wait=time.sleep) -> str:
    '''Do `task["action"]` for each of `people`. Returns the closing message, "" when all went through.'''
    path, action = os.path.join(folder, "outreach_history.csv"), task["action"]
    # If the outcome can't be saved the same person could be contacted twice, so check first.
    open(path, "a", encoding="utf-8").close()
    for number, person in enumerate(people):
        if number:
            for _ in range(random.randint(*GAP)):
                if stopped(): break
                wait(1)
        if stopped(): return "Stopped. The people left were not touched."
        contact = {"name": person["Name"], "link": person["Link"], "degree": person["Degree"], "headline": person["Headline"],
                   "message_url": person["MessageUrl"]}
        job = person["Jobs"][-1] if person["Jobs"] else {"Job_ID": "", "Title": "", "Company": ""}
        contact["job_id"] = job["Job_ID"]
        text = ""
        if action == "withdraw":
            try:
                done = outreach.withdraw_invite(driver, person["Link"])
            except NoSuchWindowException: raise
            except WebDriverException as e:
                outreach.logger.warning("Could not withdraw the request to %s: %s", person["Name"], type(e).__name__)
                done = False
            # Only a real withdrawal is recorded: anything else must not hide the pending request.
            if done: outreach.record_outreach(path, job["Job_ID"], contact, contacts.WITHDRAWN)
            progress.add(person, {True: contacts.WITHDRAWN, None: "Not pending any more", False: contacts.FAILED}[done], done is True)
            continue
        if action == "connect":
            if contacts.invites_sent_on(outreach.load_outreach(path), datetime.now().strftime("%Y-%m-%d")) >= daily_limit:
                return "Today's limit for connection requests is reached. The people left were not contacted."
            contact["degree"] = ""                      # always an invitation, never a message
        else:
            contact["degree"] = "1st"
            contact["message_url"] = contact["message_url"] or outreach.find_message_url(driver, person["Link"])
            if not contact["message_url"]:
                progress.add(person, "Not a connection yet", False)
                continue
        try:
            status, text = outreach.contact_person(driver, contact, job["Title"], job["Company"], my_name,
                                                   task["template"], task["template"], task["allow_without_note"],
                                                   follow_up=action == "follow_up")
        except outreach.InviteLimitReached:
            return "LinkedIn's own limit for invitations is reached. Wait about a week before sending more."
        if action == "follow_up" and status == contacts.MESSAGED: status = contacts.FOLLOWED_UP
        if status != contacts.NOT_CONTACTED: outreach.record_outreach(path, job["Job_ID"], contact, status, text)
        driver.current_window_handle                    # raises when the browser is gone, so the rest isn't marked as failed
        progress.add(person, "Not sent" if status == contacts.NOT_CONTACTED else status, status not in (contacts.NOT_CONTACTED, contacts.FAILED))
    return ""


def browser_open(driver) -> bool:
    '''False once the LinkedIn window was closed. When only its tab was closed, moves to another one.'''
    try:
        handles = driver.window_handles
        if not handles: return False
        try: driver.current_window_handle
        except NoSuchWindowException: driver.switch_to.window(handles[-1])
        return True
    except WebDriverException:
        return False


def do_task(bot, task: dict, progress: Progress, folder: str, stopped) -> None:
    message = "Something went wrong, so this stopped early. The details are in outreach_run.log."
    try:
        bot.driver.get("https://www.linkedin.com/login")            # goes to the feed when signed in
        if not bot.is_logged_in_LN(): bot.login_LN()
        bot.keep_page_active()
        if task["action"] == "refresh": message = refresh(bot.driver, folder, set(task["known"]), task["messaged"])
        else: message = run_task(bot.driver, task, task["people"], progress, folder, task["my_name"], task["daily_limit"], stopped)
    except (OSError, csv.Error) as e:
        message = "The outreach file could not be written. Close it if it is open in Excel, then try again."
        print(e, flush=True)
    except WebDriverException as e:
        message = "The LinkedIn window was closed or stopped responding. The people left were not contacted."
        print(e, flush=True)
    finally:
        progress.finish(message)


def main(folder: str) -> None:
    asked = lambda name: os.path.exists(os.path.join(folder, name))
    # app.py holds the other end of stdin, so reading it ends when app.py does.
    panel_closed = threading.Event()
    threading.Thread(target=lambda: (os.read(0, 1), panel_closed.set()), daemon=True).start()
    bot, last = None, None
    while not panel_closed.is_set() and not asked("outreach_quit"):
        task = contacts.load_json(os.path.join(folder, "outreach_task.json"))
        if bot and not browser_open(bot.driver): break
        if task.get("id") == last:
            time.sleep(1)
            continue
        last = task.get("id")
        progress = Progress(os.path.join(folder, "outreach_progress.json"), task["action"], len(task["people"]))
        if not bot:
            try:
                import runAiBot as bot                  # opens Chrome with the bot's profile
            finally:
                if not bot: progress.finish("The browser could not be opened. Close other bot windows and try again.")
        do_task(bot, task, progress, folder, lambda: asked("outreach_stop") or panel_closed.is_set())
        if bot.run_in_background: break                 # nobody could close a window they can't see
    if bot and bot.driver:
        try: bot.driver.quit()
        except Exception as e: print(e, flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
