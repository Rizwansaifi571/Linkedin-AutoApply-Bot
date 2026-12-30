'''
Regression tests for the runAiBot.py fixes. Selenium can't drive a real browser here,
so the browser session is stubbed out at import time and the DOM is faked with small
objects that answer find_element / find_elements.

Each test fails if the specific bug it covers comes back.

License: MIT  (https://opensource.org/license/mit)
'''

import os
import sys
import types

import pytest
from selenium.common.exceptions import NoSuchElementException


@pytest.fixture(scope="module")
def bot():
    '''Import runAiBot with a stubbed browser session, so importing it never opens Chrome.'''
    fake_chrome = types.ModuleType("modules.open_chrome")
    fake_chrome.options = fake_chrome.driver = fake_chrome.actions = fake_chrome.wait = None
    sys.modules["modules.open_chrome"] = fake_chrome
    import runAiBot
    return runAiBot


class FakeDriver:
    '''Stand-in for the WebDriver: every XPath resolves to the same description element(s).'''

    def __init__(self, elements):
        self.elements = elements

    def find_elements(self, by, locator):
        return list(self.elements)

    def execute_script(self, *args, **kwargs):
        return None


class FakeElement:
    '''Stand-in for a WebElement: `children` maps an XPath/class to what it resolves to.'''

    def __init__(self, text="", value="", children=None):
        self.text = text
        self.value = value
        self.children = children or {}
        self.cleared = False

    def clear(self):
        self.cleared = True
        self.value = ""

    def send_keys(self, keys):
        self.value += str(keys)

    def get_attribute(self, name):
        return self.value if name == "value" else None

    def is_selected(self):
        return False

    def is_displayed(self):
        return True

    def find_element(self, by, locator):
        if locator in self.children:
            return self.children[locator]
        raise NoSuchElementException(locator)

    def find_elements(self, by, locator):
        found = self.children.get(locator)
        if isinstance(found, list):
            return found
        return [found] if found else []


# --------------------------- A: the do_actions UnboundLocalError -------------------
def test_textarea_question_without_an_earlier_text_input(bot, monkeypatch):
    '''A cover-letter textarea used to read do_actions, which only the text branch set.'''
    typed = []
    monkeypatch.setattr(bot, "human_type", lambda target, text: typed.append((target, text)), raising=False)
    monkeypatch.setattr(bot, "print_lg", lambda *a, **k: None)

    textarea = FakeElement()
    question = FakeElement(children={
        ".//textarea": textarea,
        ".//label[@for]": FakeElement(text="Cover letter"),
    })
    modal = FakeElement(children={".//div[@data-test-form-element]": [question]})

    answered = bot.answer_questions(modal, set(), "Remote")   # used to raise UnboundLocalError

    assert len(answered) == 1
    assert textarea.cleared
    assert typed and typed[0][0] is textarea       # L: typed through human_type, not send_keys


def test_text_question_is_typed_through_human_type(bot, monkeypatch):
    typed = []
    monkeypatch.setattr(bot, "human_type", lambda target, text: typed.append((target, text)), raising=False)
    monkeypatch.setattr(bot, "print_lg", lambda *a, **k: None)
    monkeypatch.setattr(bot, "question_answer_bank", {})

    text_input = FakeElement()
    question = FakeElement(children={
        ".//input[@type='text']": text_input,
        ".//label[@for]": FakeElement(text="First name"),
    })
    modal = FakeElement(children={".//div[@data-test-form-element]": [question]})

    bot.answer_questions(modal, set(), "Remote")

    assert typed == [(text_input, bot.first_name)]


# ------------------------------ K: whole-word bad words ----------------------------
@pytest.mark.parametrize("text, words, expected", [
    ("Senior JavaScript Engineer", ["java"], None),          # the #95 bug: java != javascript
    ("Strong Java and Spring experience", ["java"], "java"),
    ("Backend role, ASP.NET Core", [".NET"], ".NET"),        # leading dot must still match
    ("We use .NETWORKING gear", [".NET"], None),
    ("No C2C please", ["No C2C"], "No C2C"),                 # multi-word phrases still work
    ("Must be a US Citizen", ["us citizen"], "us citizen"),  # case insensitive
    ("Rubyists welcome", ["Ruby"], None),
])
def test_find_bad_word_matches_whole_words_only(bot, text, words, expected):
    assert bot.find_bad_word(text, words) == expected


