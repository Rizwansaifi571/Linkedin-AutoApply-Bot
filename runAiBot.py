'''
Author:     Mohd Rizwan
LinkedIn:   https://www.linkedin.com/in/rizwansaifi2614/

Copyright (c) 2026 Mohd Rizwan

License:    MIT License
            https://opensource.org/license/mit
            
GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

version:    26.01.20.5.08
'''


# Imports
import os
import sys
import csv
import re
import time
import pyautogui

# The control panel pipes stdout to a file in Windows' default code page, which cannot hold
# job titles in Korean or a "₹" salary: every such log line raised UnicodeEncodeError and
# dumped a traceback. Replace what the console cannot show instead.
for _stream in (sys.stdout, sys.stderr):
    try: _stream.reconfigure(errors="replace")
    except Exception: pass

# Raise the CSV field-size cap so very long job descriptions don't trip the writer.
csv.field_size_limit(1000000)

from random import choice, shuffle
from datetime import datetime

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support.select import Select
from selenium.webdriver.remote.webelement import WebElement
from selenium.common.exceptions import NoSuchElementException, ElementClickInterceptedException, NoSuchWindowException, ElementNotInteractableException, StaleElementReferenceException, TimeoutException, WebDriverException, InvalidSessionIdException

from config.personals import *
from config.questions import *
from config.search import *
from config.secrets import use_AI, username, password, ai_provider
from config.settings import *

from modules.open_chrome import *
from modules.helpers import *
from modules.clickers_and_finders import *
from modules.validator import validate_config
from modules import job_search, outreach
from modules.question_rules import (is_plain_consent, normalise_question_text, question_key, countries_in, asks_abroad, job_is_abroad,
                                    asks_yes_or_no, needs_a_number, usable_answer, option_for_number, asks_masters,
                                    asks_foreign_pay, pay_question, plain_number)

if use_AI:
    from modules.ai.connections import create_ai_client, extract_skills, answer_question, close_ai_client, reset_ai_availability, ai_limit_reached

from typing import Literal


pyautogui.FAILSAFE = False


#< Global Variables and logics

if run_in_background == True:
    run_non_stop = False

# pyautogui's alert/confirm are blocking Tk modals. Nobody can click them in a headless
# run, nor when app.py launches this through Popen with stdout redirected to a log file,
# so the process hangs forever and reads as "the bot does nothing". Work that out once
# and degrade every dialog in this file to a log line.
interactive_session = not run_in_background and bool(getattr(sys.stdout, "isatty", lambda: False)())
if not interactive_session:
    pause_at_failed_question = False
    pause_before_submit = False
    def _suppressed_dialog(text: str = "", title: str = "", *args, **kwargs) -> None:
        print_lg(f'[Dialog suppressed, non-interactive run] {title}: {text}')
        return None
    pyautogui.alert = _suppressed_dialog
    pyautogui.confirm = _suppressed_dialog

first_name = first_name.strip()
middle_name = middle_name.strip()
last_name = last_name.strip()
full_name = first_name + " " + middle_name + " " + last_name if middle_name else first_name + " " + last_name

useNewResume = True
randomly_answered_questions = set()
# Questions the LAST `answer_questions` pass could not answer at all - reset every pass.
# Two identical passes in a row means the form can never advance on its own.
unanswered_questions = set()
# Questions where LinkedIn filled in an old answer that nothing confirms (see `keeps_an_old_guess`).
unverified_answers = set()
# Written answers on the form that is open now, so the AI can pick another example for the next one.
written_answers = {}

class StoppedBeforeSubmit(Exception):
    '''
    Raised when `stop_before_submit` deliberately halts a fully-filled application at the
    Review step. Nothing failed - the bot did exactly what it was told - so this is counted
    as a skip, not a failure, and must not be logged to the failed-applications CSV.
    '''


class UnansweredQuestions(Exception):
    '''
    Raised when required questions have no answer in `config/questions.py`. The job is
    skipped, not failed - there is nothing broken to retry, the user has to add answers.
    '''

tabs_count = 1
easy_applied_count = 0
external_jobs_count = 0
failed_count = 0
skip_count = 0
dailyEasyApplyLimitReached = False

re_experience = re.compile(r'[(]?\s*(\d+)\s*[)]?\s*[-–—to]*\s*\d*[+]*\s*year[s]?', re.IGNORECASE)

desired_salary_lakhs = plain_number(desired_salary / 100000)
desired_salary_monthly = plain_number(round(desired_salary / 12))
desired_salary = str(desired_salary)

current_ctc_lakhs = plain_number(current_ctc / 100000)
current_ctc_monthly = plain_number(round(current_ctc / 12))
current_ctc = str(current_ctc)

notice_period_months = str(notice_period//30)
notice_period_weeks = str(notice_period//7)
notice_period = str(notice_period)

aiClient = None
about_company_for_ai = None  # filled in later, once we're processing a specific job


def load_question_answer_bank(path: str) -> dict[str, str]:
    '''Load the user's append-only answer history; malformed rows are ignored.'''
    if not path:
        return {}
    answer_bank = {}
    answer_path = path if os.path.isabs(path) else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), path)
    try:
        with open(answer_path, newline='', encoding='utf-8-sig') as csv_file:
            for row in csv.DictReader(csv_file):
                question = normalise_question_text(row.get('question_text', ''))
                answer = str(row.get('answer', '') or '').strip()
                if question and answer:
                    answer_bank[question] = answer
    except (OSError, csv.Error) as error:
        logger.warning('Could not load question answer bank %s: %s', answer_path, error)
    return answer_bank


question_answer_bank = load_question_answer_bank(globals().get('question_answers_file', ''))


def record_question_for_review(question: str, answer: str | None, field_type: str) -> None:
    '''Append a question that is not in the answer bank, once per question and field type, so it
    can be reviewed into the answer bank. `answer` is what your settings or AI said; callers pass
    "" when there was none or it was only a guess. The bot itself never reads this file.'''
    question = str(question or '').strip()
    if not question or question.lower() == 'unknown':
        return
    review_path = globals().get('question_review_file', '')
    if not review_path:
        return
    review_path = review_path if os.path.isabs(review_path) else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), review_path)
    row = {
        'question_text': question,
        'answer': usable_answer(question, answer) or '',
        'field_type': field_type,
        'created_at': datetime.now().isoformat(timespec='seconds'),
    }
    try:
        existing = set()
        if os.path.exists(review_path):
            with open(review_path, newline='', encoding='utf-8-sig') as review_file:
                for old_row in csv.DictReader(review_file):
                    existing.add((normalise_question_text(old_row.get('question_text', '')),
                                  old_row.get('field_type', '')))
        # One row per question: the same question is asked by many jobs.
        key = (normalise_question_text(question), field_type)
        if key in existing:
            return
        os.makedirs(os.path.dirname(review_path), exist_ok=True)
        with open(review_path, 'a', newline='', encoding='utf-8') as review_file:
            writer = csv.DictWriter(review_file,
                                    fieldnames=['question_text', 'answer', 'field_type', 'created_at'])
            if review_file.tell() == 0:
                writer.writeheader()
            writer.writerow(row)
    except (OSError, csv.Error) as error:
        logger.warning('Could not record question for review %s: %s', review_path, error)


def answer_from_question_bank(question: str) -> str | None:
    '''Return a previously verified answer, including LinkedIn label variants that only differ in
    filler words (see `question_key`). Rows that disagree with each other are not used.'''
    normalised = normalise_question_text(question)
    if not normalised:
        return None
    answer = question_answer_bank.get(normalised)
    if not answer:
        key = question_key(normalised)
        answers = {saved for text, saved in question_answer_bank.items() if question_key(text) == key}
        answer = answers.pop() if len(answers) == 1 else None
    return usable_answer(question, answer)


def load_resume_context(resume_path: str) -> str:
    '''Read text from the configured PDF so AI answers can use the actual resume.'''
    if not resume_path or not os.path.isfile(resume_path):
        return ""
    try:
        from pypdf import PdfReader
        pages = PdfReader(resume_path).pages
        text = "\n".join(page.extract_text() or "" for page in pages).strip()
        return text[:20000]
    except Exception as e:
        logger.warning("Could not read resume for AI context: %s", e)
        return ""


resume_context = load_resume_context(default_resume_path)
configured_user_information = str(user_information_all or "").strip()
if configured_user_information and configured_user_information.lower() not in {"user information", ""}:
    ai_user_information = f"{configured_user_information}\n\nResume text:\n{resume_context}" if resume_context else configured_user_information
else:
    ai_user_information = resume_context or configured_user_information

# Dry run: fill everything in, reach the Review step, then discard instead of submitting.
# Belongs in config/settings.py; read defensively so an older config keeps working.
stop_before_submit = globals().get("stop_before_submit", False)

# "Are you legally authorized to work here?" is a different question from "do you need
# sponsorship?". Belongs in config/questions.py; read defensively so an older config keeps
# working instead of dying with a NameError on the first Easy Apply dropdown.
legally_authorized = globals().get("legally_authorized", "Yes")

#>


#< Login Functions
# The login page is React now: no <form>, no button[type=submit], empty name attributes and
# ids that are regenerated useId() values. Visible text is the only stable handle left, and it
# has to be an EXACT match - "Sign in with Apple" sits above the real button in the DOM and a
# contains() would pick that one.
sign_in_button_xpath = '//button[normalize-space(.)="Sign in"]'
# The same rewrite removed id="username" / id="password" and name="session_key". `type` is all
# that is left, and the page renders a hidden duplicate of both fields - hence first-displayed.
login_email_css = "input[type='email']"
login_password_css = "input[type='password']"


def fill_visible_input(by: str, value: str, text: str, time: float = 5.0) -> None:
    '''
    Types `text` into the first *displayed* element matching the locator.
    LinkedIn renders hidden 0x0 duplicates of the login fields and `find_element` returns
    the hidden one first, so anything typed into it goes nowhere.
    '''
    field = WebDriverWait(driver, time).until(
        lambda d: pick_first_displayed(d.find_elements(by, value)))
    field.clear()
    human_type(field, text)


def is_logged_in_LN() -> bool:
    '''
    Function to check if user is logged-in in LinkedIn
    * Returns: `True` if user is logged-in or `False` if not
    '''
    # The feed URL now carries query params (?trk=...), so match a prefix, not the whole URL.
    if driver.current_url.startswith("https://www.linkedin.com/feed"): return True
    if try_linkText(driver, "Sign in"): return False
    # click=False: this is a check, it must not press Sign in as a side effect.
    if try_xp(driver, sign_in_button_xpath, False):  return False
    if try_linkText(driver, "Join now"): return False
    print_lg("Didn't find Sign in link, so assuming user is logged in!")
    return True


def login_LN() -> None:
    '''
    Function to login for LinkedIn
    * Tries to login using given `username` and `password` from `secrets.py`
    * If failed, tries to login using saved LinkedIn profile button if available
    * If both failed, asks user to login manually
    '''
    # Find the username and password fields and fill them with user credentials
    driver.get("https://www.linkedin.com/login")
    if not username or not password or (username == "username@example.com" and password == "example_password"):
        pyautogui.alert("User did not configure username and password in secrets.py, hence can't login automatically! Please login manually!", "Login Manually","Okay")
        print_lg("User did not configure username and password in secrets.py, hence can't login automatically! Please login manually!")
        manual_login_retry(is_logged_in_LN, 2)
        return
    try:
        wait.until(EC.presence_of_element_located((By.LINK_TEXT, "Forgot password?")))
        try:
            fill_visible_input(By.CSS_SELECTOR, login_email_css, username)
        except Exception as e:
            logger.warning("Couldn't find username field. %s", e)
        try:
            fill_visible_input(By.CSS_SELECTOR, login_password_css, password)
        except Exception as e:
            logger.warning("Couldn't find password field. %s", e)
        # Find the login submit button and click it. Only one of the duplicated "Sign in"
        # buttons is on screen, so this has to click the displayed one.
        if not wait_xp_click(driver, sign_in_button_xpath):
            raise NoSuchElementException("No visible Sign in button on the login page")
    except Exception as e1:
        try:
            profile_button = find_by_class(driver, "profile__details")
            profile_button.click()
        except Exception as e2:
            logger.warning("Couldn't Login! %s %s", e1, e2)

    try:
        # Wait until we land on the feed. That URL now carries query params, so match a prefix.
        wait.until(EC.url_contains("linkedin.com/feed"))
        return print_lg("Login successful!")
    except Exception as e:
        logger.warning("Seems like login attempt failed! Possibly due to wrong credentials or already logged in! Try logging in manually! %s", e)
        manual_login_retry(is_logged_in_LN, 2)
#>



def get_applied_job_ids() -> set[str]:
    '''
    Function to get a `set` of applied job's Job IDs
    * Returns a set of Job IDs from existing applied jobs history csv file
    '''
    job_ids: set[str] = set()
    try:
        with open(file_name, 'r', encoding='utf-8') as file:
            reader = csv.reader(file)
            for row in reader:
                job_ids.add(row[0])
    except FileNotFoundError:
        print_lg(f"The CSV file '{file_name}' does not exist.")
    return job_ids



def get_page_info() -> tuple[WebElement | None, int | None]:
    '''
    Function to get pagination element and current page number
    '''
    try:
        try:
            pagination_element = try_find_by_classes(driver, ["jobs-search-pagination__pages", "artdeco-pagination", "artdeco-pagination__pages"])
        except ValueError:
            # Current layout: <ul data-testid="pagination-controls-list"> of "Page N" buttons.
            pagination_element = driver.find_element(By.CSS_SELECTOR, "ul[data-testid='pagination-controls-list']")
        scroll_to_view(driver, pagination_element)
        # ".//" keeps this inside the pagination element; a leading "//" searches the whole document.
        active_page = pagination_element.find_element(By.XPATH, ".//button[contains(@class, 'active') or @aria-current='true']").text.strip()
        current_page = int(active_page) if active_page.isdigit() else 1
    except Exception as e:
        logger.warning("Failed to find Pagination element, hence couldn't scroll till end!")
        pagination_element = None
        current_page = None
        print_lg(e)
    return pagination_element, current_page



