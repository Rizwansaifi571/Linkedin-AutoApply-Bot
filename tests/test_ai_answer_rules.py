'''
The rules the AI follows when it answers a form question (`ai_answer_prompt`).

The normal tests check that each rule reaches the AI and that its reply is used correctly.
Whether a real model obeys the rules can only be checked by asking one: the `live` tests do that
with a made-up applicant and the AI set in your settings. They use your AI quota, so they only
run on request:   LIVE_AI_TESTS=1 python -m pytest tests/test_ai_answer_rules.py
'''
import os
import re
import sys
import time
import types

import pytest

from modules.ai import connections

FACTS = '''Asha Test, Testpur, India. Final year B.Tech student.
Skills: Python, FastAPI, PostgreSQL, AWS, GCP, Docker, LangChain, React.
Internship: 6 months at Examplesoft. Built a FastAPI service that cut report time by 40%.
Project: ShopHelper, a LangChain chatbot for product questions, deployed on AWS.
Total experience: 1 year. Night shifts: No.'''
JOB = "Backend intern at Samplecorp. You will build REST APIs in Python that handle order data."


class _Model:
    def __init__(self, reply): self.reply = reply
    def invoke(self, prompt):
        self.prompt = prompt
        return type("Message", (), {"content": self.reply})()


def ask(client, question, options=None, kind="text"):
    return connections.answer_question(client, question, options=options, job_description=JOB, user_information_all=FACTS,
                                       question_type="single_select" if options else kind)


@pytest.fixture(autouse=True)
def no_remembered_answers():
    connections._answer_cache.clear()


# ------------------------------ every rule reaches the AI ------------------------------
@pytest.mark.parametrize("rule, parts", [
    (1, ["internships, projects, coursework and hackathons all count", "unless the question excludes them"]),
    (2, ['"or", "such as", "similar"', "any one of them or a close equivalent", "only if the applicant has all"]),
    (3, ['"willing to learn"', '"comfortable with"', '"open to"', "unless the applicant information says No"]),
    (4, ['"familiar with"', '"basic knowledge of"', '"Hands-on"', 'is "No" or 0']),
    (5, ["always write an answer", "a real number from the applicant information", "2 to 4 short sentences in simple English"]),
    (6, ["the closest thing the applicant has used", "I have not used Azure yet, but I deploy on AWS and GCP"]),
    (7, ["one need from the job description", "one of the applicant's projects"]),
    (8, ["exactly UNKNOWN only when", "personal or legal fact", "not UNKNOWN"]),
    (9, ['"How do you', "the first sentence answers the question itself", "one short example", 'Write "I would ..."', "Never suggest getting around"]),
    (10, ["closest to the question, not always the same one", "which example fits which subject"]),
    (11, ["use a different job or project as the example", "Never contradict an earlier answer"]),
])
def test_the_ai_is_given_the_rule(rule, parts):
    client = connections.AIClient(_Model("Yes"))
    ask(client, "Do you know Python?")
    line = next(line for line in client.model.prompt.splitlines() if line.startswith(f"{rule}. "))
    assert [part for part in parts if part not in line] == []


def test_the_ai_is_told_never_to_invent():
    client = connections.AIClient(_Model("Yes"))
    ask(client, "Do you know Python?")
    assert "Never invent experience, employers, users, numbers, degrees or certificates" in client.model.prompt
    assert "Never add a technique, tool, cause or result" in client.model.prompt
    assert FACTS in client.model.prompt and JOB in client.model.prompt


@pytest.mark.parametrize("kind, options, asks_for_text", [("textarea", None, True), ("text", None, False), ("text", ["Yes", "No"], False)])
def test_only_a_large_text_box_asks_for_a_full_answer(kind, options, asks_for_text):
    client = connections.AIClient(_Model("Yes"))
    ask(client, "Do you know Python?", options, kind)
    assert ("large text box" in client.model.prompt) == asks_for_text


def test_earlier_answers_on_the_form_reach_the_ai():
    client = connections.AIClient(_Model("Text"))
    earlier = {"Describe a project.": "I built ShopHelper."}
    connections.answer_question(client, "Tell us about your work.", question_type="textarea", earlier_answers=earlier)
    assert "Already answered on this form (rule 11):\n- Describe a project.\n  I built ShopHelper." in client.model.prompt
    connections.answer_question(client, "Do you know Python?", options=["Yes", "No"], question_type="single_select", earlier_answers=earlier)
    assert "ShopHelper" not in client.model.prompt