def test_a_javascript_job_is_not_skipped_by_the_bad_word_java(bot, monkeypatch):
    monkeypatch.setattr(bot, "bad_words", ["java"])
    monkeypatch.setattr(bot, "security_clearance", True)     # keep the clearance scan out of it
    monkeypatch.setattr(bot, "current_experience", -1)
    monkeypatch.setattr(bot, "print_lg", lambda *a, **k: None)
    monkeypatch.setattr(bot, "driver",
                        FakeDriver([FakeElement(text="Senior JavaScript engineer, React and Node.")]), raising=False)

    description, experience, skip, reason, message = bot.get_job_description()

    assert skip is False
    assert description.startswith("Senior JavaScript")


# ---------- B: an unreadable job description no longer blocks the application ----------
def test_unreadable_job_description_does_not_skip_the_job(bot, monkeypatch):
    monkeypatch.setattr(bot, "driver", FakeDriver([]), raising=False)
    monkeypatch.setattr(bot, "print_lg", lambda *a, **k: None)

    description, experience, skip, reason, message = bot.get_job_description()

    assert description == "Unknown"
    assert skip is False         # by design: apply anyway, the description filters are best-effort


# ------------------ H: a run where nothing applied must not report zeros -----------
def test_non_easy_apply_job_is_counted_as_skipped(bot, monkeypatch):
    monkeypatch.setattr(bot, "easy_apply_only", True)
    monkeypatch.setattr(bot, "print_lg", lambda *a, **k: None)
    monkeypatch.setattr(bot, "skip_count", 0)

    skip, link, tabs = bot.external_apply(object(), "1", "link", "resume", None, "Easy Applied", "shot")

    assert skip is True
    assert bot.skip_count == 1


# --------------------------- C: resilient Easy Apply detection ---------------------
def test_easy_apply_detection_is_an_ordered_fallback_list(bot):
    xpaths = [xpath for _, xpath in bot.easy_apply_locators]
    assert len(xpaths) > 1                                   # fallbacks, not one brittle locator
    # Measured 2026-09-09: `id="jobs-apply-button-id"` is on the real button and is the most
    # stable anchor there is, so it leads. The openSDUIApplyFlow flag was NOT in the captured
    # DOM, so it is kept only as one of the fallbacks.
    assert "jobs-apply-button-id" in xpaths[0]
    assert any("openSDUIApplyFlow=true" in xpath for xpath in xpaths)
    assert not any("artdeco-button--3" in xpath for xpath in xpaths)

    source = open(os.path.join(os.path.dirname(__file__), os.pardir, "runAiBot.py"), encoding="utf-8").read()
    assert "artdeco-button--3" not in source                 # the size token is gone everywhere


# ------------------------------- M: the no-submit flag -----------------------------
def test_stop_before_submit_setting_is_always_defined(bot):
    assert isinstance(bot.stop_before_submit, bool)


# ------------------ results skipped before they are opened ------------------
def test_title_words_and_companies_are_checked_on_the_card(bot, monkeypatch):
    monkeypatch.setattr(bot, "title_bad_words", ["Senior", "Lead"])
    monkeypatch.setattr(bot, "title_must_have_words", [])
    monkeypatch.setattr(bot, "companies", [])
    assert bot.unwanted_card("Senior Python Developer", "Acme") == 'the title contains "Senior"'
    assert bot.unwanted_card("Leadership Programme Developer", "Acme") is None
    monkeypatch.setattr(bot, "companies", ["Google"])
    assert bot.unwanted_card("Python Developer", "Acme") and not bot.unwanted_card("Python Developer", "Google")


def test_only_titles_with_a_wanted_word_are_opened(bot, monkeypatch):
    monkeypatch.setattr(bot, "companies", [])
    monkeypatch.setattr(bot, "title_bad_words", ["Senior"])
    monkeypatch.setattr(bot, "title_must_have_words", ["AI", "Python"])
    assert bot.unwanted_card("AI/ML Engineer", "Acme") is None
    assert bot.unwanted_card("Research Assistant – Physics", "Acme") == "the title has none of the words you want"
    assert bot.unwanted_card("Maintenance Engineer", "Acme")            # "ai" inside a word does not count
    assert bot.unwanted_card("Senior Python Developer", "Acme") == 'the title contains "Senior"'
    monkeypatch.setattr(bot, "title_must_have_words", [])
    assert bot.unwanted_card("Research Assistant – Physics", "Acme") is None


