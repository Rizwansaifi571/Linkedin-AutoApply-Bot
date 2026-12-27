'''
Author:     Mohd Rizwan
License:    MIT License
            https://opensource.org/license/mit
GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

Contacting the hiring team after an application: reads the "Meet the hiring team" people
of a job, sends each a connection request, or a direct message when already connected,
and records the outcome in its own CSV file.

The functions here take the driver as an argument and never open or close tabs; see
`reach_out_to_hiring_team` in runAiBot.py for that part.
'''

import csv
import os
import re
import unicodedata
from datetime import datetime
from urllib.parse import quote, unquote, urlsplit

from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support.ui import WebDriverWait

from modules.clickers_and_finders import wait_for_displayed
from modules.helpers import buffer, human_type, logger, truncate_for_csv


OUTREACH_FIELDS = ['Job ID', 'Name', 'Link', 'Degree', 'Headline', 'Role', 'Status', 'Message', 'Date']

# Values of the Status column. The history page filters on these exact strings.
INVITED_WITH_NOTE = "Invited with note"
INVITED = "Invited without note"
MESSAGED = "Messaged"
ALREADY_CONTACTED = "Already contacted"
NOT_CONTACTED = "Not contacted"
FAILED = "Failed"
UNCONFIRMED = "Unconfirmed"         # Send was clicked, but LinkedIn never showed the result

# A person with one of these must never be contacted again. UNCONFIRMED is included on
# purpose: a missed contact is better than sending someone the same thing twice.
_CONTACTED = {INVITED_WITH_NOTE, INVITED, MESSAGED, UNCONFIRMED}

NOTE_LIMIT = 200                    # free accounts; the dialog's own "0/200" counter wins


class InviteLimitReached(Exception):
    '''LinkedIn refuses further invitations (weekly limit). Stop inviting for this run.'''


#< Reading the people of a job
# Captured from linkedin.com on 2026-12-28. The section's componentkey carries the job id, so
# this can never return the previous job's people. textContent, not innerText: innerText reads
# "" in a throttled background window.
_READ_CONTACTS_JS = r"""
    const slot = document.querySelector(`[componentkey='JobDetailsPeopleWhoCanHelpSlot_${arguments[0]}']`);
    if (!slot) return [];
    const clean = s => (s || '').replace(/\s+/g, ' ').trim();
    const people = new Map();
    for (const a of slot.querySelectorAll("a[href*='/in/']")) {
        const link = a.href.split(/[?#]/)[0];
        const lines = [...a.querySelectorAll('p')].map(p => clean(p.textContent)).filter(Boolean);
        if (!lines.length || people.has(link)) continue;
        // The Message link sits next to the profile link; stop before reaching another person.
        let messageUrl = '';
        for (let box = a.parentElement; box && slot.contains(box); box = box.parentElement) {
            if (new Set([...box.querySelectorAll("a[href*='/in/']")].map(x => x.href.split(/[?#]/)[0])).size > 1) break;
            const message = box.querySelector("a[href*='/messaging/compose']");
            if (message) { messageUrl = message.href; break; }
        }
        const isDegree = s => /^[•·\s]*(1st|2nd|3rd)\+?$/.test(s);
        const isRole = s => /^job poster$/i.test(s);
        people.set(link, {
            name: lines[0], link,
            degree: (lines.find(isDegree) || '').replace(/[^0-9a-z]/g, ''),
            role: lines.find(isRole) || '',
            headline: lines.slice(1).find(s => !isDegree(s) && !isRole(s)) || '',
            message_url: messageUrl,
        });
    }
    return [...people.values()];"""


def read_hiring_contacts(driver: WebDriver, job_id: str, time: float = 2.0) -> list[dict]:
    '''
    People in the job's "People you can reach out to" section, `[]` when it lists nobody.
    Each is a dict with name, link, degree ("1st"...), role ("Job poster"), headline, message_url.
    '''
    try:
        return WebDriverWait(driver, time).until(lambda d: d.execute_script(_READ_CONTACTS_JS, job_id))
    except TimeoutException:
        return []
#>


#< Writing the text
_HONORIFICS = {"mr", "mrs", "ms", "miss", "dr", "prof", "er", "ca", "adv"}


def plain_text(text: str) -> str:
    '''
    Fancy letters turned into normal ones and emoji removed. People decorate their names
    with both, and ChromeDriver refuses to type characters outside the basic plane.
    '''
    text = unicodedata.normalize("NFKC", text or "")
    return "".join(c for c in text if ord(c) <= 0xFFFF and unicodedata.category(c) not in ("So", "Cs", "Cf"))


