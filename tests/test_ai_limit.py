'''
When the AI limit is used up the run stops, instead of skipping one job after another.
No real AI and no browser.
'''
import pytest

from modules.ai import connections
from test_question_matching import bot  # noqa: F401

PER_DAY = "429 RESOURCE_EXHAUSTED. Quota exceeded: requests per day limit exceeded on Free Tier. Please retry in 30s."
PER_MINUTE = "429 RESOURCE_EXHAUSTED. Quota exceeded: requests per minute limit exceeded."
NO_CREDIT = "Error code: 429 - You exceeded your current quota, code: insufficient_quota"
OUTAGE = "503 UNAVAILABLE. This model is currently experiencing high demand."


class _Model:
    '''Fails with each error in turn, then answers.'''
    def __init__(self, *errors): self.errors, self.calls = list(errors), 0
    def invoke(self, prompt):
        self.calls += 1
        if self.errors: raise RuntimeError(self.errors.pop(0))
        return type("Message", (), {"content": "Yes"})()


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(connections, "_ai_limit_reached", False)
    monkeypatch.setattr(connections, "_ai_unavailable", False)
    monkeypatch.setattr(connections, "AI_MINUTE_LIMIT_WAIT_SECONDS", 0)
    connections._answer_cache.clear()


@pytest.mark.parametrize("errors, answer, used_up", [
    ([PER_DAY], "", True),
    ([NO_CREDIT], "", True),
    ([PER_MINUTE], "Yes", False),               # waited out
    ([PER_MINUTE, PER_MINUTE], "", True),
    ([OUTAGE], "", False),                      # an outage is not a used-up limit
])
def test_which_errors_mean_the_limit_is_used_up(errors, answer, used_up):
    client = connections.AIClient(_Model(*errors))
    assert connections.answer_question(client, "Do you know Python?") == answer
    assert connections.ai_limit_reached() is used_up
    connections.reset_ai_availability()         # called for every new search role
    assert connections.ai_limit_reached() is used_up


def test_the_user_is_told_once(monkeypatch):
    said = []
    monkeypatch.setattr(connections, "print_lg", lambda *a, **k: said.append(str(a[0])))
    for question in ("One?", "Two?"):
        connections.reset_ai_availability()
        connections.answer_question(connections.AIClient(_Model(PER_DAY)), question)
    assert len([line for line in said if "Your AI limit is used up" in line]) == 1


@pytest.fixture
def used_up(bot, monkeypatch):    # noqa: F811
    monkeypatch.setattr(bot, "use_AI", True)
    monkeypatch.setattr(bot, "ai_limit_reached", lambda: True, raising=False)
    monkeypatch.setattr(bot, "reset_ai_availability", lambda: None, raising=False)
    monkeypatch.setattr(bot, "dailyEasyApplyLimitReached", False)
    monkeypatch.setattr(bot, "print_lg", lambda *a, **k: None)
    monkeypatch.setattr(bot, "buffer", lambda *a: None)
    return bot


def test_a_used_up_limit_ends_a_non_stop_run(used_up, monkeypatch):
    started = []
    monkeypatch.setattr(used_up, "apply_to_jobs", lambda terms: started.append(1))
    assert "AI limit" in used_up.reason_to_stop(-1)
    assert used_up.run(1) == 1 and not started


def test_no_further_job_is_opened(used_up, monkeypatch):
    opened, searched = [], []
    fake = lambda name, value: monkeypatch.setattr(used_up, name, value)    # noqa: E731
    fake("driver", type("Driver", (), {"get": lambda self, url: searched.append(url)})())
    fake("WebDriverWait", lambda *a: type("Wait", (), {"until": lambda self, check: True})())
    for name, value in dict(get_applied_job_ids=set(), search_has_no_results=False, visible_job_results=["job 1", "job 2"],
                            get_page_info=(None, 1), keep_page_active=None, _search_url="search").items():
        fake(name, lambda *a, _value=value: _value)
    fake("get_job_main_details", lambda *a: opened.append(a))
    used_up.apply_to_jobs(["Role one", "Role two"])
    assert opened == [] and len(searched) == 1


def test_without_ai_nothing_changes(used_up, monkeypatch):
    monkeypatch.setattr(used_up, "use_AI", False)
    assert used_up.ai_is_used_up() is False


def test_the_yc_bot_sends_nothing_after_the_limit(bot, monkeypatch):    # noqa: F811
    import runYCBot as yc       # `bot` has stubbed the browser
    applied, sent = [], [0]
    monkeypatch.setattr(yc, "driver", type("Driver", (), {"get": lambda self, url: None})())
    monkeypatch.setattr(yc, "use_AI", True)
    monkeypatch.setattr(yc, "ai_limit_reached", lambda: True, raising=False)
    for name, value in dict(pause=None, check_rate_limit=None, print_lg=None, collect_job_links=["job/1", "job/2"], job_id="1",
                            read_job=("Intern", "Samplecorp", "Python"), banned_word=None, write_message="Hello").items():
        monkeypatch.setattr(yc, name, lambda *a, _value=value, **k: _value)
    monkeypatch.setattr(yc, "apply_with_message", lambda *a: applied.append(a))
    yc.run_terms(object(), ["Role one", "Role two"], set(), sent)
    assert applied == [] and sent == [0]