def get_job_main_details(job: WebElement, blacklisted_companies: set, rejected_jobs: set) -> tuple[str, str, str, str, str, bool]:
    '''
    # Function to get job main details.
    Returns a tuple of (job_id, title, company, work_location, work_style, skip)
    * job_id: Job ID
    * title: Job title
    * company: Company name
    * work_location: Work location of this job
    * work_style: Work style of this job (Remote, On-site, Hybrid)
    * skip: A boolean flag to skip this job
    '''
    skip = False
    if (job.get_dom_attribute('componentkey') or '').startswith(new_job_card_prefix):
        return get_new_card_details(job, blacklisted_companies, rejected_jobs)
    # LinkedIn has moved between <li> cards and direct job links in the result
    # pane.  Normalise both representations into a card plus its title link.
    card = job
    job_href = job.get_attribute('href') or ''
    if job.tag_name.lower() == 'a' and ('/jobs/view/' in job_href or 'currentJobId=' in job_href):
        job_details_button = job
        try:
            card = job.find_element(By.XPATH, './ancestor::li[1]')
        except NoSuchElementException:
            try:
                card = job.find_element(By.XPATH, "./ancestor::div[.//a[contains(@href, '/jobs/view/')]][1]")
            except NoSuchElementException:
                card = job
    else:
        try:
            job_details_button = card.find_element(By.XPATH, ".//div[contains(@class,'artdeco-entity-lockup__title')]//a")
        except NoSuchElementException:
            job_details_button = card.find_element(By.XPATH, ".//a[contains(@href, '/jobs/view/') or contains(@href, 'currentJobId=')]")
    # Do not align a result to the very top: LinkedIn's fixed navigation bar
    # then sits over the title and intercepts the click.
    scroll_to_view(driver, job_details_button)
    job_id = card.get_dom_attribute('data-occludable-job-id')
    if not job_id:
        job_href = job_details_button.get_attribute('href') or ''
        job_id_match = re.search(r'/jobs/view/(\d+)|[?&]currentJobId=(\d+)', job_href)
        job_id = next((part for part in job_id_match.groups() if part), '') if job_id_match else ''
    # aria-label is the whole title; .text of the link also drags in the verified-badge node,
    # and slicing at the first "\n" silently ate the last character when there wasn't one.
    title = job_details_button.get_dom_attribute('aria-label') or job_details_button.text
    title = title.split("\n")[0].removesuffix(" with verification").strip()
    # The subtitle used to read "Company · Location (Style)". It is now the company alone,
    # and the location moved into its own metadata list.
    try:
        company = card.find_element(By.XPATH, ".//div[contains(@class,'artdeco-entity-lockup__subtitle')]").text.strip()
    except NoSuchElementException:
        company = "Unknown"
    location_ele = try_xp(card, ".//ul[contains(@class,'job-card-container__metadata-wrapper')]//span[@dir='ltr']", False)
    work_location = location_ele.text.strip() if location_ele else "Unknown"
    work_style = "Unknown"
    if '(' in work_location and ')' in work_location:
        work_style = work_location[work_location.rfind('(')+1:work_location.rfind(')')]
        work_location = work_location[:work_location.rfind('(')].strip()
    
    # Skip if previously rejected due to blacklist or already applied
    if company in blacklisted_companies:
        print_lg(f'Skipping "{title} | {company}" job (Blacklisted Company). Job ID: {job_id}!')
        skip = True
    elif job_id in rejected_jobs: 
        print_lg(f'Skipping previously rejected "{title} | {company}" job. Job ID: {job_id}!')
        skip = True
    try:
        if card.find_element(By.CLASS_NAME, "job-card-container__footer-job-state").text == "Applied":
            skip = True
            print_lg(f'Already applied to "{title} | {company}" job. Job ID: {job_id}!')
    except: pass
    if not skip and unwanted_card(title, company):
        skip = skip_unwanted_card(job_id, title, company, rejected_jobs)
    try:
        if not skip: job_details_button.click()
    except ElementClickInterceptedException:
        # The clickable title wraps an <h2> in the current result cards; Chrome
        # can report the child heading as an interceptor despite it being part
        # of the same link. Dispatch the link click directly in that case.
        driver.execute_script("arguments[0].click();", job_details_button)
    except Exception as e:
        logger.warning('Failed to click "%s | %s" job on details button. Job ID: %s!', title, company, job_id)
        raise
    buffer(click_gap)
    return (job_id,title,company,work_location,work_style,skip)


def split_work_location(work_location: str) -> tuple[str, str]:
    '''"Navi Mumbai (On-site)" -> ("Navi Mumbai", "On-site").'''
    if '(' in work_location and ')' in work_location:
        return work_location[:work_location.rfind('(')].strip(), work_location[work_location.rfind('(')+1:work_location.rfind(')')]
    return work_location, "Unknown"


# Jobs whose detail pane never loaded: they are applied to without the description-based filters.
details_not_loaded: set[str] = set()

# True once the right pane shows a real "About the job" body for the selected job. LinkedIn
# renames the section's componentkey between builds, so besides the known key this also
# accepts any JobDetails_AboutTheJob* section and finally any text node reading "About the
# job" whose enclosing block holds real text. textContent, not innerText: innerText reads ""
# in a throttled background window.
DETAILS_LOADED_JS = r"""
    const id = arguments[0];
    const text = e => !!e && e.textContent.trim().length > 40;
    if (text(document.querySelector(`[componentkey='JobDetails_AboutTheJob_${id}']`))) return true;
    if (!location.href.includes(id)) return false;
    if ([...document.querySelectorAll("[componentkey*='AboutTheJob']")].some(text)) return true;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n; (n = walker.nextNode());) {
        if (!/^\s*About the job\s*$/i.test(n.nodeValue)) continue;
        for (let e = n.parentElement, i = 0; e && i < 6; e = e.parentElement, i++)
            if (e.textContent.trim().length > 200) return true;
    }
    return false;"""

# Logged when the pane never loads, so a changed layout can be fixed from the log alone.
DETAILS_DIAGNOSTICS_JS = r"""
    return JSON.stringify({
        url: location.href.slice(0, 160),
        keys: [...new Set([...document.querySelectorAll('[componentkey]')]
            .map(e => e.getAttribute('componentkey')).filter(k => /detail|about|job/i.test(k) && !/^job-card/.test(k)))].slice(0, 30),
        headings: [...document.querySelectorAll('h1,h2,h3')].map(h => h.textContent.trim().slice(0, 40)).slice(0, 15),
        hasAboutText: /about the job/i.test(document.body.textContent),
    });"""


def unwanted_card(title: str, company: str) -> str | None:
    '''Why this result should be skipped without opening it, else None.'''
    word = find_bad_word(title, title_bad_words)
    if word: return f'the title contains "{word}"'
    if title_must_have_words and not find_bad_word(title, title_must_have_words): return "the title has none of the words you want"
    if not job_search.company_wanted(company, companies): return "not one of the companies you want"
    return None


def skip_unwanted_card(job_id: str, title: str, company: str, rejected_jobs: set) -> bool:
    global skip_count
    print_lg(f'Skipping "{title} | {company}" job: {unwanted_card(title, company)}. Job ID: {job_id}!')
    rejected_jobs.add(job_id)       # so it is counted once, even when the list is read again
    skip_count += 1
    return True


def get_new_card_details(card: WebElement, blacklisted_companies: set, rejected_jobs: set) -> tuple[str, str, str, str, str, bool]:
    '''
    `get_job_main_details` for the current search-results card: a div[role=button] whose
    first three <p> are title, company and location. Clicks the card and waits until the
    right pane shows THIS job, so the description read next is never the previous job's.
    '''
    job_id = card.get_dom_attribute('componentkey').removeprefix(new_job_card_prefix)
    # The title <p> holds the title twice (screen-reader copy + aria-hidden visual copy).
    lines = driver.execute_script("""return [...arguments[0].querySelectorAll('p')].map(p => {
        const visual = p.querySelector('span[aria-hidden="true"]'); return (visual || p).innerText; });""", card)
    lines = [clean_label(line) for line in lines]
    lines = [line for line in lines if line]
    title = lines[0] if lines else "Unknown"
    company = lines[1] if len(lines) > 1 else "Unknown"
    work_location, work_style = split_work_location(lines[2] if len(lines) > 2 else "Unknown")
    skip = False
    if company in blacklisted_companies:
        print_lg(f'Skipping "{title} | {company}" job (Blacklisted Company). Job ID: {job_id}!')
        skip = True
    elif job_id in rejected_jobs:
        print_lg(f'Skipping previously rejected "{title} | {company}" job. Job ID: {job_id}!')
        skip = True
    elif any(line == "Applied" or line.startswith("Applied ") for line in lines):
        print_lg(f'Already applied to "{title} | {company}" job. Job ID: {job_id}!')
        skip = True
    elif unwanted_card(title, company):
        skip = skip_unwanted_card(job_id, title, company, rejected_jobs)
    if not skip:
        loaded = False
        for attempt in range(2):
            scroll_to_view(driver, card)
            try:
                # A mouse-style click is silently dropped while Chrome is minimised, and can be
                # lost while the page hydrates. The retry dispatches the click from JavaScript,
                # which works whatever the window state.
                if attempt == 0: card.click()
                else: driver.execute_script("arguments[0].click();", card)
            except (ElementClickInterceptedException, StaleElementReferenceException):
                try: driver.execute_script("arguments[0].click();", card)
                except StaleElementReferenceException: pass
            try:
                # The section's heading renders before its text, so wait for real content.
                # textContent, not innerText: innerText reads "" in a throttled background window.
                # Prefer this job's own section; otherwise accept any "About the job" section
                # (or a heading of that name) once the URL says this job is the selected one.
                WebDriverWait(driver, 10).until(lambda d: d.execute_script(DETAILS_LOADED_JS, job_id))
                loaded = True
                break
            except TimeoutException:
                continue
        if not loaded:
            logger.warning('The details of "%s | %s" did not load. Job ID: %s. Applying without the description checks.', title, company, job_id)
            details_not_loaded.add(job_id)
            try: logger.warning("Detail-pane diagnostics: %s", driver.execute_script(DETAILS_DIAGNOSTICS_JS))
            except WebDriverException: pass
        buffer(click_gap)
    return (job_id, title, company, work_location, work_style, skip)


def find_bad_word(text: str, words: list[str]) -> str | None:
    '''
    Returns the first entry of `words` that appears in `text` as a whole word, else None.
    A plain substring scan made "java" skip every JavaScript role, so boundaries are
    applied - but only on the alphanumeric edges of the phrase, so ".NET" still matches
    ".NET" and "ASP.NET" while not matching ".NETWORK".
    '''
    for word in words:
        word = str(word).strip()
        if not word: continue
        left = r'(?<!\w)' if word[0].isalnum() or word[0] == '_' else ''
        right = r'(?!\w)' if word[-1].isalnum() or word[-1] == '_' else ''
        if re.search(left + re.escape(word) + right, text, re.IGNORECASE):
            return word
    return None


def label_has(label: str, *words: str) -> bool:
    '''
    Whole-word test for a question label, reusing `find_bad_word`'s boundary rules.
    A plain `'state' in label` matched "...authorized to work in the United States?" and
    answered a work-authorization question with the user's state of residence.
    Word-boundary matching on "state" deliberately does NOT match "States".
    '''
    return find_bad_word(label, list(words)) is not None


# Work-authorization wording overlaps the location questions ("United States" contains
# "state") and the two families collide in every branch below, so it is classified first.
visa_terms = ['sponsor', 'sponsors', 'sponsorship', 'visa', 'visas', 'work permit', 'h-1b', 'h1b']
# "Do you already have permission to work here?" - a Yes/No question. Lumping it in with
# citizenship answered it with the descriptive citizenship status, which is not a valid
# option in a Yes/No dropdown, so the fallback mapped it to "No" and told employers the
# applicant was not authorized to work.
authorization_terms = ['employment eligibility', 'legally authorized', 'legally authorised',
                       'authorized to work', 'authorised to work', 'work authorization',
                       'work authorisation', 'right to work']
citizenship_terms = ['citizen', 'citizens', 'citizenship']
# "What is your work authorization status?" wants words; "agreements that restrict your right to
# work for us" is about something else.
not_yes_or_no = re.compile(r"^(?:what|which|if|optional|please (?:describe|explain|provide)|describe|explain)\b|\brestrict")
asks_about_need = re.compile(r"\b(?:require|requires|need|needs|needed|seek|seeking)\b")

# Answer -> dropdown option mapping (see the NoSuchElementException fallback in
# `answer_questions`). Matched with `find_bad_word`, i.e. whole words: 'no' as a substring
# lives inside "**No**n-citizen ...", "not", "none" and "know".
decline_terms = ['decline', 'prefer not', 'not wish', "don't wish", 'not want', 'rather not']
negation_terms = ['no', 'not', 'never', "don't", "doesn't", "won't", "can't", 'cannot',
                  'disagree', 'decline']

# Checkbox labels that carry legal weight: attestations, certifications, consents,
# agreements, acknowledgements, authorisations. None of these is ever auto-ticked - and
# neither is a checkbox that matches nothing, because a box we cannot classify is unsafe
# too. So this list changes no decision; it names *why* a box was left for the user.
masters_terms = ['master', 'masters', "master's", 'ms', 'm.s.', 'msc', 'm.sc.', 'graduate degree']
clearance_terms = ['polygraph', 'clearance', 'secret', 'top secret', 'ts/sci', 'sci']
attestation_terms = ['certify', 'certifies', 'certification', 'attest', 'attestation',
                     'consent', 'consents', 'agree', 'agreement', 'terms', 'conditions',
                     'policy', 'acknowledge', 'acknowledgement', 'acknowledgment',
                     'authorize', 'authorise', 'authorization', 'authorisation',
                     'background check', 'drug test', 'drug screen', 'drug screening',
                     'accurate', 'accuracy', 'true and complete', 'eligible', 'eligibility',
                     'citizen', 'citizenship', 'clearance', 'i understand', 'i confirm']

# `years_of_experience` is a TOTAL, so it only answers a question that asks for the total.
total_experience_terms = ['years of experience', 'years experience', 'work experience',
                          'working experience', 'professional experience', 'total experience',
                          'overall experience', 'industry experience', 'years of work',
                          'technical experience', 'years of technical', 'engineering experience']
# ...and not when that question is narrowed to one skill: "years of Kubernetes experience",
# "years of experience IN Kubernetes", "experience WITH Python", "how many years USING AWS".
skill_qualifier_terms = ['in', 'with', 'using', 'on']

def work_authorization_answer(label: str, work_location: str = "") -> str | None:
    '''
    The configured answer for a visa / authorization / citizenship question, else `None`.
    Three distinct questions, and a work-visa holder answers them differently:
      "will you require sponsorship / a new or transferred visa" -> `require_visa`      Yes
      "are you legally authorized to work here"                  -> `legally_authorized` Yes
      "what is your citizenship status"                          -> `us_citizenship`     a status
    Order matters. Sponsorship first: "sponsor a new U.S. work visa or work authorization"
    is a sponsorship question, not an authorization one. Authorization before citizenship:
    "are you a citizen or otherwise legally authorized to work" is a Yes/No question.

    `require_visa` and `legally_authorized` describe your own `country`. For another country,
    named in the question or else the job's location, you need sponsorship and are not
    authorized; both settings used to be given for every country in the world.
    '''
    abroad = asks_abroad(label, work_location, country)
    needs_visa = 'Yes' if abroad else require_visa
    authorized = 'No' if abroad else legally_authorized
    if find_bad_word(label, visa_terms + authorization_terms) and not_yes_or_no.search(label): return None
    if find_bad_word(label, visa_terms):
        # "Can you work here WITHOUT sponsorship?" is the opposite question.
        if re.search(r"(?:\bwithout\b|\bnot\b.{0,30}\b(?:require|need)).{0,60}\b(?:sponsor|visa)", label): return 'Yes' if (needs_visa, authorized) == ('No', 'Yes') else 'No'
        # "We cannot sponsor visas. Is that OK?" and "Do you hold a B1 visa?" ask something else.
        if asks_about_need.search(label): return needs_visa
        return None
    if find_bad_word(label, authorization_terms):
        return needs_visa if re.search(r"\b(?:require|need)\b.{0,20}work (?:permit|authori[sz]ation)", label) else authorized
    # `us_citizenship` is a status for US applications, not an answer to "Are you an Indian citizen?".
    if find_bad_word(label, citizenship_terms) and countries_in(label) <= {'united states'}: return us_citizenship
    return None


def saved_answer(question: str, work_location: str) -> str | None:
    '''
    The answer bank's answer, unless this job's country changes it: "Do you need sponsorship?" is
    saved for jobs at home and must not be reused for a job in another country.
    '''
    label = question.lower()
    if find_bad_word(label, visa_terms + authorization_terms) and not countries_in(label) \
            and asks_abroad(label, work_location, country) and work_authorization_answer(label, work_location) is not None:
        return None
    return answer_from_question_bank(question)


