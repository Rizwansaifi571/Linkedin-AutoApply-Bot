'''
Author:     Mohd Rizwan
License:    MIT License
            https://opensource.org/license/mit
GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

Contacts the people picked on the applied-jobs page: sends connection requests or messages,
withdraws requests, or refreshes who is pending and who accepted. app.py starts this with a
task file; it is not meant to be run by hand. It uses the bot's browser and sign-in, so it
never runs at the same time as the bot.
'''

import csv
import os
import random
import sys
import time
from datetime import datetime

from selenium.common.exceptions import NoSuchWindowException, WebDriverException

from modules import contacts, outreach

GAP = (8, 20)               # seconds between two people


class Progress:
    '''What the page shows while this runs. Saved after every person.'''
    def __init__(self, path: str, action: str, total: int):
        self.path, self.data = path, {"action": action, "total": total, "results": [], "finished": False, "message": ""}
        self.save()

    def save(self) -> None: contacts.save_json(self.path, self.data)

    def add(self, person: dict, status: str, ok: bool) -> None:
        self.data["results"].append({"key": person["Key"], "name": person["Name"], "status": status, "ok": ok})
        self.save()

    def finish(self, message: str = "") -> None:
        self.data.update(finished=True, message=message)
        self.save()


def refresh(driver, folder: str, wanted: set[str]) -> str:
    '''Save who is pending and which of the `wanted` people are connections now.'''
    started = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pending = outreach.read_pending_invites(driver)
    if not pending and "no sent invitations" not in outreach._visible_text(driver, "main").lower():
        return "LinkedIn's list of sent requests did not load. Nothing was changed, try again."
    connections = outreach.read_connections(driver, wanted)
    contacts.save_json(os.path.join(folder, "linkedin_network.json"), {"synced_at": started, "pending": pending, "connections": connections})
    return f"Pending requests on LinkedIn: {len(pending)}. Hiring contacts you are connected to: {len(connections)}."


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
                                                   task["template"], task["template"], task["allow_without_note"])
        except outreach.InviteLimitReached:
            return "LinkedIn's own limit for invitations is reached. Wait about a week before sending more."
        if status != contacts.NOT_CONTACTED: outreach.record_outreach(path, job["Job_ID"], contact, status, text)
        driver.current_window_handle                    # raises when the browser is gone, so the rest isn't marked as failed
        progress.add(person, "Not sent" if status == contacts.NOT_CONTACTED else status, status not in (contacts.NOT_CONTACTED, contacts.FAILED))
    return ""


def main(folder: str) -> None:
    task = contacts.load_json(os.path.join(folder, "outreach_task.json"))
    progress = Progress(os.path.join(folder, "outreach_progress.json"), task["action"], len(task["people"]))
    stop_file = os.path.join(folder, "outreach_stop")
    message = "The browser could not be opened. Close other bot windows and try again."
    bot = None
    try:
        import runAiBot as bot                          # opens Chrome with the bot's profile
        bot.driver.get("https://www.linkedin.com/login")
        if not bot.is_logged_in_LN(): bot.login_LN()
        bot.keep_page_active()
        message = "Something went wrong, so this stopped early. The details are in outreach_run.log."
        if task["action"] == "refresh": message = refresh(bot.driver, folder, set(task["known"]))
        else:
            message = run_task(bot.driver, task, task["people"], progress, folder, bot.full_name,
                               bot.max_connect_requests_per_day, lambda: os.path.exists(stop_file))
    except (OSError, csv.Error) as e:
        message = "The outreach file could not be written. Close it if it is open in Excel, then try again."
        print(e)
    except WebDriverException as e:
        message = "The browser window was closed or stopped responding. The people left were not contacted."
        print(e)
    finally:
        progress.finish(message)
        if bot and bot.driver:
            try: bot.driver.quit()
            except Exception as e: print(e)


if __name__ == "__main__":
    main(sys.argv[1])