@pytest.mark.parametrize("text, years", [
    ("0-2 years of experience", 0), ("0–2 years of experience", 0), ("0–4+ years", 0),   # the long dash used to read as 2 and 4
    ("2 – 6 Years", 2), ("3+ years", 3), ("1 to 3 years", 1),
])
def test_a_range_of_years_counts_from_its_lower_end(bot, text, years):
    assert bot.extract_years_of_experience(text) == years


def test_an_unwanted_card_is_counted_once(bot, monkeypatch):
    monkeypatch.setattr(bot, "title_bad_words", ["Senior"])
    monkeypatch.setattr(bot, "skip_count", 0)
    rejected = set()
    assert bot.skip_unwanted_card("1", "Senior Developer", "Acme", rejected) is True
    assert rejected == {"1"} and bot.skip_count == 1


# ------------------------- cycling the date filter -------------------------
@pytest.mark.parametrize("stop, expected", [
    (True, ["Past month", "Past week", "Past 24 hours", "Past 24 hours"]),      # used to jump straight to 24 hours
    (False, ["Past month", "Past week", "Past 24 hours", "Any time"]),
])
def test_date_filter_narrows_one_step_per_round(bot, monkeypatch, stop, expected):
    monkeypatch.setattr(bot, "stop_date_cycle_at_24hr", stop)
    current, seen = "", []                  # "" (not set) used to raise ValueError
    for _ in range(4):
        current = bot.next_date_posted(current)
        seen.append(current)
    assert seen == expected


# ---------------- gender, ethnicity, veteran and disability ----------------
RACES = ["Select an option", "Hispanic or Latino", "White (Not Hispanic or Latino)", "Asian (Not Hispanic or Latino)",
         "Native Hawaiian or Other Pacific Islander", "Two or more races", "I prefer not to answer"]

@pytest.mark.parametrize("mine, label, options, expected", [
    ("Asian", "race/ethnicity", RACES, "Asian (Not Hispanic or Latino)"),
    ("White", "what is your race?", RACES, "White (Not Hispanic or Latino)"),
    ("Hispanic/Latino", "ethnicity", RACES, "Hispanic or Latino"),
    ("Other", "ethnicity", RACES, None),                                 # not "Other Pacific Islander"
    ("Asian", "are you hispanic or latino?", ["Yes", "No"], "No"),
    ("Hispanic/Latino", "are you hispanic or latino?", ["Yes", "No"], "Yes"),
    ("Decline", "ethnicity", RACES, "Decline"),                          # mapped to "prefer not" by match_answer_to_option
    ("", "ethnicity", RACES, None),
    ("Asian", "which city do you live in?", [], None),
    ("Asian", "what is your sexual orientation?", ["Straight", "Gay"], None),
])
def test_ethnicity_setting_is_used(bot, monkeypatch, mine, label, options, expected):
    monkeypatch.setattr(bot, "ethnicity", mine)
    assert bot.personal_status_answer(label, options) == expected


def test_blank_personal_answers_stay_unanswered(bot, monkeypatch):
    for name in ("gender", "veteran_status", "disability_status"): monkeypatch.setattr(bot, name, "")
    assert [bot.personal_status_answer(q, ["Yes", "No"]) for q in ("gender", "veteran status", "disability status")] == [None] * 3


def test_experience_above_twelve_years_does_not_raise(bot):
    assert bot.extract_years_of_experience("With 50 years of history in retail") == 0


# --------------------- settings the panel allows must start the bot ---------------------
def test_blank_optional_settings_pass_validation(monkeypatch):
    from modules import validator
    for name, value in {"username": "", "password": "", "ethnicity": "", "gender": "", "use_AI": False, "llm_api_url": "",
                        "search_terms": [], "job_description": "Python role in Pune"}.items():
        monkeypatch.setattr(validator, name, value)
    validator.validate_personals(); validator.validate_search(); validator.validate_secrets()
    monkeypatch.setattr(validator, "job_description", "")
    with pytest.raises(ValueError): validator.validate_search()


def test_waiting_for_sign_in_does_not_spin(monkeypatch):
    import pyautogui
    from modules import helpers
    naps, checks = [], iter([False, False, False, True])
    monkeypatch.setattr(pyautogui, "alert", lambda *a, **k: None)       # what a run from the panel has
    monkeypatch.setattr(helpers, "sleep", naps.append)
    helpers.manual_login_retry(lambda: next(checks))
    assert naps == [5, 5, 5]
