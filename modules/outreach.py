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
from datetime import datetime, timedelta
from urllib.parse import quote, unquote, urlsplit

from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support.ui import WebDriverWait

from modules.clickers_and_finders import wait_for_displayed
from modules.contacts import (ALREADY_CONTACTED, FAILED, INVITED, INVITED_WITH_NOTE, MESSAGED, NOT_CONTACTED, REPLIED, UNCONFIRMED,
                              invites_sent_on, profile_key)
from modules.helpers import buffer, human_type, logger, truncate_for_csv


OUTREACH_FIELDS = ['Job ID', 'Name', 'Link', 'Degree', 'Headline', 'Role', 'Status', 'Message', 'Date']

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
    Fill {first_name}, {job_title}, {company}, {job_link} and {my_name} in `template`. When the
    result is over `limit`, the job title and company are shortened before the sentence itself
    is cut. The link (built from contact["job_id"]) is never cut: half a link opens nothing.
    '''
    job_link = f"https://www.linkedin.com/jobs/view/{contact['job_id']}" if contact.get("job_id") else ""
    # "Gowitek | Agentic AI + Digital Transformation Partner" -> "Gowitek"
    company = re.split(r"\s+[|–—-]\s+", plain_text(company).strip())[0]
    title = plain_text(title).strip()

    def fill(title: str, company: str) -> str:
        text = template
        for key, value in (("first_name", first_name_of(contact.get("name", ""))), ("job_title", title),
                           ("company", company), ("job_link", job_link), ("my_name", plain_text(my_name))):
            text = text.replace("{" + key + "}", value)
        return plain_text(text).strip()

    text = fill(title, company)
    if limit is None or len(text) <= limit: return text
    title = _shorten(re.split(r"\s*[(|,]|\s+[–—-]\s+", title)[0] or title, 45)
    company = _shorten(company, 35)
    text = fill(title, company)
    if len(text) <= limit or not job_link or job_link not in text: return _shorten(text, limit)
    rest = re.sub(r"\s+", " ", text.replace(job_link, "")).strip()
    return _shorten(rest, limit - len(job_link) - 1) + " " + job_link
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


# Who wrote the last message of the conversation the message box belongs to. Given a text we sent:
# 'them' when they wrote anything after it, even if we answered since. LinkedIn shows the newest
# message first and the earlier ones a moment later, so '' (keep waiting) until ours is there.
_LAST_WRITER_JS = r"""
    let box = document.querySelector("div.msg-form__contenteditable[contenteditable='true']");
    while (box && !box.querySelector('.msg-s-message-list-content')) box = box.parentElement;
    const all = box ? [...box.querySelectorAll('div.msg-s-event-listitem[data-event-urn]')] : [];
    if (!all.length) return '';
    const theirs = e => e.classList.contains('msg-s-event-listitem--other'), squeeze = s => (s || '').replace(/\s+/g, '');
    const sent = squeeze(arguments[0]).slice(0, 80);
    if (theirs(all[all.length - 1])) return 'them';
    if (!sent) return 'me';
    const ours = all.findLastIndex(e => !theirs(e) && squeeze(e.textContent).includes(sent));
    return ours < 0 ? '' : all.slice(ours + 1).some(theirs) ? 'them' : 'me';"""


def send_message(driver: WebDriver, contact: dict, text: str, follow_up: bool = False) -> str:
    '''
    Message someone who is already a connection. Returns the status. A follow-up is sent only
    when the earlier conversation is on the page and the last message in it is ours.
    '''
    if not contact.get("message_url") or not text: return NOT_CONTACTED
    driver.get(contact["message_url"])
    composer = wait_for_displayed(driver, _composer_xpath, 15)
    if (composer.text or "").strip():
        logger.info("There is an unsent draft to %s. Left it alone.", contact["name"])
        return NOT_CONTACTED
    if follow_up:
        try:
            writer = WebDriverWait(driver, 12).until(lambda d: d.execute_script(_LAST_WRITER_JS))
        except TimeoutException:
            logger.info("The conversation with %s did not load, so no follow-up was sent.", contact["name"])
            return NOT_CONTACTED
        if writer == "them": return REPLIED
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


#< Reading and withdrawing what LinkedIn already has
# Both pages were captured from linkedin.com on 2026-12-28. They load ten people at a time.
SENT_PAGE = "https://www.linkedin.com/mynetwork/invitation-manager/sent/"
CONNECTIONS_PAGE = "https://www.linkedin.com/mynetwork/invite-connect/connections/"
_withdraw_css = "[aria-label^='Withdraw invitation sent to']"
_confirm_withdraw_css = "dialog[open] [data-testid='dialog-content'] button[aria-label^='Withdraw invitation']"

_READ_SENT_JS = r"""
    const clean = s => (s || '').replace(/\s+/g, ' ').trim();
    // One entry per button, in order. An invitation to an email address has no profile: its link
    // stays "", because looking further up would find the next person's profile instead.
    const alone = e => e.querySelectorAll(arguments[0]).length <= 1;
    return [...document.querySelectorAll("main " + arguments[0])].map(button => {
        let box = button;
        while (!box.querySelector("a[href*='/in/']") && box.parentElement && alone(box.parentElement)) box = box.parentElement;
        const link = box.querySelector("a[href*='/in/']"), lines = [...box.querySelectorAll('p')].map(p => clean(p.textContent));
        return {
            link: link ? link.href.split(/[?#]/)[0] : '', name: button.getAttribute('aria-label').replace('Withdraw invitation sent to ', ''),
            headline: lines.slice(1).find(s => s && !/^Sent /.test(s)) || '', sent: lines.find(s => /^Sent /.test(s)) || '',
        };
    });"""

_READ_CONNECTIONS_JS = r"""
    const clean = s => (s || '').replace(/\s+/g, ' ').trim();
    return [...document.querySelectorAll("[componentkey^='ConnectionCard_']")].map(card => {
        const link = card.querySelector("a[href*='/in/']"), message = card.querySelector("a[href*='/messaging/compose']");
        const lines = [...card.querySelectorAll('p')].map(p => clean(p.textContent));
        return link && {
            link: link.href.split(/[?#]/)[0], name: lines[0] || '', message_url: message ? message.href : '',
            connected: (lines.find(s => /^Connected on /.test(s)) || '').replace('Connected on ', ''),
        };
    }).filter(Boolean);"""

_SCROLL_JS = """
    const box = document.querySelector('main#workspace') || document.scrollingElement;
    box.scrollTop = box.scrollHeight;"""


def _read_all(driver: WebDriver, url: str, script: str, *args, most: int = 1000) -> list[dict]:
    '''Open `url` and scroll until no more people load (or `most` are there).'''
    driver.get(url)
    try:
        people = WebDriverWait(driver, 20).until(lambda d: d.execute_script(script, *args))
    except TimeoutException:
        return []
    while len(people) < most:
        driver.execute_script(_SCROLL_JS)
        try:
            people = WebDriverWait(driver, 6).until(
                lambda d: (lambda now: now if len(now) > len(people) else None)(d.execute_script(script, *args)))
        except TimeoutException:
            break
    return people


def _sent_on(text: str, today: datetime) -> str:
    '''"Sent 2 weeks ago" -> the approximate date, "" when it says something unexpected.'''
    if re.search(r"today|just now|second|minute|hour", text, re.I): return today.strftime("%Y-%m-%d")
    if re.search(r"yesterday", text, re.I): return (today - timedelta(days=1)).strftime("%Y-%m-%d")
    match = re.search(r"(\d+) (day|week|month|year)", text)
    if not match: return ""
    days = int(match[1]) * {"day": 1, "week": 7, "month": 30, "year": 365}[match[2]]
    return (today - timedelta(days=days)).strftime("%Y-%m-%d")


def read_pending_invites(driver: WebDriver) -> list[dict]:
    '''Every connection request to a LinkedIn member that is still waiting for an answer.'''
    today = datetime.now()
    return [{"name": p["name"], "link": p["link"], "headline": p["headline"], "sent_on": _sent_on(p["sent"], today)}
            for p in _read_all(driver, SENT_PAGE, _READ_SENT_JS, _withdraw_css) if p["link"]]


def read_connections(driver: WebDriver, wanted: set[str], most: int = 400) -> list[dict]:
    '''Those of the `most` newest connections whose `profile_key` is in `wanted`. Nobody else is kept.'''
    found = []
    for p in _read_all(driver, CONNECTIONS_PAGE, _READ_CONNECTIONS_JS, most=most):
        if profile_key(p["link"]) not in wanted: continue
        try: day = datetime.strptime(p["connected"], "%B %d, %Y").strftime("%Y-%m-%d")
        except ValueError: day = ""
        found.append({"link": p["link"], "connected_on": day, "message_url": p["message_url"]})
    return found


def has_replied(driver: WebDriver, message_url: str, sent: str) -> bool | None:
    '''Did they write back after our message `sent`? None = the conversation did not load. Nothing is typed.'''
    driver.get(message_url)
    try:
        return WebDriverWait(driver, 12).until(lambda d: d.execute_script(_LAST_WRITER_JS, sent)) == "them"
    except TimeoutException:
        return None


def withdraw_invite(driver: WebDriver, link: str) -> bool | None:
    '''
    Withdraw the pending request to exactly this person. True = withdrawn, None = there is no
    pending request to them (accepted, or withdrawn elsewhere), False = LinkedIn did not do it.
    '''
    def position(people: list[dict]) -> int | None:
        return next((i for i, p in enumerate(people) if profile_key(p["link"]) == profile_key(link)), None)

    # Usually already on the page from the previous person; otherwise load all of it.
    on_page = driver.current_url.startswith(SENT_PAGE)
    index = position(driver.execute_script(_READ_SENT_JS, _withdraw_css)) if on_page else None
    if index is None:
        people = _read_all(driver, SENT_PAGE, _READ_SENT_JS, _withdraw_css)
        # An empty page is a page that did not load, unless LinkedIn says so. Don't call that "not pending".
        if not people and not re.search(r"no sent invitations", _visible_text(driver, "main"), re.I): return False
        index = position(people)
    if index is None: return None
    button = driver.find_elements(By.CSS_SELECTOR, "main " + _withdraw_css)[index]
    label = button.get_attribute("aria-label")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'})", button)
    buffer(1)
    button.click()
    confirm = WebDriverWait(driver, 10).until(lambda d: d.find_elements(By.CSS_SELECTOR, _confirm_withdraw_css))[0]
    if confirm.get_attribute("aria-label") != label:    # the box is about someone else: leave it alone
        driver.get(SENT_PAGE)
        return False
    buffer(1)
    confirm.click()
    try:
        WebDriverWait(driver, 10).until(lambda d: not d.find_elements(By.CSS_SELECTOR, "dialog[open] [data-testid='dialog-content']")
                                        and position(d.execute_script(_READ_SENT_JS, _withdraw_css)) is None)
        return True
    except TimeoutException:
        # The list may simply not have been redrawn. Look again on a fresh page.
        people = _read_all(driver, SENT_PAGE, _READ_SENT_JS, _withdraw_css)
        return bool(people) and position(people) is None


def find_message_url(driver: WebDriver, link: str) -> str:
    '''The compose link on someone's profile, "" unless they are a 1st-degree connection.'''
    driver.get(link)
    try:
        return WebDriverWait(driver, 12).until(lambda d: d.execute_script(r"""
            const main = document.querySelector('main');
            if (!main || !/·\s*1st\b/.test(main.innerText.slice(0, 400))) return '';
            const a = [...main.querySelectorAll("a[href*='/messaging/compose']")].find(a => a.textContent.trim() === 'Message' && !a.getAttribute('aria-label'));
            return a ? a.href : '';"""))
    except TimeoutException:
        return ""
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
                   note_template: str, message_template: str, allow_without_note: bool, follow_up: bool = False) -> tuple[str, str]:
    '''
    Message a 1st-degree connection, invite anyone else. Returns (status, text sent).
    Raises InviteLimitReached; every other browser problem becomes the status FAILED.
    '''
    try:
        if contact.get("degree") == "1st":
            text = personalise(message_template, contact, title, company, my_name)
            status = send_message(driver, contact, text, follow_up)
            return status, text if status in (MESSAGED, UNCONFIRMED) else ""
        return send_invite(driver, contact, lambda limit: personalise(note_template, contact, title, company, my_name, limit),
                           allow_without_note)
    except (WebDriverException, IndexError) as e:
        logger.warning("Could not contact %s: %s", contact.get("name"), type(e).__name__)
        return FAILED, ""
    finally:
        buffer(2)