def match_answer_to_option(answer: str | None, option_texts: list[str]) -> int | None:
    '''
    Index of the option that honestly carries `answer`, else `None`. One mapper, called by
    both the `<select>` and the radio branch of `answer_questions`, so a fix lands in both.

    Whole words only, in both directions. `'no' in lower_answer` fired on "**No**n-citizen
    allowed to work..." and answered "are you legally authorized to work" with "No";
    `low_phrase in low_option` then let the option "No" match nearly any text. Same bug
    class as `'state'` in "United States" and `'java'` in "JavaScript": same fix,
    `find_bad_word`. `None` means no honest match - the caller must leave the control
    alone, never fall back to the first option.
    '''
    if not usable_answer('', answer): return None
    if is_number(answer): return option_for_number(answer, option_texts)
    want_negative = None            # None = the answer has no Yes/No polarity
    if find_bad_word(answer, decline_terms):
        candidate_phrases = ["Decline", "not wish", "don't wish", "Prefer not", "not want",
                             "Choose NOT", "not to identify", "not to specify", "not to answer"]
    elif find_bad_word(answer, ['yes']):
        candidate_phrases = ["Yes", "Agree", "I do", "I have"]
        want_negative = False
    elif find_bad_word(answer, ['no']):
        candidate_phrases = ["No", "Disagree", "I don't", "I do not"]
        want_negative = True
    else:
        candidate_phrases = [answer, answer.lower(), answer.upper(),
                             ''.join(ch for ch in answer if ch.isalnum())]
    for phrase in candidate_phrases:
        for i, option in enumerate(option_texts):
            if not (find_bad_word(option, [phrase]) or find_bad_word(phrase, [option])):
                continue
            # A Yes must never land on a negated option and vice versa:
            # "I do" is a whole-word prefix of "I do not wish to answer".
            if want_negative is not None and want_negative != (find_bad_word(option, negation_terms) is not None):
                continue
            return i
    return None


def match_eeo_option(question: str, answer: str | None, option_texts: list[str]) -> int | None:
    '''
    Veteran / disability questions word their options as sentences ("I am not a protected
    veteran", "No, I do not have a disability...", "I prefer not to specify"), so a plain
    "No" matches nothing and the required question blocked the form. A "No" maps to the
    option that denies the status, else to the decline option; any other answer is left alone.
    '''
    if not label_has(question.lower(), 'veteran', 'protected', 'disability', 'disabled', 'handicapped'): return None
    if not answer or not find_bad_word(answer, ['no']): return None
    for phrases in (("not a protected", "not a veteran", "not a disabled", "do not have", "don't have", "have not had", "no, i"),
                    ("prefer not", "don't wish", "do not wish", "decline", "not to specify", "not to answer")):
        for i, option in enumerate(option_texts):
            if any(phrase in option.lower() for phrase in phrases): return i
    return None


def personal_status_answer(label: str, option_texts: list[str]) -> str | None:
    '''
    The configured gender, ethnicity, veteran or disability answer when `label` asks for it,
    else None. One function for dropdowns and radio buttons, so both know all four.
    '''
    if label_has(label, 'veteran', 'protected'): return veteran_status or None
    if label_has(label, 'disability', 'disabled', 'handicapped'): return disability_status or None
    if label_has(label, 'gender', 'sex'): return gender or None
    if not ethnicity or not label_has(label, 'race', 'races', 'racial', 'ethnicity', 'ethnicities', 'ethnic', 'hispanic', 'latino'): return None
    if find_bad_word(ethnicity, decline_terms): return ethnicity
    if any(option.strip().lower() == 'yes' for option in option_texts):     # "Are you Hispanic or Latino?"
        return ('Yes' if ethnicity == 'Hispanic/Latino' else 'No') if label_has(label, 'hispanic', 'latino') else None
    for option in option_texts:
        words = option.strip().lower()
        if ethnicity == 'Other': found = words.startswith(('other', 'some other'))
        # "White (Not Hispanic or Latino)" is not the Hispanic option.
        elif ethnicity == 'Hispanic/Latino': found = words.startswith(('hispanic', 'latino', 'latina', 'latinx'))
        else: found = find_bad_word(option, [ethnicity]) is not None
        if found: return option
    return None


# Function to check for Blacklisted words in About Company
class BlacklistedCompany(ValueError):
    '''About Company contains one of `about_company_bad_words`.'''


def read_posted_text() -> str | None:
    '''"Reposted 2 weeks ago" from the open job's header ("India · Reposted 2 weeks ago · 40 applicants"),
    never from the list of results, where every card has such a line too.'''
    return driver.execute_script(r"""
        const ago = /(Reposted\s+)?\d+\s+(second|minute|hour|day|week|month|year)s?\s+ago/i;
        for (const e of document.querySelectorAll('p, span, div.job-details-jobs-unified-top-card__primary-description-container')) {
            if (e.closest("[componentkey^='job-card-component-ref-'], [data-occludable-job-id]")) continue;
            const text = e.textContent, found = text.length < 300 && text.includes('·') && text.match(ago);
            if (found) return found[0];
        }
        return null;""")


def find_about_company(job_id: str) -> WebElement:
    '''The "About the company" section. It loads after the description, so wait for its text.'''
    section = f"[componentkey='JobDetails_AboutTheCompany_{job_id}'], .jobs-company__box"
    return WebDriverWait(driver, 6).until(lambda d: next(
        (e for e in d.find_elements(By.CSS_SELECTOR, section) if (e.get_attribute("textContent") or "").strip()), None))


def check_blacklist(rejected_jobs: set, job_id: str, company: str, blacklisted_companies: set) -> tuple[set, set]:
    '''Raises `BlacklistedCompany` for a bad word; any other exception only means the
    section could not be read. A plain ValueError used to mean both, so every job whose
    top card had a new class name was skipped as "blacklisted".'''
    about_company_org = find_about_company(job_id)
    scroll_to_view(driver, about_company_org)
    # textContent also holds what is hidden behind "… more".
    about_company_org = f'{company}\n{about_company_org.get_attribute("textContent")}'
    about_company = about_company_org.lower()
    skip_checking = False
    for word in about_company_good_words:
        if word.lower() in about_company:
            print_lg(f'Found the word "{word}". So, skipped checking for blacklist words.')
            skip_checking = True
            break
    if not skip_checking:
        word = find_bad_word(about_company_org, about_company_bad_words)
        if word:
            rejected_jobs.add(job_id)
            blacklisted_companies.add(company)
            raise BlacklistedCompany(f'\n"{about_company_org}"\n\nContains "{word}".')
    buffer(click_gap)
    return rejected_jobs, blacklisted_companies



# Function to extract years of experience required from About Job
def extract_years_of_experience(text: str) -> int:
    # Extract all patterns like '10+ years', '5 years', '3-5 years', etc.
    matches = re.findall(re_experience, text)
    if len(matches) == 0: 
        print_lg(f'\n{text}\n\nCouldn\'t find experience requirement in About the Job!')
        return 0
    return max([int(match) for match in matches if int(match) <= 12], default=0)



def get_job_description(
) -> tuple[
    str | Literal['Unknown'],
    int | Literal['Unknown'],
    bool,
    str | None,
    str | None
    ]:
    '''
    # Job Description
    Function to extract job description from About the Job.
    ### Returns:
    - `jobDescription: str | 'Unknown'`
    - `experience_required: int | 'Unknown'`
    - `skip: bool`
    - `skipReason: str | None`
    - `skipMessage: str | None`
    '''
    # Initialise every return value before the try, so an early failure (e.g. the
    # description element not being found) can never leave them unbound.
    jobDescription = "Unknown"
    experience_required = "Unknown"
    skip = False
    skipReason = None
    skipMessage = None
    try:
        found_masters = 0
        # LinkedIn has replaced jobs-box__html-content in the current detail
        # pane. Prefer semantic containers so this works across both layouts.
        description_candidates = (
            # Current layout. Only the clicked job's details are rendered, so this is unique.
            "//*[starts-with(@componentkey, 'JobDetails_AboutTheJob_')]//*[@data-testid='expandable-text-box']",
            "//*[starts-with(@componentkey, 'JobDetails_AboutTheJob_')]",
            "//div[@id='job-details']",
            "//div[contains(@class, 'jobs-description__content')]",
            "//div[contains(@class, 'jobs-box__html-content')]",
            "//section[.//*[self::h2 or self::h3][contains(translate(normalize-space(.), "
            "'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'about the job')]]",
        )
        description_element = None
        description_text = ""
        for xpath in description_candidates:
            for element in driver.find_elements(By.XPATH, xpath):
                if not element.is_displayed(): continue
                description_element = element
                # innerText includes the part hidden behind "Show more"; .text only the visible lines.
                description_text = (element.get_attribute("innerText") or element.text or "").strip()
                if description_text: break
            if description_text: break
        if not description_element:
            # Layout-independent fallback: the smallest block under the "About the job"
            # heading that holds a real body of text.
            description_element = driver.execute_script(r"""
                const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                for (let n; (n = walker.nextNode());) {
                    if (!/^\s*About the job\s*$/i.test(n.nodeValue)) continue;
                    for (let e = n.parentElement, i = 0; e && i < 6; e = e.parentElement, i++)
                        if (e.textContent.trim().length > 200) return e;
                }
                return null;""")
            if description_element:
                description_text = (description_element.get_attribute("textContent") or "").strip()
        if not description_element:
            raise NoSuchElementException("LinkedIn job description panel was not found")
        if not description_text:
            # Leave jobDescription as "Unknown" so the except below skips the job: an empty
            # string used to count as "read", and the bad-word filters ran on nothing.
            raise NoSuchElementException("LinkedIn job description panel was empty")
        jobDescription = description_text
        jobDescriptionLow = jobDescription.lower()
        bad_word = find_bad_word(jobDescription, bad_words)
        if bad_word:
            skipMessage = f'\n{jobDescription}\n\nContains bad word "{bad_word}". Skipping this job!\n'
            skipReason = "Found a Bad Word in About Job"
            skip = True
        # Sponsorship, tier 1: only what THIS posting says. Offers are checked FIRST and an
        # offer always wins, because real postings say both - "we do not require you to have
        # sponsorship ... we will sponsor H-1B transfers" is an offer, not a refusal. Whole
        # phrases via find_bad_word, so "sponsorship of our annual conference" is not one
        # either. Silence means APPLY by default: silence is not a refusal, and most postings
        # are silent. That is a default, not a law - this bot is built to run until LinkedIn's
        # daily Easy Apply cap fires (dailyEasyApplyLimitReached), so applications are
        # RATIONED: a wrong apply costs a slot, a wrong skip costs a slot's worth of chance.
        # Both errors are the same currency, which is why the third state is a user setting
        # and not a hardcoded choice - see skip_jobs_without_sponsorship. It stays OFF by
        # default because recall is worst for the seed/Series-A companies most likely to be
        # silent yet sponsor.
        # ponytail: JD text only. Whether the EMPLOYER has ever sponsored (tier 2, the DOL
        # LCA index) is deliberately not built here - absence from that data is not evidence.
        if (not skip and require_visa == "Yes" and skip_non_sponsoring_jobs
                and not find_bad_word(jobDescription, sponsorship_offered_phrases)):
            no_sponsorship = find_bad_word(jobDescription, sponsorship_unavailable_phrases)
            if no_sponsorship:
                skipMessage = f'\n{jobDescription}\n\nSays "{no_sponsorship}" and offers no sponsorship. Skipping this job!\n'
                skipReason = f'Job description excludes visa sponsorship ("{no_sponsorship}")'
                skip = True
            elif skip_jobs_without_sponsorship:
                skipMessage = f'\n{jobDescription}\n\nSays nothing either way about sponsorship. Skipping this job (strict mode)!\n'
                skipReason = "Job description is silent on visa sponsorship (not a refusal)"
                skip = True
        # Whole words: substring 'clearance' matched "clearance sale" and 'secret' matched
        # "secretary", skipping jobs that had nothing to do with a clearance. Same bug class
        # find_bad_word() was written for.
        if not skip and security_clearance == False and find_bad_word(jobDescriptionLow, clearance_terms):
            skipMessage = f'\n{jobDescription}\n\nFound "Clearance" or "Polygraph". Skipping this job!\n'
            skipReason = "Asking for Security clearance"
            skip = True
        if not skip:
            if did_masters and find_bad_word(jobDescriptionLow, masters_terms):
                print_lg(f'Found the word "master" in \n{jobDescription}')
                found_masters = 2
            experience_required = extract_years_of_experience(jobDescription)
            if current_experience > -1 and experience_required > current_experience + found_masters:
                skipMessage = f'\n{jobDescription}\n\nExperience required {experience_required} > Current Experience {current_experience + found_masters}. Skipping this job!\n'
                skipReason = "Required experience is high"
                skip = True
    except Exception as e:
        if jobDescription == "Unknown":
            # We never read the description, so the bad words, security clearance and
            # experience filters never ran.
            # Applying anyway is deliberate: the description filters are best-effort.
            logger.warning("Unable to extract job description, applying without the description filters. %s", str(e).splitlines()[0])
        else:
            experience_required = "Error in extraction"
            logger.warning("Unable to extract years of experience required! %s", e)
    return jobDescription, experience_required, skip, skipReason, skipMessage
        


# Function to upload resume
def upload_resume(modal: WebElement, resume: str) -> tuple[bool, str]:
    try:
        modal.find_element(By.NAME, "file").send_keys(os.path.abspath(resume))
        return True, os.path.basename(default_resume_path)
    except: return False, "Previous resume"

numeric_question_terms = ['how many', 'how much', 'how soon', 'how long', 'years', 'year', 'months', 'month',
                          'days', 'number', 'experience', 'rate', 'score', 'percentage', 'cgpa', 'gpa']
yes_no_question_starts = ('do ', 'does ', 'did ', 'are ', 'is ', 'have ', 'has ', 'can ', 'could ',
                          'will ', 'would ', 'should ', 'were ', 'was ', 'may ', 'okay ', 'ok ')


def clear_field(field: WebElement) -> None:
    '''
    Empty a text input / textarea so typing REPLACES its value. LinkedIn's inputs are React
    controlled: Selenium's clear() changes the DOM value without the input event, React puts
    the old value back, and the next keystrokes were appended ("9999999999" twice).
    Select-all + Backspace are real key events, so React sees them.
    '''
    try: field.clear()
    except Exception: pass
    try:
        if field.get_attribute("value"):
            field.send_keys(Keys.CONTROL, "a")
            field.send_keys(Keys.BACKSPACE)
    except Exception: pass
    try:
        if field.get_attribute("value"):
            # Last resort: React's own value setter plus the event it listens to.
            driver.execute_script('''
                const el = arguments[0];
                const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
                Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, '');
                el.dispatchEvent(new Event('input', {bubbles: true}));''', field)
    except Exception: pass


def fill_field(field: WebElement, answer: str) -> None:
    '''Replace the field's value with `answer`; leaves it alone if it already holds it.'''
    answer = str(answer or "")
    try:
        if (field.get_attribute("value") or "") == answer: return
    except Exception: pass
    clear_field(field)
    try: human_type(field, answer)
    except ElementNotInteractableException:
        # Covered or off-screen input: scroll to it once, else set it the way React expects.
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", field)
            human_type(field, answer)
        except ElementNotInteractableException:
            driver.execute_script('''
                const el = arguments[0];
                const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
                Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, arguments[1]);
                el.dispatchEvent(new Event('input', {bubbles: true}));
                el.dispatchEvent(new Event('change', {bubbles: true}));''', field, answer)
            return
    try:
        typed = field.get_attribute("value") or ""
        if typed and typed != answer:
            # Wrong value (e.g. the old one came back and ours was appended): once more.
            clear_field(field)
            human_type(field, answer)
    except Exception: pass


def is_number(text) -> bool:
    return bool(re.fullmatch(r'\s*\d+(?:[.,]\d+)*\s*', str(text or '')))


def field_shows_error(question: WebElement) -> bool:
    '''True when LinkedIn shows a validation error under this question.'''
    try: text = (question.text or '').lower()
    except Exception: return False
    return any(marker in text for marker in ('invalid input', 'enter a whole number', 'enter a decimal number',
                                              'enter a valid', 'must be a number', 'larger than', 'smaller than'))