def first_name_of(name: str) -> str:
    '''"Dr. AASTHA Sharma" -> "Aastha". "there" when nothing usable is left.'''
    for word in plain_text(name).split():
        word = word.strip(".,()\"'")
        if len(word) < 2 or "." in word or word.lower() in _HONORIFICS or not word[0].isalpha(): continue
        return word.capitalize() if word.isupper() or word.islower() else word
    return "there"


def _shorten(text: str, limit: int) -> str:
    '''Cut `text` at a word boundary so it is at most `limit` characters.'''
    if len(text) <= limit: return text
    cut = text[:limit + 1].rsplit(" ", 1)[0]
    return cut[:limit].rstrip(" ,-|(/&")


def personalise(template: str, contact: dict, title: str, company: str, my_name: str, limit: int | None = None) -> str:
    '''
    Fill {first_name}, {job_title}, {company} and {my_name} in `template`. When the result is
    over `limit`, the job title and company are shortened before the sentence itself is cut.
    '''
    # "Gowitek | Agentic AI + Digital Transformation Partner" -> "Gowitek"
    company = re.split(r"\s+[|–—-]\s+", plain_text(company).strip())[0]
    title = plain_text(title).strip()

    def fill(title: str, company: str) -> str:
        text = template
        for key, value in (("first_name", first_name_of(contact.get("name", ""))), ("job_title", title),
                           ("company", company), ("my_name", plain_text(my_name))):
            text = text.replace("{" + key + "}", value)
        return plain_text(text).strip()

    text = fill(title, company)
    if limit is None or len(text) <= limit: return text
    title = _shorten(re.split(r"\s*[(|,]|\s+[–—-]\s+", title)[0] or title, 45)
    company = _shorten(company, 35)
    return _shorten(fill(title, company), limit)
#>


#< Sending
_dialog_xpath = "//div[@role='dialog' and contains(@class,'send-invite')]"
_add_note_xpath = _dialog_xpath + "//button[@aria-label='Add a note']"
_no_note_xpath = _dialog_xpath + "//button[@aria-label='Send without a note']"
_send_xpath = _dialog_xpath + "//button[@aria-label='Send invitation' and not(@disabled)]"
_composer_xpath = "//div[contains(@class,'msg-form__contenteditable') and @contenteditable='true']"
_send_message_xpath = "//button[contains(@class,'msg-form__send-button') and not(@disabled)]"


def _visible_text(driver: WebDriver, css: str) -> str:
    return driver.execute_script(
        "return [...document.querySelectorAll(arguments[0])].map(e => e.innerText || '').join('\\n').trim();", css) or ""


def _open_invite_dialog(driver: WebDriver, contact: dict) -> None:
    '''
    Open the invitation dialog of exactly this person. The profile page is avoided because it
    also has Connect buttons for the unrelated people in its sidebar.
    '''
    vanity = unquote(urlsplit(contact["link"]).path).strip("/").split("/")[1]
    driver.get("https://www.linkedin.com/preload/custom-invite/?vanityName=" + quote(vanity, safe=""))
    wait_for_displayed(driver, _dialog_xpath, 12)


def _finish_invite(driver: WebDriver, status: str) -> str:
    '''Wait for the dialog to go away after Send, and turn what LinkedIn shows into a status.'''
    limit_reached = re.compile(r"(weekly|invitation) (invitation )?limit|out of invitations", re.I)
    try:
        WebDriverWait(driver, 8).until(lambda d: not d.find_elements(By.XPATH, _dialog_xpath))
        closed = True
    except TimeoutException:
        closed = False
    shown = _visible_text(driver, "[role=dialog], [role=alert], .artdeco-toast-item")
    if limit_reached.search(shown): raise InviteLimitReached(shown[:200])
    if re.search(r"not sent|unable|couldn.t|could not|try again|went wrong|error", shown, re.I):
        logger.warning("LinkedIn did not accept the invitation: %s", shown[:200])
        return FAILED
    return status if closed else UNCONFIRMED