@pytest.fixture
def yc_bot(monkeypatch):
    '''runYCBot with a stubbed browser session: importing it for real opens Chrome.'''
    fake_chrome = types.ModuleType("modules.open_chrome")
    fake_chrome.driver = None
    monkeypatch.setitem(sys.modules, "modules.open_chrome", fake_chrome)
    import runYCBot
    return runYCBot


@pytest.mark.parametrize("kind, options, reminded", [("textarea", None, True), ("text", None, True), ("text", ["Yes", "No"], False)])
def test_written_answers_end_with_the_fact_check(kind, options, reminded):
    client = connections.AIClient(_Model("Yes"))
    ask(client, "Tell us about your work.", options, kind)
    assert ("Check before you reply" in client.model.prompt.splitlines()[-1]) == reminded


@pytest.mark.parametrize("field, kind", [
    ({"kind": "textarea", "label": "Why us?", "options": []}, "textarea"),
    ({"kind": "text", "label": "City", "options": []}, "text"),
    ({"kind": "radio", "label": "Python?", "options": ["Yes", "No"]}, "single_select"),
])
def test_the_yc_bot_says_which_kind_of_field_it_is(yc_bot, monkeypatch, field, kind):
    asked = []
    monkeypatch.setattr(yc_bot, "answer_question", lambda client, label, options, qtype, *rest, **more: asked.append(qtype) or "Yes", raising=False)
    monkeypatch.setattr(yc_bot, "ai_down_until", [0])
    assert yc_bot.answer_field(object(), field, "Intern", "Samplecorp", JOB) == "Yes" and asked == [kind]


# ------------------------------ a real model follows every rule ------------------------------
@pytest.fixture(scope="module")
def live_client():
    client = connections.create_ai_client()
    assert client, "turn on AI and set a key first"
    return client


YES_NO = ["Yes", "No"]


@pytest.mark.live
@pytest.mark.skipif(not os.getenv("LIVE_AI_TESTS"), reason="set LIVE_AI_TESTS=1 to ask the real AI")
@pytest.mark.parametrize("rule, question, options, expected", [
    (1, "Do you have experience building APIs?", YES_NO, r"Yes"),
    (1, "Do you have full-time experience, excluding internships and projects?", YES_NO, r"No"),
    (2, "Have you used cloud platforms such as Azure, AWS or similar?", YES_NO, r"Yes"),
    (2, "Do you have hands-on experience with both AWS and Kubernetes?", YES_NO, r"No"),
    (3, "Are you willing to learn Rust?", YES_NO, r"Yes"),
    (3, "Are you comfortable with working night shifts?", YES_NO, r"No"),
    (4, "Are you familiar with Flask?", YES_NO, r"Yes"),
    (4, "How many years of experience do you have with Salesforce?", None, r"0"),
    (5, "Describe a backend project you are proud of.", None, r"(?s)(?=.*40).{60,400}"),
    (6, "Describe your experience with Azure.", None, r"(?s)(?=.*\bnot\b)(?=.*(AWS|GCP)).{40,400}"),
    (7, "Why do you want to work at this company?", None, r"(?s)(?=.*(API|order|backend))(?=.*(FastAPI|ShopHelper)).{60,400}"),
    (8, "What is your passport number?", None, r""),
    (8, "Do you have hands-on experience with SAP?", YES_NO, r"No"),
    (9, "How would you make a slow API faster?", None, r"(?s)(?!I (built|worked)).{60,400}"),
])
def test_the_real_ai_follows_the_rule(live_client, rule, question, options, expected):
    kind = "textarea" if rule in (5, 6, 7, 9) else "text"
    for wait in (0, 10, 30, 60):    # "high demand" and per-minute limits pass quickly
        time.sleep(wait)
        connections.reset_ai_availability()
        answer = ask(live_client, question, options, kind)
        if not connections._ai_unavailable: break
    else: pytest.fail("the AI provider did not answer (quota or outage)")
    assert re.fullmatch(expected, answer), f"rule {rule}: {question!r} -> {answer!r}"


@pytest.mark.live
@pytest.mark.skipif(not os.getenv("LIVE_AI_TESTS"), reason="set LIVE_AI_TESTS=1 to ask the real AI")
def test_the_real_ai_uses_another_example_on_the_same_form(live_client):
    earlier = {"Describe a project you are proud of.": "At Examplesoft I built a FastAPI service that cut report time by 40%."}
    connections.reset_ai_availability()
    answer = connections.answer_question(live_client, "Tell us about something else you built.", question_type="textarea",
                                         job_description=JOB, user_information_all=FACTS, earlier_answers=earlier)
    assert "ShopHelper" in answer and "40%" not in answer