def is_numeric_question(label: str) -> bool:
    label = label.lower().strip()
    if label.startswith(yes_no_question_starts) and not label.startswith(('how',)):
        # "Do you have 2+ years of Python?" is a yes/no question, not a number.
        return False
    return find_bad_word(label, numeric_question_terms) is not None


def fallback_answer(label: str, options: list[str] | None = None) -> str | None:
    '''
    The answer of last resort (`fallback_yes_and_1`): "1" for a number question, "Yes" for
    a yes/no question. With `options` (radio / dropdown) it returns the matching option text,
    or None when no option fits - a "Yes" is never forced onto e.g. a gender dropdown.
    '''
    if not globals().get("fallback_yes_and_1", False): return None
    label = clean_label(label)
    # The question itself says what to pick ("SELECT NO: you understand this is equity-only...").
    instructed = re.search(r'\b(?:select|choose|answer|mark|click)\s+["\']?(yes|no)\b', label, re.IGNORECASE)
    if options is not None:
        real_options = [o for o in options if o.strip() and o.strip().lower() != "select an option"]
        # Work-experience date dropdowns ("Month" / "Year", no label): January of last year.
        lowered = [o.strip().lower() for o in real_options]
        if "january" in lowered and "december" in lowered:
            return real_options[lowered.index("january")]
        last_year = str(datetime.now().year - 1)
        if last_year in lowered and sum(is_number(o) for o in real_options) >= 5:
            return real_options[lowered.index(last_year)]
        candidates = ["1", "Yes"] if is_numeric_question(label) else ["Yes", "1"]
        if instructed: candidates = [instructed.group(1).capitalize()]
        for candidate in candidates:
            matched = match_answer_to_option(candidate, real_options)
            if matched is not None: return real_options[matched]
        return None
    if instructed: return instructed.group(1).capitalize()
    # "Rate yourself on DSA (1-10)": 1 is the worst score, not a safe default.
    if re.search(r'\b(?:rate|rating|scale)\b|out of\s*(?:5|10)\b', label, re.IGNORECASE):
        return "4" if re.search(r'out of\s*5\b|\b1\s*-\s*5\b|\b5\s*point', label, re.IGNORECASE) else "8"
    if is_numeric_question(label): return "1"
    if label.lower().startswith(yes_no_question_starts): return "Yes"
    return None


def normalise_numeric_ai_answer(question: str, answer: str) -> str:
    '''Keep numeric form answers valid when a model adds words around the number.'''
    if not answer or not is_numeric_question(question) or not (needs_a_number(question) or label_has(question.lower(), 'years', 'months', 'count')):
        return answer
    match = re.search(r'\d+(?:\.\d+)?', answer)
    return match.group(0) if match else answer


def resume_binary_answer(question: str, options: list[str]) -> str | None:
    '''
    A yes/no question that the settings answer for certain. Only the Master's degree one is left:
    finding "engineering" in the resume said Yes to every question with the word "degree", also
    "Do you have a Master's degree?".
    '''
    yes_option = next((option for option in options if label_has(option.lower(), 'yes')), None)
    no_option = next((option for option in options if label_has(option.lower(), 'no')), None)
    if yes_option and no_option and asks_masters(question): return yes_option if did_masters else no_option
    return None


def keeps_an_old_guess(label: str, prefilled: str | None) -> bool:
    '''
    LinkedIn fills in what was answered on earlier applications, which includes the old "Yes" and
    "1" guesses. With `overwrite_previous_answers` on, such a value may not be sent when there is
    no answer to replace it. Profile details ("Email address", "Company") are not guesses.
    '''
    if not overwrite_previous_answers or usable_answer('', prefilled) is None: return False
    label = label.lower()
    if label_has(label, 'email', 'phone', 'mobile'): return False
    return '?' in label or asks_yes_or_no(label) or len(label.split()) >= 5 or label_has(label, 'experience', 'years', 'ctc', 'salary')