def send_invite(driver: WebDriver, contact: dict, note_for, allow_without_note: bool) -> tuple[str, str]:
    '''
    Send a connection request. Returns (status, note that was sent).
    - `note_for(limit)` returns the note, at most `limit` characters; "" sends without a note.
    - When LinkedIn has no personalised invitations left this month, the request goes out
      without a note if `allow_without_note`, otherwise nothing is sent.
    '''
    _open_invite_dialog(driver, contact)
    add_note = driver.find_elements(By.XPATH, _add_note_xpath)
    if note_for(NOTE_LIMIT) and add_note:
        add_note[0].click()
        try:
            box = wait_for_displayed(driver, _dialog_xpath + "//textarea", 4)
        except TimeoutException:
            box = None                  # the Premium offer opened instead: no notes left
        if box:
            counter = re.search(r"\b0\s*/\s*(\d+)", _visible_text(driver, "[role=dialog]"))
            note = note_for(int(counter.group(1)) if counter else NOTE_LIMIT)
            human_type(box, note)
            wait_for_displayed(driver, _send_xpath, 5).click()
            return _finish_invite(driver, INVITED_WITH_NOTE), note
        logger.info("LinkedIn has no personalised invitations left this month.")
        if not allow_without_note: return NOT_CONTACTED, ""
        _open_invite_dialog(driver, contact)
    elif note_for(NOTE_LIMIT) and not allow_without_note:
        return NOT_CONTACTED, ""
    # LinkedIn asks for an email address when it wants proof that you know the person.
    if driver.find_elements(By.XPATH, _dialog_xpath + "//input[@type='email' or @name='email']"):
        logger.info("LinkedIn needs %s's email address to connect. Skipped.", contact["name"])
        return NOT_CONTACTED, ""
    wait_for_displayed(driver, _no_note_xpath, 5).click()
    return _finish_invite(driver, INVITED), ""


def send_message(driver: WebDriver, contact: dict, text: str) -> str:
    '''Message someone who is already a connection. Returns the status.'''
    if not contact.get("message_url") or not text: return NOT_CONTACTED
    driver.get(contact["message_url"])
    composer = wait_for_displayed(driver, _composer_xpath, 15)
    if (composer.text or "").strip():
        logger.info("There is an unsent draft to %s. Left it alone.", contact["name"])
        return NOT_CONTACTED
    composer.click()
    # Enter may be set to "send" in the account's settings, Shift+Enter is always a new line.
    for index, line in enumerate(text.split("\n")):
        if index: composer.send_keys(Keys.SHIFT + Keys.ENTER)
        human_type(composer, line)
    wait_for_displayed(driver, _send_message_xpath, 5).click()
    try:
        WebDriverWait(driver, 8).until(lambda d: not (d.find_element(By.XPATH, _composer_xpath).text or "").strip())
        return MESSAGED
    except (TimeoutException, WebDriverException):
        return UNCONFIRMED
#>


#< The outreach history file
def load_outreach(path: str) -> list[dict]:
    '''All recorded contacts, `[]` when there are none yet.'''
    if not os.path.exists(path): return []
    with open(path, 'r', encoding='utf-8', newline='') as file:
        return list(csv.DictReader(file))


def contacted_links(rows: list[dict]) -> set[str]:
    '''Profile links that must not be contacted again.'''
    return {row['Link'] for row in rows if row.get('Status') in _CONTACTED}


def invites_sent_on(rows: list[dict], day: str) -> int:
    '''How many connection requests were sent on `day` (YYYY-MM-DD).'''
    return sum(1 for row in rows if row.get('Status') in (INVITED, INVITED_WITH_NOTE, UNCONFIRMED)
               and str(row.get('Date', '')).startswith(day))


def record_outreach(path: str, job_id: str, contact: dict, status: str, message: str = "") -> dict:
    '''Append one contact to the file and return the row.'''
    row = {
        'Job ID': job_id, 'Name': contact.get('name', ''), 'Link': contact.get('link', ''),
        'Degree': contact.get('degree', ''), 'Headline': contact.get('headline', ''),
        'Role': contact.get('role', ''), 'Status': status, 'Message': message,
        'Date': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
    with open(path, 'a', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=OUTREACH_FIELDS)
        if file.tell() == 0: writer.writeheader()
        writer.writerow({key: truncate_for_csv(value) for key, value in row.items()})
    return row
#>


def contact_person(driver: WebDriver, contact: dict, title: str, company: str, my_name: str,
                   note_template: str, message_template: str, allow_without_note: bool) -> tuple[str, str]:
    '''
    Message a 1st-degree connection, invite anyone else. Returns (status, text sent).
    Raises InviteLimitReached; every other browser problem becomes the status FAILED.
    '''
    try:
        if contact.get("degree") == "1st":
            text = personalise(message_template, contact, title, company, my_name)
            status = send_message(driver, contact, text)
            return status, text if status in (MESSAGED, UNCONFIRMED) else ""
        return send_invite(driver, contact, lambda limit: personalise(note_template, contact, title, company, my_name, limit),
                           allow_without_note)
    except (WebDriverException, IndexError) as e:
        logger.warning("Could not contact %s: %s", contact.get("name"), type(e).__name__)
        return FAILED, ""
    finally:
        buffer(2)