# Function to answer the questions for Easy Apply
def answer_questions(modal: WebElement, questions_list: set, work_location: str, job_description: str | None = None ) -> set:
    # Get all questions from the page
     
    # Old form: `data-test-form-element` containers. Current form: no hook at all, see
    # `form_question_elements`.
    all_questions = form_question_elements(modal)
    # Per-pass, not cumulative: the caller compares consecutive passes to spot a stall.
    unanswered_questions.clear()
    unverified_answers.clear()
    if work_location and work_location != "Unknown":        # "Can you work from this location?"
        job_description = f"Job location: {work_location}\n{job_description or ''}"
    # all_list_questions = modal.find_elements(By.XPATH, ".//div[@data-test-text-entity-list-form-component]")
    # all_single_line_questions = modal.find_elements(By.XPATH, ".//div[@data-test-single-line-text-form-component]")
    # all_questions = all_questions + all_list_questions + all_single_line_questions

    for Question in all_questions:
        # Only the typeahead text inputs need the follow-up ARROW_DOWN + ENTER. It used to be
        # set inside the text branch alone and read from the textarea branch, so any form with
        # a textarea and no earlier text input died with UnboundLocalError.
        do_actions = False
        # Check if it's a select Question
        select = try_xp(Question, ".//select", False)
        if select:
            label_org = "Unknown"
            try:
                label = Question.find_element(By.TAG_NAME, "label")
                # Old form wraps the text in a <span>; the current one in a <div>.
                spans = label.find_elements(By.TAG_NAME, "span")
                label_org = clean_label(spans[0].text if spans else label.text) or "Unknown"
            except: pass
            if label_org == "Unknown":
                try: label_org = clean_label(select.get_attribute("aria-label")) or "Unknown"
                except: pass
            # No default answer. `answer = 'Yes'` here meant an unclassified dropdown -
            # "Do you have an active security clearance?" - was answered Yes and submitted,
            # the same defect already removed from the radio branch below.
            answer = None
            label = label_org.lower()
            select = Select(select)
            selected_option = select.first_selected_option.text
            optionsText = []
            options = '"List of phone country codes"'
            if label != "phone country code":
                optionsText = [option.text for option in select.options]
                options = "".join([f' "{option}",' for option in optionsText])
            prev_answer = selected_option
            # The current form's placeholder is an empty hidden option, not "Select an option".
            if overwrite_previous_answers or selected_option.strip() in ("", "Select an option"):
                # Pick a sensible answer for the dropdown from the question label.
                # Whole words only, and work authorization first: "Are you currently legally
                # authorized to work in the United States?" contains "state" and used to be
                # answered with the state of residence.
                auth_answer = work_authorization_answer(label, work_location)
                if auth_answer is not None:
                    answer = auth_answer
                elif label_has(label, 'phone') and label_has(label, 'code') and not prev_answer.strip():
                    # Required on the current form and left empty: options read "India (+91)".
                    optionsText = [option.text for option in select.options]
                    answer = next((name for name in (country, search_location) if match_answer_to_option(name, optionsText) is not None), None)
                elif label_has(label, 'email', 'phone'):
                    # The only options are the user's own addresses / numbers.
                    answer = prev_answer if prev_answer.strip() else next((o.text for o in select.options if o.text.strip()), None)
                elif (status := personal_status_answer(label, optionsText)) is not None:
                    answer = status
                elif label_has(label, 'proficiency') and label_has(label, 'english'):
                    answer = 'Professional'
                elif label_has(label, 'location', 'city', 'state', 'country') and not asks_yes_or_no(label):
                    if label_has(label, 'country'):
                        answer = country
                    elif label_has(label, 'state'):
                        answer = state
                    elif label_has(label, 'city'):
                        answer = current_city if current_city else work_location
                    else:
                        answer = work_location
                # 1. question_answers.csv wins over everything.
                bank_answer = saved_answer(label_org, work_location)
                if bank_answer is not None:
                    answer = bank_answer
                if answer is None:
                    answer = resume_binary_answer(label_org, optionsText)
                # 2. AI, aiming for the strongest answer for this role.
                if answer is None and use_AI and aiClient:
                    ai_options = [option for option in optionsText if option.strip().lower() != "select an option"]
                    if ai_options:
                        try:
                            answer = answer_question(
                                aiClient, label_org, options=ai_options,
                                question_type="single_select", job_description=job_description,
                                user_information_all=ai_user_information) or None
                        except Exception as e:
                            logger.warning("Failed to get AI answer for select question! %s", e)
                guessed = False
                try:
                    if usable_answer(label_org, answer) is None: raise NoSuchElementException(label_org)
                    select.select_by_visible_text(answer)
                except NoSuchElementException:
                    # The exact text isn't an option; map our answer onto the nearest option.
                    matched = match_answer_to_option(answer, optionsText)
                    if matched is None: matched = match_eeo_option(label_org, answer, optionsText)
                    if matched is None:
                        # 3. Last resort: "Yes" / "1" when such an option exists.
                        fallback = fallback_answer(label_org, optionsText)
                        if fallback is not None:
                            print_lg(f'No CSV/AI answer for "{label_org}". Using fallback "{fallback}".')
                            matched, guessed = optionsText.index(fallback), True
                    if matched is not None:
                        select.select_by_visible_text(optionsText[matched])
                        answer = optionsText[matched]
                    else:
                        # Nothing fits. Leave the dropdown alone so LinkedIn blocks Next and the
                        # failed-question path (pause, else skip the job) takes over.
                        print_lg(f'No option matched "{answer or "a configured answer"}" for "{label_org}". Leaving it unanswered instead of guessing.')
                        answer, guessed = prev_answer, True
                        randomly_answered_questions.add((f'{label_org} [ {options} ]', "select"))
                        unanswered_questions.add(f'{label_org} [ {options} ]')
                        if keeps_an_old_guess(label_org, prev_answer): unverified_answers.add(label_org)
                if bank_answer is None or guessed: record_question_for_review(label_org, "" if guessed else answer, "select")
            else: answer = prev_answer
            questions_list.add((f'{label_org} [ {options} ]', answer, "select", prev_answer))
            continue
        
        # Check if it's a radio Question
        radio = try_xp(Question, './/fieldset[@data-test-form-builder-radio-button-form-component="true"]', False)
        if not radio and str(getattr(Question, "tag_name", "")).lower() == "fieldset" and Question.find_elements(By.XPATH, ".//input[@type='radio']"):
            radio = Question     # current form: a plain <fieldset> of radios
        if radio:
            prev_answer = None
            label = try_xp(radio, './/span[@data-test-form-builder-radio-button-form-component__title]', False)
            if label:
                try: label = find_by_class(label, "visually-hidden", 2.0)
                except: pass
                label_org = label.text
            else:
                # Current form: no title element; every radio carries the question as aria-label.
                legend = try_xp(radio, './/legend', False)
                first_radio = try_xp(radio, ".//input[@type='radio']", False)
                label_org = clean_label(legend.text if legend else "") or \
                            clean_label(first_radio.get_attribute("aria-label") if first_radio else "") or clean_label(radio.text)
            label_org = clean_label(label_org) or "Unknown"
            # No default answer. `answer = 'Yes'` here meant an unclassified label - "Do you
            # have an active security clearance?", "Are you a US citizen?" - was submitted as
            # a Yes on a real application.
            answer = None
            label = label_org.lower()

            # The bare question, for the CSV lookup, AI and the review file. `label_org` gets
            # the option list appended below, and "rstrip(' [ ')" never removed it, so radio
            # questions could not match a row in question_answers.csv.
            question_text = label_org
            label_org += ' [ '
            options = radio.find_elements(By.TAG_NAME, 'input')
            options_labels = []
            option_texts = []       # visible label text only: the "<value>" suffix is a urn
            
            for option in options:
                id = option.get_attribute("id")
                option_label = try_xp(radio, f'.//label[@for="{id}"]', False)
                # Current form: the <label> is empty and the option text ("Yes") is a sibling <p>;
                # the input's aria-label is the QUESTION, so it is only the last resort.
                option_text = clean_label(option_label.text if option_label else "") or \
                              clean_label(nearest_text(option, radio)) or clean_label(option.get_attribute("aria-label"))
                option_texts.append(option_text)
                options_labels.append( f'"{option_text or "Unknown"}"<{option.get_attribute("value")}>' ) # Saving option as "label <value>"
                if option.is_selected(): prev_answer = options_labels[-1]
                label_org += f' {options_labels[-1]},'

            if overwrite_previous_answers or prev_answer is None:
                auth_answer = work_authorization_answer(label, work_location)
                if auth_answer is not None: answer = auth_answer
                elif (status := personal_status_answer(label, option_texts)) is not None: answer = status
                bank_answer = saved_answer(question_text, work_location)
                if bank_answer is not None:
                    answer = bank_answer
                if answer is None:
                    answer = resume_binary_answer(question_text, option_texts)
                if answer is None and use_AI and aiClient and option_texts:
                    try:
                        answer = answer_question(
                            aiClient, question_text, options=option_texts,
                            question_type="single_select", job_description=job_description,
                            user_information_all=ai_user_information) or None
                    except Exception as e:
                        logger.warning("Failed to get AI answer for radio question! %s", e)
                guessed = False
                foundOption = try_xp(radio, f".//label[normalize-space()='{answer}']", False) if answer else False
                if foundOption:
                    actions.move_to_element(foundOption).click().perform()
                    chosen_text = answer
                else:
                    matched = match_answer_to_option(answer, option_texts)
                    if matched is None: matched = match_eeo_option(question_text, answer, option_texts)
                    if matched is None:
                        # Last resort: "Yes" (or "1") when the group has such an option.
                        fallback = fallback_answer(question_text, option_texts)
                        if fallback is not None:
                            print_lg(f'No CSV/AI answer for "{question_text}". Using fallback "{fallback}".')
                            matched, guessed = option_texts.index(fallback), True
                    if matched is None:
                        # Never pick blindly: `options[0]` clicked whatever LinkedIn rendered
                        # first. Leave the group untouched so the stall guard skips the job.
                        print_lg(f'No option matched "{answer}" for "{label_org} ]". Leaving it unanswered instead of guessing.')
                        answer, guessed = prev_answer, True
                        randomly_answered_questions.add((f'{label_org} ]',"radio"))
                        unanswered_questions.add(f'{label_org} ]')
                        if keeps_an_old_guess(question_text, prev_answer): unverified_answers.add(question_text)
                    else:
                        try: actions.move_to_element(options[matched]).click().perform()
                        except WebDriverException: pass
                        # The current form's radio inputs are visually hidden, so a mouse click at
                        # their position can land on a neighbour and select nothing. Verify.
                        try:
                            if not options[matched].is_selected():
                                driver.execute_script("arguments[0].click();", options[matched])
                        except (AttributeError, WebDriverException): pass
                        answer = options_labels[matched]
                    chosen_text = option_texts[matched] if matched is not None else ""
                if bank_answer is None or guessed:
                    record_question_for_review(question_text, "" if guessed else chosen_text, "radio")
            else: answer = prev_answer
            questions_list.add((label_org+" ]", answer, "radio", prev_answer))
            continue
        
        # Check if it's a text question
        text = try_xp(Question, ".//input[@type='text']", False) or \
               try_xp(Question, ".//input[@type='tel' or @type='number' or @type='email' or @type='url' or not(@type)]", False)
        if text:
            label = try_xp(Question, ".//label[@for]", False)
            try: label = label.find_element(By.CLASS_NAME,'visually-hidden')
            except: pass
            # Current form: many inputs have no <label>; the question is their aria-label.
            label_org = clean_label(label.text if label else "") or clean_label(text.get_attribute("aria-label")) or "Unknown"
            answer = "" # years_of_experience
            label = label_org.lower()

            prev_answer = text.get_attribute("value")
            # LinkedIn rejected the current value ("Invalid input"/"Enter a whole number"):
            # e.g. a CSV answer "Negotiable" typed into a number-only field. Re-answer it with
            # a number instead of looping on Next until the attempt ceiling.
            rejected = bool(prev_answer) and not is_number(prev_answer) and field_shows_error(Question)
            if rejected: print_lg(f'LinkedIn rejected "{prev_answer}" for "{label_org}". Answering with a number instead.')
            if not prev_answer or overwrite_previous_answers or rejected:
                auth_answer = work_authorization_answer(label, work_location)
                foreign_pay = asks_foreign_pay(label_org, work_location, country)
                pay = pay_question(label)
                if auth_answer is not None: answer = auth_answer
                elif foreign_pay: print_lg(f'"{label_org}" asks for pay in another currency than your settings.')
                # A yes/no question is not asking for the value it mentions: "Are you fine with
                # our Pune location?" was answered with the user's own city.
                elif asks_yes_or_no(label): answer = ""
                elif pay:
                    answer = {('current', 'month'): current_ctc_monthly, ('current', 'lakh'): current_ctc_lakhs, ('current', 'year'): current_ctc,
                              ('expected', 'month'): desired_salary_monthly, ('expected', 'lakh'): desired_salary_lakhs, ('expected', 'year'): desired_salary}[pay]
                    if expected_stipend and pay == ('expected', 'month') and label_has(label, 'stipend'): answer = str(expected_stipend)
                elif label_has(label, 'experience', 'years'):
                    # Only the total. "How many years of Kubernetes experience do you have?"
                    # and "...experience with Python?" ask about ONE skill, and the user's
                    # total is a false answer to those - leave them for config/questions.py.
                    if find_bad_word(label, total_experience_terms) and not find_bad_word(label, skill_qualifier_terms):
                        answer = years_of_experience
                elif label_has(label, 'phone', 'mobile'): answer = phone_number
                elif label_has(label, 'street'): answer = street
                elif label_has(label, 'email'):
                    # "Email address" contains the whole word "address", so without this guard it
                    # falls through below and types the user's CITY into the email box. There is no
                    # email value in config/personals.py, so leave it for LinkedIn's own prefill
                    # rather than guessing. ponytail: add `email` to personals.py to answer it.
                    print_lg(f'No configured answer for the email question "{label_org}". Leaving LinkedIn\'s own value in place.')
                elif label_has(label, 'city', 'location', 'address'):
                    answer = current_city if current_city else work_location
                    do_actions = True
                elif label_has(label, 'signature'): answer = full_name # 'signature' in label or 'legal name' in label or 'your name' in label or 'full name' in label: answer = full_name     # What if question is 'name of the city or university you attend, name of referral etc?'
                elif label_has(label, 'name', 'surname'):
                    if label_has(label, 'full'): answer = full_name
                    elif label_has(label, 'first') and not label_has(label, 'last'): answer = first_name
                    elif label_has(label, 'middle') and not label_has(label, 'last'): answer = middle_name
                    elif label_has(label, 'last', 'surname') and not label_has(label, 'first'): answer = last_name
                    elif label_has(label, 'employer'): answer = recent_employer
                    # "Name of your college", "Manager's name", "Referral name" ask for another name.
                    elif len(label.split()) <= 4 and not re.search(r"\bof\b|'s\b|company|college|universit|school|institut|refer|manager|father|mother|spouse|relative|contact|project|user", label): answer = full_name
                elif label_has(label, 'notice'):
                    if label_has(label, 'month', 'months', 'monthly'):
                        answer = notice_period_months
                    elif label_has(label, 'week', 'weeks', 'weekly'):
                        answer = notice_period_weeks
                    else: answer = notice_period
                elif label_has(label, 'linkedin'): answer = linkedIn
                elif label_has(label, 'website', 'blog', 'portfolio', 'link', 'links'): answer = website
                elif label_has(label, 'scale of 1-10'): answer = confidence_level
                elif label_has(label, 'headline'): answer = linkedin_headline
                elif label_has(label, 'hear', 'heard', 'come across') and label_has(label, 'this') and label_has(label, 'job', 'position'): answer = "LinkedIn"
                elif label_has(label, 'state', 'province'): answer = state
                elif label_has(label, 'zip', 'zipcode', 'postal', 'postcode', 'pin code', 'pincode'): answer = zipcode
                elif label_has(label, 'country'): answer = country
                bank_answer = None if foreign_pay else saved_answer(label_org, work_location)
                if bank_answer is not None and not (rejected and not is_number(bank_answer)):
                    answer = bank_answer
                if rejected and not is_number(answer): answer = ""
                answer, guessed = usable_answer(label_org, answer) or "", False
                if answer == "":
                    ai_answer = ""
                    if use_AI and aiClient and not foreign_pay:
                        try:
                            ai_answer = answer_question(aiClient, label_org + (" (answer with a number only)" if rejected else ""), question_type="text", job_description=job_description, user_information_all=ai_user_information, earlier_answers=written_answers)
                            if rejected and not is_number(ai_answer): ai_answer = ""
                        except Exception as e:
                            logger.warning("Failed to get AI answer! %s", e)
                    if isinstance(ai_answer, str) and usable_answer(label_org, ai_answer):
                        answer = normalise_numeric_ai_answer(label_org, ai_answer.strip())
                        print_lg(f'AI answered "{label_org}": "{answer}"')
                    else:
                        guessed = True
                        fallback = "1" if rejected and globals().get("fallback_yes_and_1", False) else fallback_answer(label_org)
                        if fallback is not None:
                            answer = fallback
                            print_lg(f'No CSV/AI answer for "{label_org}". Using fallback "{answer}".')
                        elif prev_answer and not rejected:
                            # overwrite_previous_answers found nothing better: keep LinkedIn's value.
                            answer = prev_answer
                            if keeps_an_old_guess(label_org, prev_answer):
                                unverified_answers.add(label_org)
                                unanswered_questions.add(label_org)
                        else:
                            print_lg(f'No answer for the text question "{label_org}". Leaving it empty - add it to all excels/question_answers.csv.')
                            randomly_answered_questions.add((label_org, "text"))
                            unanswered_questions.add(label_org)
                if bank_answer is None or guessed: record_question_for_review(label_org, "" if guessed else answer, "text")
                fill_field(text, answer)
                if do_actions:
                    sleep(2)
                    actions.send_keys(Keys.ARROW_DOWN)
                    actions.send_keys(Keys.ENTER).perform()
            questions_list.add((label, text.get_attribute("value"), "text", prev_answer))
            continue

        # Check if it's a textarea question
        text_area = try_xp(Question, ".//textarea", False)
        if text_area:
            label = try_xp(Question, ".//label[@for]", False)
            label_org = clean_label(label.text if label else "") or clean_label(text_area.get_attribute("aria-label")) or "Unknown"
            label = label_org.lower()
            answer = ""
            prev_answer = text_area.get_attribute("value")
            if not prev_answer or overwrite_previous_answers:
                if label_has(label, 'summary'): answer = linkedin_summary
                elif label_has(label, 'cover'): answer = cover_letter
                bank_answer = saved_answer(label_org, work_location)
                if bank_answer is not None: answer = bank_answer
                if answer == "":
                    ai_answer, guessed = "", True
                    if use_AI and aiClient:
                        try:
                            ai_answer = answer_question(aiClient, label_org, question_type="textarea", job_description=job_description, user_information_all=ai_user_information, earlier_answers=written_answers)
                        except Exception as e:
                            logger.warning("Failed to get AI answer! %s", e)
                    if ai_answer and isinstance(ai_answer, str) and ai_answer.strip():
                        answer, guessed = ai_answer.strip(), False
                        print_lg(f'AI answered "{label_org}": "{answer}"')
                    elif fallback_answer(label_org) is not None:
                        answer = fallback_answer(label_org)
                        print_lg(f'No CSV/AI answer for "{label_org}". Using fallback "{answer}".')
                    elif prev_answer:
                        answer = prev_answer     # nothing better: keep LinkedIn's value
                        if keeps_an_old_guess(label_org, prev_answer):
                            unverified_answers.add(label_org)
                            unanswered_questions.add(label_org)
                    else:
                        randomly_answered_questions.add((label_org, "textarea"))
                        unanswered_questions.add(label_org)
                    record_question_for_review(label_org, "" if guessed else answer, "textarea")
            else:
                # Not overwriting: the clear-and-type below used to wipe the prefilled text.
                answer = prev_answer
            if answer: written_answers[label_org] = answer
            try:
                fill_field(text_area, answer)
            except StaleElementReferenceException:
                # LinkedIn replaces the textarea after clear(), so reacquire the matching
                # form element before typing the AI response.
                refreshed_text_area = None
                for candidate in form_question_elements(modal):
                    try:
                        candidate_label = clean_label(candidate.find_element(By.XPATH, ".//label[@for]").text)
                        if candidate_label == label_org:
                            refreshed_text_area = candidate.find_element(By.XPATH, ".//textarea")
                            break
                    except (NoSuchElementException, StaleElementReferenceException):
                        continue
                if refreshed_text_area is None:
                    raise
                fill_field(refreshed_text_area, answer)
                text_area = refreshed_text_area
            questions_list.add((label, text_area.get_attribute("value"), "textarea", prev_answer))
            continue

        # Check if it's a checkbox question
        checkbox = try_xp(Question, ".//input[@type='checkbox']", False)
        if checkbox:
            # The "Follow <company>" box is the one benign checkbox on this form, and
            # `follow_company()` already drives it from `follow_companies`. Ticking it here
            # too would fight that setting, so leave it to its one owner.
            if checkbox.get_attribute("id") == "follow-company-checkbox": continue
            label = try_xp(Question, ".//span[@class='visually-hidden']", False) or try_xp(Question, ".//legend", False)
            label_org = clean_label(label.text if label else "") or "Unknown"
            label = label_org.lower()
            answer = try_xp(Question, ".//label[@for]", False)  # Sometimes multiple checkboxes are given for 1 question, Not accounted for that yet
            # Current form: the <label> is empty and the option text sits beside it.
            answer = clean_label(answer.text if answer else "") or clean_label(checkbox.get_attribute("aria-label")) or clean_label(Question.text) or "Unknown"
            if label_org == "Unknown": label_org = answer
            prev_answer = checkbox.is_selected()
            checked = prev_answer
            if not prev_answer:
                bank_answer = answer_from_question_bank(label_org)
                if bank_answer is None:
                    bank_answer = answer_from_question_bank(f'{label_org} {answer}')
                saved_answer_low = (bank_answer or '').strip().lower()
                option_low = answer.strip().lower()
                explicitly_checked = saved_answer_low in {'yes', 'true', 'checked', 'select', 'selected'}
                explicitly_checked = explicitly_checked or (option_low and option_low in saved_answer_low)
                # Work-experience entry: "currently work here" removes the required end date.
                if globals().get("fallback_yes_and_1", False) and bank_answer is None and 'currently work here' in f'{label_org} {answer}'.lower():
                    explicitly_checked = True
                # Never tick a box just because it is there. Every unticked checkbox used to
                # be clicked, which silently agreed to whatever it said: "I certify I am a
                # U.S. citizen", "I consent to a background check", "I agree to the terms".
                # An attestation has no honest default and the rest cannot be classified, so
                # both are left alone and reported, exactly like the radio branch. An explicit
                # CSV match is the user's stored decision and may select an ordinary option.
                term = find_bad_word(f'{label_org} {answer}', attestation_terms)
                # `tick_consent_boxes` is the user agreeing in advance; a saved "No" still wins.
                if tick_consent_boxes and not saved_answer_low and is_plain_consent(label_org, answer):
                    explicitly_checked = True
                    print_lg(f'Ticking the consent box "{label_org} {answer}" (tick_consent_boxes is on).')
                if explicitly_checked and (tick_consent_boxes or not term):
                    # The native <input> is often visually hidden behind a styled label.
                    try: checkbox.click()
                    except (ElementNotInteractableException, ElementClickInterceptedException):
                        driver.execute_script("arguments[0].click();", checkbox)
                    checked = True
                else:
                    blocked = f'{label_org} ([ ] {answer})'
                    print_lg('Not ticking "{}": it {}. Tick it yourself, it is not something to guess.'.format(
                        blocked, f'is an attestation or consent ("{term}")' if term else 'cannot be classified'))
                    record_question_for_review(label_org, "", "checkbox")
                    randomly_answered_questions.add((blocked, "checkbox"))
                    unanswered_questions.add(blocked)
            questions_list.add((f'{label} ([X] {answer})', checked, "checkbox", prev_answer))
            continue


    # Select todays date. Scoped to the modal: on `driver` this clicked any date picker
    # anywhere on the page. It does mean to click, so click stays True here.
    try_xp(modal, ".//button[contains(@aria-label, 'This is today')]")

    # Collect important skills
    # if 'do you have' in label and 'experience' in label and ' in ' in label -> Get word (skill) after ' in ' from label
    # if 'how many years of experience do you have in ' in label -> Get word (skill) after ' in '

    return questions_list




# The apply button, Easy Apply or external. `id` is stable and semantic; the class is the
# fallback for older renders. Never the design-system size token (artdeco-button--<n>).
apply_button_xpath = ".//button[@id='jobs-apply-button-id' or contains(@class,'jobs-apply-button')]"

def external_apply(pagination_element: WebElement, job_id: str, job_link: str, resume: str, date_listed, application_link: str, screenshot_name: str) -> tuple[bool, str, int]:
    '''
    Function to open new tab and save external job application links
    '''
    global tabs_count, dailyEasyApplyLimitReached, skip_count
    if easy_apply_only:
        try:
            if "exceeded the daily application limit" in driver.find_element(By.CLASS_NAME, "artdeco-inline-feedback__message").text: dailyEasyApplyLimitReached = True
        except: pass
        print_lg("Not an Easy Apply job (easy_apply_only is on), skipping it.")
        if pagination_element != None:
            # Count it. This used to return before touching any counter, so a run where
            # Easy Apply detection was broken summarised as 0/0/0/0 - "it found no jobs".
            skip_count += 1
            return True, application_link, tabs_count
    try:
        # The design-system button SIZE class this used to also require (artdeco-button--<n>)
        # has nothing to do with applying and churns with every restyle, so it's gone.
        wait.until(EC.element_to_be_clickable((By.XPATH, apply_button_xpath))).click()
        wait_span_click(driver, "Continue", 1, True, False)
        windows = driver.window_handles
        tabs_count = len(windows)
        driver.switch_to.window(windows[-1])
        application_link = driver.current_url
        print_lg('Got the external application link "{}"'.format(application_link))
        if close_tabs and driver.current_window_handle != linkedIn_tab: driver.close()
        driver.switch_to.window(linkedIn_tab)
        return False, application_link, tabs_count
    except Exception as e:
        # print_lg(e)
        logger.warning("Failed to apply!")
        failed_job(job_id, job_link, resume, date_listed, "Probably didn't find Apply button or unable to switch tabs.", e, application_link, screenshot_name)
        global failed_count
        failed_count += 1
        return True, application_link, tabs_count



# Easy Apply modal buttons. All of these are `type="button"`, so type is no help, and all of
# them must be searched INSIDE the dialog: document-wide, "Next" also matches the search
# results pagination control (aria-label "View next page").
next_button_xpath = './/button[@aria-label="Continue to next step" or contains(normalize-space(.), "Next")]'
review_button_xpath = './/button[@aria-label="Review your application" or normalize-space(.)="Review"]'
submit_button_xpath = './/button[@aria-label="Submit application" or normalize-space(.)="Submit application"]'

# Easy Apply detection strategies, tried in order, most stable signal first. The button also
# still says "Easy Apply" in its aria-label - the widely repeated claim that LinkedIn dropped
# the word is false - but its design-system classes churn, so no single locator carries this.
# Whatever matches is clicked and then confirmed by the Easy Apply modal actually opening; a
# new browser tab instead means the job was external.
easy_apply_locators = [
    ("apply button id", ".//button[@id='jobs-apply-button-id']"),
    # ponytail: not seen in the captured DOM, kept as a cheap extra shot before the classes.
    ("in-app apply URL flag", ".//a[contains(@href, 'openSDUIApplyFlow=true')]"),
    ("aria-label", ".//button[contains(@class,'jobs-apply-button') and contains(@aria-label, 'Easy Apply')]"),
    ("button label", ".//button[contains(@class,'jobs-apply-button')][.//span[contains(normalize-space(.), 'Easy Apply')]]"),
    # Current /jobs/search-results/ layout: obfuscated classes, only the aria-label is stable.
    # LinkedIn switches this control between <button> and <a> (seen as <a> since 2026-10-18).
    ("search-results aria-label", "//*[self::button or self::a][contains(@aria-label, 'Easy Apply')]"),
    ("apply button", apply_button_xpath),
]

# Current /jobs/search-results/ layout (measured 2026-10-18). Every class name is obfuscated
# and changes per build, so these key off `componentkey`, `data-testid` and the <dialog>.
new_job_card_css = "div[role='button'][componentkey^='job-card-component-ref-']"
new_job_card_prefix = "job-card-component-ref-"
# The Easy Apply form is a native <dialog open> whose header reads "Apply to <company>".
easy_apply_modal_xpath = ("//div[contains(@class,'jobs-easy-apply-modal')] | "
                          "//dialog[@open and (.//*[contains(@data-sdui-screen, 'easyapply')] or "
                          ".//h2[starts-with(normalize-space(.), 'Apply to')])]")


def find_easy_apply_modal(time: float = 5.0) -> WebElement:
    '''The visible Easy Apply modal, old or new layout. Raises TimeoutException if none.'''
    return wait_for_displayed(driver, easy_apply_modal_xpath, time)


def application_was_submitted(time: float = 10.0) -> bool:
    '''
    True once LinkedIn has accepted the application: no "Submit application" button is
    visible any more. Clicking Submit with a required field empty leaves the form open
    with an error, and that used to be recorded as applied.
    '''
    try:
        WebDriverWait(driver, time).until(lambda d: not pick_first_displayed(
            d.find_elements(By.XPATH, "//dialog[@open]" + submit_button_xpath[1:] + " | "
                            "//div[contains(@class,'jobs-easy-apply-modal')]" + submit_button_xpath[1:])))
        return True
    except TimeoutException:
        return False
    except WebDriverException:
        return False


def clean_label(text: str | None) -> str:
    '''First line of a form label without the required-field "*". LinkedIn renders the
    label twice (visible + screen-reader copy), so later lines are duplicates.'''
    text = (text or "").strip()
    return text.split("\n")[0].strip().rstrip("*").strip() if text else ""


def nearest_text(element: WebElement, boundary: WebElement) -> str:
    '''Text of the closest ancestor of `element` (below `boundary`) that has any text.'''
    try:
        return driver.execute_script('''
            let e = arguments[0].parentElement;
            while (e && e !== arguments[1] && !(e.innerText || '').trim()) e = e.parentElement;
            return e && e !== arguments[1] ? e.innerText : '';''', element, boundary) or ""
    except Exception:
        return ""


# The "Work experience" page lists the jobs from the user's profile. An entry without dates (a
# broken copy LinkedIn kept from an earlier application) opens in an editor on Next. Those boxes
# are not questions: answering them typed the current job over a past one with made-up dates.
OPEN_EXPERIENCE_JS = r"""
    const buttons = [...arguments[0].querySelectorAll('button')];
    const remove = buttons.find(b => /^Delete experience$/i.test(b.textContent.trim()));
    const others = buttons.filter(b => /^Edit, Work Experience/i.test(b.getAttribute('aria-label') || '')).length;
    if (!remove || !others) return null;        // no editor, or it is the only job: nothing to protect
    const from = [...arguments[0].querySelectorAll('select')].slice(0, 2);
    const value = name => (arguments[0].querySelector(`input[aria-label="${name}"]`) || {}).value || '';
    const plain = text => text.toLowerCase().replace(/[^a-z0-9]/g, '');
    const listed = [...arguments[0].innerText.matchAll(/\nCompany\n+([^\n]+)/g)].map(m => plain(m[1]));
    return {remove, others, dated: from.length === 2 && from.every(s => s.value),
            duplicate: !!plain(value('Company')) && listed.includes(plain(value('Company'))),
            name: `${value('Your title')} | ${value('Company')}`};"""


def remove_undated_experience(modal: WebElement) -> bool:
    '''
    Remove the work experience entry that is open for editing when it has no start date and the
    same company is listed again on the page. LinkedIn asks to confirm, and removes it from this
    application only: the profile is not changed. True once the entry is really gone.
    '''
    entry = driver.execute_script(OPEN_EXPERIENCE_JS, modal)
    if not entry or entry["dated"]: return False
    if not entry["duplicate"]:
        print_lg(f'The work experience entry "{entry["name"]}" has no dates. Add them on your LinkedIn profile.')
        return False
    driver.execute_script("arguments[0].click();", entry["remove"])
    wait_xp_click(driver, "//*[@role='dialog' or self::dialog][contains(., 'Remove from your application')]"
                          "//button[normalize-space(.)='Remove']", 5)
    try:
        WebDriverWait(driver, 5).until(lambda d: not d.execute_script(OPEN_EXPERIENCE_JS, find_easy_apply_modal()))
    except TimeoutException:
        logger.warning('Could not remove the work experience entry "%s" from the form.', entry["name"])
        return False
    print_lg(f'Removed a duplicate work experience entry without dates from the form: "{entry["name"]}".')
    return True


def form_question_elements(modal: WebElement) -> list[WebElement]:
    '''
    One container per question in the Easy Apply form. The old form marked each with
    `data-test-form-element`; the current one has no such hook, so each container is the
    nearest ancestor holding the control's <label for>, and each radio/checkbox group is
    its <fieldset>. The resume chooser and the "Follow <company>" box are not questions.
    '''
    old = modal.find_elements(By.XPATH, ".//div[@data-test-form-element]")
    if old: return old
    if driver.execute_script(OPEN_EXPERIENCE_JS, modal): return []
    return driver.execute_script('''
        const root = arguments[0], out = [], seen = new Set();
        const add = e => { if (e && !seen.has(e)) { seen.add(e); out.push(e); } };
        const isResume = fs => fs.querySelector('#easyApplyUploadedResumeRef') ||
            [...fs.querySelectorAll('input[type=radio]')].some(r => /\\.(pdf|docx?)$/i.test(r.getAttribute('aria-label') || ''));
        root.querySelectorAll('fieldset').forEach(fs => {
            if (!isResume(fs) && fs.querySelector('input[type=radio], input[type=checkbox]')) add(fs);
        });
        root.querySelectorAll('select, textarea, input').forEach(c => {
            if (c.closest('fieldset')) return;
            const t = (c.getAttribute('type') || 'text').toLowerCase();
            if (['hidden', 'file', 'radio', 'submit', 'button', 'search'].includes(t)) return;
            if (t === 'checkbox' && /^follow /i.test(c.getAttribute('aria-label') || '')) return;
            // Without a <label>, the question is a sibling <p> that repeats the aria-label;
            // the block holding it also holds LinkedIn's "Invalid input" message.
            const question = (c.getAttribute('aria-label') || '').trim();
            const hasOwnLabel = c.id && root.querySelector('label[for="' + CSS.escape(c.id) + '"]');
            let e = c.parentElement;
            while (e && e !== root) {
                const text = (e.innerText || '').trim();
                if (hasOwnLabel ? (e.querySelector('label[for="' + CSS.escape(c.id) + '"]') && text)
                                : (question ? text.includes(question) : text)) break;
                e = e.parentElement;
            }
            add(e && e !== root ? e : c.parentElement);
        });
        return out;''', modal)


def follow_company(modal: WebDriver = driver) -> None:
    '''
    Function to follow or un-follow easy applied companies based om `follow_companies`
    '''
    try:
        follow_checkbox_input = try_xp(modal, ".//input[@id='follow-company-checkbox' and @type='checkbox']", False)
        if follow_checkbox_input and follow_checkbox_input.is_selected() != follow_companies:
            try_xp(modal, ".//label[@for='follow-company-checkbox']")
        # Current layout: no id, the box is identified by its "Follow <company> ..." aria-label.
        follow_checkbox_input = try_xp(modal, ".//input[@type='checkbox' and starts-with(@aria-label, 'Follow ')]", False)
        if follow_checkbox_input and follow_checkbox_input.is_selected() != follow_companies:
            driver.execute_script("arguments[0].click();", follow_checkbox_input)
    except Exception as e:
        logger.warning("Failed to update follow companies checkbox! %s", e)
    


#< Failed attempts logging
def failed_job(job_id: str, job_link: str, resume: str, date_listed, error: str, exception: Exception, application_link: str, screenshot_name: str) -> None:
    '''
    Function to update failed jobs list in excel
    '''
    try:
        with open(failed_file_name, 'a', newline='', encoding='utf-8') as file:
            fieldnames = ['Job ID', 'Job Link', 'Resume Tried', 'Date listed', 'Date Tried', 'Assumed Reason', 'Stack Trace', 'External Job link', 'Screenshot Name']
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            if file.tell() == 0: writer.writeheader()
            record = {
                'Job ID': job_id, 'Job Link': job_link, 'Resume Tried': resume,
                'Date listed': date_listed, 'Date Tried': datetime.now(),
                'Assumed Reason': error, 'Stack Trace': exception,
                'External Job link': application_link, 'Screenshot Name': screenshot_name,
            }
            writer.writerow({key: truncate_for_csv(value) for key, value in record.items()})
            file.close()
    except Exception as e:
        logger.error("Failed to update failed jobs list!", exc_info=e)
        pyautogui.alert("Failed to update the excel of failed jobs!\nProbably because of 1 of the following reasons:\n1. The file is currently open or in use by another program\n2. Permission denied to write to the file\n3. Failed to find the file", "Failed Logging")


def screenshot(driver: WebDriver, job_id: str, failedAt: str) -> str:
    '''
    Function to to take screenshot for debugging
    - Returns screenshot name as String
    '''
    screenshot_name = "{} - {} - {}.png".format( job_id, failedAt, str(datetime.now()) )
    path = logs_folder_path+"/screenshots/"+screenshot_name.replace(":",".")
    # special_chars = {'*', '"', '\\', '<', '>', ':', '|', '?'}
    # for char in special_chars:  path = path.replace(char, '-')
    driver.save_screenshot(path.replace("//","/"))
    return screenshot_name
#>



def submitted_jobs(job_id: str, title: str, company: str, work_location: str, work_style: str, description: str, experience_required: int | Literal['Unknown', 'Error in extraction'], 
                   skills: list[str] | Literal['In Development'], hr_name: str | Literal['Unknown'], hr_link: str | Literal['Unknown'], resume: str, 
                   reposted: bool, date_listed: datetime | Literal['Unknown'], date_applied:  datetime | Literal['Pending'], job_link: str, application_link: str, 
                   questions_list: set | None, connect_request: str) -> None:
    '''
    Function to create or update the Applied jobs CSV file, once the application is submitted successfully
    '''
    try:
        with open(file_name, mode='a', newline='', encoding='utf-8') as csv_file:
            fieldnames = ['Job ID', 'Title', 'Company', 'Work Location', 'Work Style', 'About Job', 'Experience required', 'Skills required', 'HR Name', 'HR Link', 'Resume', 'Re-posted', 'Date Posted', 'Date Applied', 'Job Link', 'External Job link', 'Questions Found', 'Connect Request']
            writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
            if csv_file.tell() == 0: writer.writeheader()
            record = {
                'Job ID': job_id, 'Title': title, 'Company': company, 'Work Location': work_location,
                'Work Style': work_style, 'About Job': description, 'Experience required': experience_required,
                'Skills required': skills, 'HR Name': hr_name, 'HR Link': hr_link, 'Resume': resume,
                'Re-posted': reposted, 'Date Posted': date_listed, 'Date Applied': date_applied,
                'Job Link': job_link, 'External Job link': application_link,
                'Questions Found': questions_list, 'Connect Request': connect_request,
            }
            writer.writerow({key: truncate_for_csv(value) for key, value in record.items()})
        csv_file.close()
    except Exception as e:
        logger.error("Failed to update submitted jobs list!", exc_info=e)
        pyautogui.alert("Failed to update the excel of applied jobs!\nProbably because of 1 of the following reasons:\n1. The file is currently open or in use by another program\n2. Permission denied to write to the file\n3. Failed to find the file", "Failed Logging")



outreach_file_name = os.path.join(os.path.dirname(file_name), "outreach_history.csv")
invite_limit_reached = False

def reach_out_to_hiring_team(job_id: str, title: str, company: str, contacts: list[dict], applied: bool) -> None:
    '''
    Invite (or message, when already connected) the job posters among `contacts`, and record
    everyone in the outreach file. Works in a separate tab, so the search results stay put.
    Only a closed browser is raised; any other problem must not stop the applications.
    '''
    global invite_limit_reached
    try:
        rows = outreach.load_outreach(outreach_file_name)
        # If the outcome can't be saved (file open in Excel), the same person would be
        # contacted again for the next job. So check before sending anything.
        open(outreach_file_name, 'a', encoding='utf-8').close()
    except (OSError, csv.Error) as e:
        logger.warning("Cannot write %s, so nobody was contacted. Is it open in Excel? %s", outreach_file_name, e)
        return

    done = outreach.contacted_links(rows)
    invites_today = outreach.invites_sent_on(rows, datetime.now().strftime('%Y-%m-%d'))
    for contact in contacts:
        connected = contact["degree"] == "1st"
        status, text = outreach.NOT_CONTACTED, ""
        if contact["link"] in done:
            status = outreach.ALREADY_CONTACTED
        elif not connect_hr or not applied or not contact["role"]:
            pass
        elif not connected and (invite_limit_reached or invites_today >= max_connect_requests_per_day):
            print_lg(f'Not inviting {contact["name"]}: the limit for connection requests is reached.')
        else:
            try:
                driver.switch_to.new_window('tab')
                keep_page_active()
                status, text = outreach.contact_person(driver, {**contact, "job_id": job_id}, title, company, full_name,
                                                       connect_request_message, hr_direct_message, connect_without_note)
            except outreach.InviteLimitReached as e:
                invite_limit_reached = True
                print_lg(f"LinkedIn's invitation limit is reached, no more requests in this run. {e}")
            finally:
                if driver.current_window_handle != linkedIn_tab: driver.close()
                driver.switch_to.window(linkedIn_tab)
            if not connected and status in (outreach.INVITED, outreach.INVITED_WITH_NOTE, outreach.UNCONFIRMED): invites_today += 1
        try:
            outreach.record_outreach(outreach_file_name, job_id, contact, status, text)
        except OSError as e:
            logger.error('Could not record contact "%s" (%s): %s', contact["name"], status, e)
        print_lg(f'Hiring team: {contact["name"]} - {status}')


# The "Save this application?" confirmation that the modal's Dismiss button raises.
# `data-control-name` is the language-independent anchor; the text is the fallback.
discard_button_xpath = ".//button[@data-control-name='discard_application_confirm_btn' or contains(normalize-space(.), 'Discard')]"

def easy_apply_modal_is_open() -> bool:
    '''True while an Easy Apply modal is still on screen and swallowing every click.'''
    try: return pick_first_displayed(driver.find_elements(By.XPATH, easy_apply_modal_xpath)) is not None
    except Exception: return False

# Function to discard the job application
def discard_job() -> None:
    '''
    Close the Easy Apply modal and discard the draft.

    ESCAPE alone does not reliably raise the confirmation, and a modal left open makes
    every later click fail with "Other element would receive the click" - one failed
    discard used to kill the whole run. So: click the real Dismiss button, wait out the
    dialog animation (2s was too short), click Discard, and verify the modal is gone.
    ESCAPE stays as the fallback.
    '''
    for dismiss in (lambda: try_xp(driver, ".//button[@data-test-modal-close-btn]") or
                            try_xp(driver, "//dialog[@open]//button[@aria-label='Dismiss']"),
                    lambda: actions.send_keys(Keys.ESCAPE).perform()):
        try: dismiss()
        except Exception as e: logger.warning("Couldn't dismiss the application modal. %s", e)
        wait_xp_click(driver, discard_button_xpath, 5)
        if not easy_apply_modal_is_open(): return
    logger.warning("The Easy Apply modal is still open after trying to discard it.")


def questions_are_stalled(previous_blocked: set | None) -> bool:
    '''
    Called after a pass of `answer_questions`: True when that pass answered nothing new and
    required questions are still unanswered, so LinkedIn will never enable Next and the
    loop can only spin until the attempt ceiling. Not guessing is correct, but it needs an
    exit.
    '''
    return bool(unanswered_questions) and unanswered_questions == previous_blocked






def _search_url(query: str) -> str:
    '''The jobs URL for one search term, with every filter from the settings.'''
    return job_search.search_url(query, globals())


def next_date_posted(current: str) -> str:
    '''`cycle_date_posted`: the next narrower date filter, then back to the widest unless `stop_date_cycle_at_24hr`.'''
    options = ["Any time", "Past month", "Past week", "Past 24 hours"]
    index = (options.index(current) if current in options else 0) + 1      # "" is the same as "Any time"
    if index < len(options): return options[index]
    return options[-1] if stop_date_cycle_at_24hr else options[0]


def visible_job_results() -> list[WebElement]:
    '''Return the job cards of the left results pane, in order.

    The current /jobs/search-results/ cards are not links at all: each is a
    `div[role=button]` whose `componentkey` carries the job id. Every link on
    that page belongs to the right detail pane ("Share negative feedback",
    "Remote", "Show all"...), and treating those as jobs made the bot open the
    same job over and over.
    '''
    legacy_cards = [card for card in driver.find_elements(
        By.XPATH, "//li[@data-occludable-job-id]") if card.is_displayed()]
    if legacy_cards:
        return legacy_cards
    cards, seen = [], set()
    for card in driver.find_elements(By.CSS_SELECTOR, new_job_card_css):
        try:
            job_id = (card.get_dom_attribute('componentkey') or '').removeprefix(new_job_card_prefix)
            if job_id and job_id not in seen and card.is_displayed():
                seen.add(job_id)
                cards.append(card)
        except StaleElementReferenceException:
            continue
    return cards


def easy_apply_limit_shown(time: float = 3.0) -> bool:
    '''True when clicking Easy Apply opened LinkedIn's "You reached today's Easy Apply limit".'''
    try:
        WebDriverWait(driver, time).until(lambda d: d.execute_script(
            "return [...document.querySelectorAll('dialog[open], [role=dialog]')]"
            ".some(x => /Easy Apply limit/i.test(x.innerText || ''));") or
            pick_first_displayed(d.find_elements(By.XPATH, easy_apply_modal_xpath)))
        return bool(driver.execute_script(
            "return [...document.querySelectorAll('dialog[open], [role=dialog]')]"
            ".some(x => /Easy Apply limit/i.test(x.innerText || ''));"))
    except (TimeoutException, WebDriverException):
        return False


def keep_page_active() -> None:
    '''
    Make LinkedIn behave as if its tab were visible and focused. A minimised Chrome reports
    the page "hidden" and stops rendering it (0 animation frames), so clicked job cards never
    loaded ("The details of ... did not load"). Applied after each navigation.
    '''
    for command, params in (("Emulation.setFocusEmulationEnabled", {"enabled": True}),
                            ("Page.setWebLifecycleState", {"state": "active"})):
        try: driver.execute_cdp_cmd(command, params)
        except Exception as e: logger.debug("CDP %s unavailable: %s", command, e)


def browser_is_alive() -> bool:
    '''False only when the window was closed or the WebDriver session is gone.'''
    try:
        driver.current_url
        return True
    except (NoSuchWindowException, InvalidSessionIdException):
        return False
    except WebDriverException as e:
        return not any(marker in str(e).lower() for marker in ("invalid session", "disconnected", "no such window", "not connected"))


def search_has_no_results() -> bool:
    '''
    True when the results page has nothing for THIS search. With no exact match LinkedIn
    still fills the list ("We had trouble finding exact matches, but here are results that
    share similar criteria") - e.g. Mechanical Engineer jobs for a software role - and
    those must never be applied to.
    '''
    try:
        return bool(driver.execute_script(
            "return /No matching jobs found|\\b0 results\\b|No results found|trouble finding exact matches/i"
            ".test(document.body.innerText);"))
    except WebDriverException:
        return False


def first_job_card_key() -> str | None:
    '''Job id (or legacy card id) of the first result; changes when a new page loads.'''
    try:
        cards = visible_job_results()
        if not cards: return None
        return cards[0].get_dom_attribute('componentkey') or cards[0].get_dom_attribute('data-occludable-job-id')
    except WebDriverException:
        return None


def application_limit_reached() -> bool:
    '''True once this run has sent `max_applications_per_run` applications (0 = no limit).'''
    return 0 < max_applications_per_run <= easy_applied_count


def ai_is_used_up() -> bool:
    '''True when the AI limit ran out: every job with a new question would be skipped from here on.'''
    return use_AI and ai_limit_reached()


def reason_to_stop(jobs_before_round: int) -> str | None:
    '''Why a non-stop run should not start another round, else None.'''
    if dailyEasyApplyLimitReached: return "Daily Easy Apply limit reached."
    if ai_is_used_up(): return "The AI limit is used up."
    if application_limit_reached(): return f"{easy_applied_count} applications sent, the most allowed per run (max_applications_per_run)."
    if easy_applied_count + external_jobs_count == jobs_before_round: return "A full round of all searches gave no new applications."
    return None


def apply_to_jobs(search_terms: list[str]) -> None:
    applied_jobs = get_applied_job_ids()
    rejected_jobs = set()
    blacklisted_companies = set()
    global current_city, failed_count, skip_count, easy_applied_count, external_jobs_count, tabs_count, pause_before_submit, pause_at_failed_question, useNewResume, dailyEasyApplyLimitReached
    current_city = current_city.strip()

    job_description = str(globals().get("job_description", "")).strip()
    searches = [job_description] if job_description else list(search_terms)
    if randomize_search_order and not job_description: shuffle(searches)
    for searchTerm in searches:
        if use_AI: reset_ai_availability()   # a quota error from the previous role may be over
        driver.get(_search_url(searchTerm))
        keep_page_active()                   # keep working while Chrome is minimised
        print_lg("\n________________________________________________________________________________________________________________________\n")
        print_lg(f'\n>>>> Now searching for "{searchTerm}" <<<<\n\n')

        print_lg(f"LinkedIn filters: {', '.join(job_search.describe(globals())) or 'none'}")

        current_count = 0
        try:
            while current_count < switch_number:
                # Current LinkedIn sometimes omits data-occludable-job-id, but
                # every result still has a link to /jobs/view/<id>. Wait long
                # enough for the current search-results route to hydrate.
                # Stop waiting as soon as LinkedIn says the search is empty, instead of
                # spending 30 seconds per role that has no new jobs today.
                WebDriverWait(driver, 30).until(lambda _driver: visible_job_results() or search_has_no_results())
                if search_has_no_results() or not visible_job_results():
                    print_lg(f'No jobs for "{searchTerm}" with the current filters (LinkedIn only offers unrelated "similar" jobs). Moving to the next role.')
                    break

                pagination_element, current_page = get_page_info()

                # Find all job listings in current page
                buffer(3)
                job_index = 0
                while True:
                    # LinkedIn virtualises this list: off-screen <li>s aren't in the DOM yet and
                    # rendered ones go stale as we scroll, so a single snapshot only ever gets
                    # one screenful. Re-query each time instead of holding that snapshot.
                    job_listings = visible_job_results()
                    if job_index >= len(job_listings): break
                    if ai_is_used_up(): return
                    job = job_listings[job_index]
                    job_index += 1
                    if keep_screen_awake: pyautogui.press('shiftright')
                    if current_count >= switch_number: break
                    print_lg("\n-@-\n")

                    job_id,title,company,work_location,work_style,skip = get_job_main_details(job, blacklisted_companies, rejected_jobs)
                    
                    if skip: continue
                    # Redundant fail safe check for applied jobs!
                    try:
                        if job_id in applied_jobs or find_by_class(driver, "jobs-s-apply__application-link", 2):
                            print_lg(f'Already applied to "{title} | {company}" job. Job ID: {job_id}!')
                            continue
                    except Exception as e:
                        print_lg(f'Trying to Apply to "{title} | {company}" job. Job ID: {job_id}')

                    job_link = "https://www.linkedin.com/jobs/view/"+job_id
                    application_link = "Easy Applied"
                    date_applied = "Pending"
                    hr_link = "Unknown"
                    hr_name = "Unknown"
                    connect_request = "No contact listed"
                    date_listed = "Unknown"
                    skills = "Needs an AI" # Still in development
                    resume = "Pending"
                    reposted = False
                    questions_list = None
                    screenshot_name = "Not Available"

                    try:
                        rejected_jobs, blacklisted_companies = check_blacklist(rejected_jobs,job_id,company,blacklisted_companies)
                    except BlacklistedCompany as e:
                        print_lg(e, 'Skipping this job!\n')
                        failed_job(job_id, job_link, resume, date_listed, "Found Blacklisted words in About Company", e, "Skipped", screenshot_name)
                        skip_count += 1
                        continue
                    except Exception as e:
                        logger.warning("Could not read About the company, so its words were not checked. (%s)", type(e).__name__)



                    # Hiring Manager info
                    hiring_contacts = []
                    try:
                        hiring_contacts = outreach.read_hiring_contacts(driver, job_id)
                        if hiring_contacts:
                            main_contact = next((c for c in hiring_contacts if c["role"]), hiring_contacts[0])
                            hr_link, hr_name = main_contact["link"], main_contact["name"]
                            connect_request = "See outreach_history.csv"
                        else:       # the old layout
                            hr_info_card = driver.find_element(By.CLASS_NAME, "hirer-card__hirer-information")
                            hr_link = hr_info_card.find_element(By.TAG_NAME, "a").get_attribute("href")
                            hr_name = hr_info_card.find_element(By.TAG_NAME, "span").text
                    except Exception as e:
                        print_lg(f'HR info was not given for "{title}" with Job ID: {job_id}!')
                        # print_lg(e)


                    # Calculation of date posted
                    try:
                        time_posted_text = read_posted_text()
                        if time_posted_text:
                            reposted = time_posted_text.lower().startswith("reposted")
                            date_listed = calculate_date_posted(time_posted_text)
                    except Exception as e:
                        logger.warning("Failed to calculate the date posted! %s", e)


                    if job_id in details_not_loaded:
                        description, experience_required, skip, reason, message = "Unknown", "Unknown", False, None, None
                    else:
                        description, experience_required, skip, reason, message = get_job_description()
                    if skip:
                        print_lg(message)
                        failed_job(job_id, job_link, resume, date_listed, reason, message, "Skipped", screenshot_name)
                        rejected_jobs.add(job_id)
                        skip_count += 1
                        continue

                    
                    if use_AI and description != "Unknown":
                        try:
                            skills = extract_skills(aiClient, description)
                            print_lg(f"Extracted skills using {ai_provider} AI")
                        except Exception as e:
                            logger.warning("Failed to extract skills: %s", e)
                            skills = "Error extracting skills"
                        if ai_is_used_up(): return

                    uploaded = False
                    # Is this an Easy Apply job? Try each locator in `easy_apply_locators` in
                    # turn and confirm by the modal opening; a new browser tab means external.
                    is_easy_apply = False
                    for how, xpath in easy_apply_locators:
                        apply_button = try_xp(driver, xpath, False)  # detect only, never click
                        if not apply_button: continue
                        try:
                            tabs_open = len(driver.window_handles)
                            try:
                                apply_button.click()
                            except ElementClickInterceptedException:
                                # The current button reports its own inner <span> as the interceptor.
                                driver.execute_script("arguments[0].click();", apply_button)
                            buffer(click_gap)
                            if len(driver.window_handles) > tabs_open:
                                # A new tab opened -> external apply. Close it and return to LinkedIn.
                                driver.switch_to.window(driver.window_handles[-1])
                                if close_tabs and driver.current_window_handle != linkedIn_tab:
                                    driver.close()
                                driver.switch_to.window(linkedIn_tab)
                                print_lg(f"A new tab opened ({how}) - external application.")
                                break
                            if easy_apply_limit_shown():
                                # Every further Easy Apply today opens this same dialog.
                                dailyEasyApplyLimitReached = True
                                try: actions.send_keys(Keys.ESCAPE).perform()
                                except Exception: pass
                                print_lg("\n###############  LinkedIn says: You reached today's Easy Apply limit.  ###############\n")
                                return
                            find_easy_apply_modal(5)
                            is_easy_apply = True
                            print_lg(f"Easy Apply detected ({how}).")
                            break
                        except Exception as e:
                            print_lg(f"Easy Apply check '{how}' didn't pan out.", e)
                            # Dismiss whatever popped up and let the next strategy try.
                            try: actions.send_keys(Keys.ESCAPE).perform()
                            except: pass
                    if is_easy_apply:
                        try: 
                            # Bound before the try: the finally below scopes its clicks to the
                            # modal, and an unbound name in there would replace the real failure.
                            modal = driver
                            try:
                                errored = ""
                                modal = find_easy_apply_modal()
                                wait_xp_click(modal, next_button_xpath, 1)
                                resume = "Previous resume"
                                next_button = True
                                questions_list = set()
                                next_counter = 0
                                blocked_questions = None
                                written_answers.clear()
                                while next_button:
                                    next_counter += 1
                                    if next_counter >= 15: 
                                        if pause_at_failed_question:
                                            screenshot(driver, job_id, "Needed manual intervention for failed question")
                                            pyautogui.alert("Couldn't answer one or more questions.\nPlease click \"Continue\" once done.\nDO NOT CLICK Back, Next or Review button in LinkedIn.\n\n\n\n\nYou can turn off \"Pause at failed question\" setting in config.py", "Help Needed", "Continue")
                                            next_counter = 1
                                            continue
                                        if questions_list: print_lg("Stuck for one or some of the following questions...", questions_list)
                                        screenshot_name = screenshot(driver, job_id, "Failed at questions")
                                        errored = "stuck"
                                        raise Exception("Seems like stuck in a continuous loop of next, probably because of new questions.")
                                    try: modal.tag_name
                                    except StaleElementReferenceException: modal = find_easy_apply_modal()
                                    if remove_undated_experience(modal):
                                        next_counter -= 1       # not a question the form is stuck on
                                        continue
                                    for attempt in range(4):
                                        try:
                                            questions_list = answer_questions(modal, questions_list, work_location, job_description=description)
                                            break
                                        except StaleElementReferenceException:
                                            # The form re-rendered while being filled (e.g. after typing
                                            # "Your title" or picking a Degree). Pick up the fresh form and
                                            # redo this page; answered fields are skipped on the next pass.
                                            if attempt == 3: raise
                                            buffer(1)
                                            modal = find_easy_apply_modal()
                                    if ai_is_used_up() and unanswered_questions:
                                        errored = "stuck"
                                        raise UnansweredQuestions(f'Leaving "{title}" for the next run - the AI limit is used up.')
                                    if not pause_at_failed_question and unverified_answers:
                                        errored = "stuck"
                                        raise UnansweredQuestions(
                                            'Skipping "{}" - LinkedIn filled in an old answer and there is no verified one for:\n  {}'.format(
                                                title, "\n  ".join(sorted(unverified_answers))))
                                    # `pause_at_failed_question` users want the manual prompt the
                                    # counter above gives them, so only bail out when it is off.
                                    if not pause_at_failed_question and questions_are_stalled(blocked_questions):
                                        errored = "stuck"
                                        raise UnansweredQuestions(
                                            'Skipping "{}" - no confident answer for:\n  {}'.format(
                                                title, "\n  ".join(sorted(unanswered_questions))))
                                    blocked_questions = set(unanswered_questions)
                                    if useNewResume and not uploaded: uploaded, resume = upload_resume(modal, default_resume_path)
                                    # Scoped to the dialog on purpose: a document-wide search
                                    # for "Next" matches the search results PAGINATION control
                                    # (aria-label "View next page") and paged away mid-application.
                                    try: modal.tag_name                      # still the live form?
                                    except StaleElementReferenceException: modal = find_easy_apply_modal()
                                    try: next_button = modal.find_element(By.XPATH, review_button_xpath)
                                    except NoSuchElementException:  next_button = modal.find_element(By.XPATH, next_button_xpath)
                                    try: next_button.click()
                                    except ElementClickInterceptedException: break    # Happens when it tries to click Next button in About Company photos section
                                    buffer(click_gap)

                            except NoSuchElementException: errored = "nose"
                            finally:
                                # Nothing in here may raise: an exception raised in a finally
                                # REPLACES the pending one, which is why every failure used to be
                                # logged as "Failed to click Submit application" with no cause.
                                # Record the reason and raise it after the try instead.
                                discard_reason = None
                                if questions_list and errored != "stuck": 
                                    print_lg("Answered the following questions...", questions_list)
                                    print("\n\n" + "\n".join(str(question) for question in questions_list) + "\n\n")
                                # The form may have re-rendered: Review/Submit on a stale reference
                                # "failed" an application that was fully filled in.
                                try: modal.tag_name
                                except StaleElementReferenceException:
                                    try: modal = find_easy_apply_modal(3)
                                    except Exception: pass
                                except Exception: pass
                                wait_xp_click(modal, review_button_xpath, 1, scrollTop=True)
                                cur_pause_before_submit = pause_before_submit
                                if errored == "stuck":
                                    discard_reason = "Required questions left unanswered."
                                elif stop_before_submit:
                                    print_lg('"stop_before_submit" is on: reached the Review step with everything filled in. Discarding this application instead of submitting it.')
                                    raise StoppedBeforeSubmit("Reached Review with everything filled in, then discarded because stop_before_submit is on.")
                                elif errored != "stuck" and cur_pause_before_submit:
                                    decision = pyautogui.confirm('1. Please verify your information.\n2. If you edited something, please return to this final screen.\n3. DO NOT CLICK "Submit Application".\n\n\n\n\nYou can turn off "Pause before submit" setting in config.py\nTo TEMPORARILY disable pausing, click "Disable Pause"', "Confirm your information",["Disable Pause", "Discard Application", "Submit Application"])
                                    if decision == "Discard Application": discard_reason = "Job application discarded by user!"
                                    else: pause_before_submit = False if "Disable Pause" == decision else True
                                    # try_xp(modal, ".//span[normalize-space(.)='Review']")
                                if not discard_reason:
                                    follow_company(modal)
                                    if wait_xp_click(modal, submit_button_xpath, 2, scrollTop=True):
                                        if application_was_submitted():
                                            date_applied = datetime.now()
                                            if not wait_span_click(driver, "Done", 2): actions.send_keys(Keys.ESCAPE).perform()
                                        else:
                                            # The form stayed open: a required field is empty or invalid.
                                            try: screenshot_name = screenshot(driver, job_id, "Submit was not accepted")
                                            except Exception: pass
                                            discard_reason = "LinkedIn did not accept Submit; a required field is probably empty."
                                    elif errored != "stuck" and cur_pause_before_submit and "Yes" in pyautogui.confirm("You submitted the application, didn't you 😒?", "Failed to find Submit Application!", ["Yes", "No"]):
                                        date_applied = datetime.now()
                                        wait_span_click(driver, "Done", 2)
                                    else:
                                        # Whatever stopped the form, it was not sent: saving it as
                                        # "Easy Applied" left jobs waiting that nobody could apply to.
                                        logger.warning("Since, Submit Application failed, discarding the job application...")
                                        discard_reason = "Failed to click Submit application 😑"
                            # Outside the finally, so this only runs when no real exception is
                            # already on its way up - it can't destroy the genuine cause any more.
                            if discard_reason: raise Exception(discard_reason)

                        except StoppedBeforeSubmit as e:
                            # Not a failure: the dry run did what it was asked. Counting it as
                            # failed made a perfectly good stop_before_submit run read as 0/0/all-failed.
                            print_lg(str(e))
                            skip_count += 1
                            discard_job()
                            continue

                        except UnansweredQuestions as e:
                            print_lg(str(e))
                            print_lg("They are listed in questions_to_review.csv. Add the answers to question_answers.csv and re-run to apply to this job.")
                            skip_count += 1
                            discard_job()
                            continue

                        except Exception as e:
                            logger.warning("Failed to Easy apply!")
                            # print_lg(e)
                            critical_error_log("Somewhere in Easy Apply process",e)
                            failed_job(job_id, job_link, resume, date_listed, "Problem in Easy Applying", e, application_link, screenshot_name)
                            failed_count += 1
                            discard_job()
                            continue
                    else:
                        # Case 2: Apply externally
                        skip, application_link, tabs_count = external_apply(pagination_element, job_id, job_link, resume, date_listed, application_link, screenshot_name)
                        if dailyEasyApplyLimitReached:
                            print_lg("\n###############  Daily application limit for Easy Apply is reached!  ###############\n")
                            return
                        if skip: continue

                    submitted_jobs(job_id, title, company, work_location, work_style, description, experience_required, skills, hr_name, hr_link, resume, reposted, date_listed, date_applied, job_link, application_link, questions_list, connect_request)
                    if uploaded:   useNewResume = False

                    print_lg(f'Successfully saved "{title} | {company}" job. Job ID: {job_id} info')
                    current_count += 1
                    if application_link == "Easy Applied": easy_applied_count += 1
                    else:   external_jobs_count += 1
                    applied_jobs.add(job_id)
                    # After the application is safely on file, so nothing here can lose it.
                    if hiring_contacts:
                        reach_out_to_hiring_team(job_id, title, company, hiring_contacts, applied=date_applied != "Pending")
                    if application_limit_reached(): return



                # Switching to next page
                if pagination_element == None:
                    print_lg("Couldn't find pagination element, probably at the end page of results!")
                    break
                try:
                    first_card_key = first_job_card_key()
                    next_page_button = pagination_element.find_element(By.XPATH, f".//button[@aria-label='Page {current_page+1}']")
                    scroll_to_view(driver, next_page_button)
                    try:
                        next_page_button.click()
                    except ElementClickInterceptedException:
                        # The "Get job alerts" / messaging bar at the bottom covers the button.
                        driver.execute_script("arguments[0].click();", next_page_button)
                    print_lg(f"\n>-> Now on Page {current_page+1} \n")
                    # Wait for the old page's cards to be replaced before reading the list again.
                    try: WebDriverWait(driver, 15).until(lambda _d: first_job_card_key() not in (None, first_card_key))
                    except TimeoutException: pass
                except NoSuchElementException:
                    print_lg(f"\n>-> Didn't find Page {current_page+1}. Probably at the end page of results!\n")
                    break

        except TimeoutException:
            # A slow response, sign-in screen, or LinkedIn challenge used to be
            # reported as a closed browser because TimeoutException subclasses
            # WebDriverException. Keep the session alive and move to the next
            # configured role instead of closing Chrome immediately.
            try:
                failed_url = driver.current_url
            except WebDriverException:
                failed_url = "<browser session unavailable>"
            logger.error("No job cards loaded within 30 seconds. URL: %s", failed_url)
            print_lg("No job cards loaded for this role after 30 seconds. Keeping the browser open and trying the next role.")
            continue
        except (NoSuchWindowException, WebDriverException) as e:
            if browser_is_alive():
                # A page-level hiccup (a blocked click, a stale card...) used to be treated as
                # a closed browser and ended the whole run. Only this role is abandoned.
                logger.warning('Problem while working on "%s": %s', searchTerm, str(e).splitlines()[0] if str(e) else type(e).__name__)
                print_lg(f'Something went wrong on the "{searchTerm}" results. Moving to the next role.')
                try:
                    if easy_apply_modal_is_open(): discard_job()
                except Exception: pass
                continue
            logger.error("The browser window was closed or the session became invalid. Stopping.", exc_info=e)
            raise e  # let the outer handler deal with it
        except Exception as e:
            logger.error("Could not read the job listings.")
            critical_error_log("In Applier", e)
            try:
                print_lg(driver.page_source, pretty=True)
            except Exception as dump_error:
                logger.warning("Could not capture the page source; the browser may have crashed. %s", dump_error)

        
def run(total_runs: int) -> int:
    if dailyEasyApplyLimitReached or application_limit_reached() or ai_is_used_up():
        return total_runs
    print_lg("\n########################################################################################################################\n")
    print_lg(f"Date and Time: {datetime.now()}")
    print_lg(f"Cycle number: {total_runs}")
    print_lg(f"Currently looking for jobs posted within '{date_posted}' and sorting them by '{sort_by}'")
    apply_to_jobs(search_terms)
    print_lg("########################################################################################################################\n")
    # No pause between cycles: the next cycle starts straight away (user preference).
    buffer(3)
    return total_runs + 1



linkedIn_tab = False

def main() -> None:
    pyautogui.alert("Built by Mohd Rizwan\n\nhttps://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot\n\n", "LinkedIn Auto Apply Bot", "Okay")
    total_runs = 1
    try:
        global linkedIn_tab, tabs_count, useNewResume, aiClient
        alert_title = "Error Occurred. Closing Browser!"
        validate_config()
        
        if not os.path.exists(default_resume_path):
            pyautogui.alert(text='Your default resume "{}" is missing! Please update it\'s folder path "default_resume_path" in config.py\n\nOR\n\nAdd a resume with exact name and path (check for spelling mistakes including cases).\n\n\nFor now the bot will continue using your previous upload from LinkedIn!'.format(default_resume_path), title="Missing Resume", button="OK")
            useNewResume = False
        
        # Login to LinkedIn
        tabs_count = len(driver.window_handles)
        driver.get("https://www.linkedin.com/login")
        if not is_logged_in_LN(): login_LN()
        
        linkedIn_tab = driver.current_window_handle

        if use_AI:
            aiClient = create_ai_client()

        # Start applying to jobs
        driver.switch_to.window(linkedIn_tab)
        jobs_before_round = easy_applied_count + external_jobs_count
        total_runs = run(total_runs)
        while(run_non_stop):
            stop_reason = reason_to_stop(jobs_before_round)
            if stop_reason:
                print_lg(f"{stop_reason} Stopping the bot.")
                break
            jobs_before_round = easy_applied_count + external_jobs_count
            if cycle_date_posted:
                global date_posted
                date_posted = next_date_posted(date_posted)
            if alternate_sortby:
                global sort_by
                sort_by = "Most recent" if sort_by == "Most relevant" else "Most relevant"
                total_runs = run(total_runs)
                sort_by = "Most recent" if sort_by == "Most relevant" else "Most relevant"
            total_runs = run(total_runs)


    except (NoSuchWindowException, WebDriverException) as e:
        logger.error("The browser window was closed or the session became invalid. Exiting.", exc_info=e)
    except Exception as e:
        critical_error_log("In Applier Main", e)
        pyautogui.alert(e,alert_title)
    finally:
        summary = "Total runs: {}\nJobs Easy Applied: {}\nExternal job links collected: {}\nTotal applied or collected: {}\nFailed jobs: {}\nIrrelevant jobs skipped: {}\n".format(total_runs,easy_applied_count,external_jobs_count,easy_applied_count + external_jobs_count,failed_count,skip_count)
        if ai_is_used_up(): summary = "STOPPED EARLY: your AI limit is used up. Run the bot again when it resets, or pick another AI model.\n\n" + summary
        print_lg(summary)
        print_lg("\n\nTotal runs:                     {}".format(total_runs))
        print_lg("Jobs Easy Applied:              {}".format(easy_applied_count))
        print_lg("External job links collected:   {}".format(external_jobs_count))
        print_lg("                              ----------")
        print_lg("Total applied or collected:     {}".format(easy_applied_count + external_jobs_count))
        print_lg("\nFailed jobs:                    {}".format(failed_count))
        print_lg("Irrelevant jobs skipped:        {}\n".format(skip_count))
        if randomly_answered_questions: print_lg("\n\nQuestions randomly answered:\n  {}  \n\n".format(";\n".join(str(question) for question in randomly_answered_questions)))
        quotes = choice([
            "Never quit. You're one step closer than before. - Mohd Rizwan", 
            "All the best with your future interviews, you've got this. - Mohd Rizwan", 
            "Keep up with the progress. You got this. - Mohd Rizwan", 
            "If you're tired, learn to take rest but never give up. - Mohd Rizwan",
            "Success is not final, failure is not fatal, It is the courage to continue that counts. - Winston Churchill (Not a sponsor)",
            "Believe in yourself and all that you are. Know that there is something inside you that is greater than any obstacle. - Christian D. Larson (Not a sponsor)",
            "Every job is a self-portrait of the person who does it. Autograph your work with excellence. - Jessica Guidobono (Not a sponsor)",
            "The only way to do great work is to love what you do. If you haven't found it yet, keep looking. Don't settle. - Steve Jobs (Not a sponsor)",
            "Opportunities don't happen, you create them. - Chris Grosser (Not a sponsor)",
            "The road to success and the road to failure are almost exactly the same. The difference is perseverance. - Colin R. Davis (Not a sponsor)",
            "Obstacles are those frightful things you see when you take your eyes off your goal. - Henry Ford (Not a sponsor)",
            "The only limit to our realization of tomorrow will be our doubts of today. - Franklin D. Roosevelt (Not a sponsor)",
            ])
        timeSaved = (easy_applied_count * 80) + (external_jobs_count * 20) + (skip_count * 10)
        timeSavedMsg = ""
        if timeSaved > 0:
            timeSaved += 60
            timeSavedMsg = f"In this run, you saved approx {round(timeSaved/60)} mins ({timeSaved} secs)."
        msg = f"{quotes}\n\n\n{timeSavedMsg}\n\nSummary:\n{summary}\n\n\nBest regards,\nMohd Rizwan\nhttps://www.linkedin.com/in/rizwansaifi2614/"
        pyautogui.alert(msg, "Exiting..")
        print_lg(msg,"Closing the browser...")
        if tabs_count >= 10:
            msg = "NOTE: IF YOU HAVE MORE THAN 10 TABS OPENED, PLEASE CLOSE OR BOOKMARK THEM!\n\nOr it's highly likely that application will just open browser and not do anything next time!" 
            pyautogui.alert(msg,"Info")
            print_lg("\n"+msg)
        if use_AI and aiClient:
            try:
                close_ai_client(aiClient)
                print_lg(f"Closed {ai_provider} AI client.")
            except Exception as e:
                logger.warning("Failed to close AI client: %s", e)
        try:
            if driver:
                driver.quit()
        except WebDriverException as e:
            print_lg("Browser already closed.", e)
        except Exception as e: 
            critical_error_log("When quitting...", e)


if __name__ == "__main__":
    main()
