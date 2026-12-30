'''
The bot answers from facts or not at all: strict answer-bank matching, visa answers by country,
pay units, answer types, no saved guesses, UNKNOWN from the AI, and when a run stops.
All people, numbers and companies here are made up.
'''
import csv

import pytest

from modules import question_rules as rules
from modules.ai import connections, prompts
from test_question_matching import bot, checkbox_question, dropdown, radio_group, text_question  # noqa: F401


@pytest.fixture(autouse=True)
def applicant(bot, monkeypatch):    # noqa: F811
    '''Lives in India, needs no visa there, has no Master's degree. AI off.'''
    for name, value in dict(country="India", current_city="Testpur", require_visa="No", legally_authorized="Yes",
                            us_citizenship="Other", did_masters=False, use_AI=False, print_lg=lambda *a, **k: None,
                            current_ctc="240000", current_ctc_monthly="20000", current_ctc_lakhs="2.4",
                            desired_salary="480000", desired_salary_monthly="40000", desired_salary_lakhs="4.8", expected_stipend=0).items():
        monkeypatch.setattr(bot, name, value)


def set_bank(bot, monkeypatch, **rows):    # noqa: F811
    monkeypatch.setattr(bot, "question_answer_bank", {bot.normalise_question_text(q): a for q, a in rows.items()})


# ------------------------------ expected stipend ------------------------------
@pytest.mark.parametrize("question, stipend, answer", [
    ("What stipend do you expect monthly? Keep it logical to increase your chances.", 15000, "15000"),
    ("What stipend do you expect monthly?", 0, "40000"),            # not set: desired salary / 12
    ("What is your expected monthly salary?", 15000, "40000"),
    ("What was your previous stipend?", 15000, "20000"),
])
def test_the_expected_stipend_is_only_used_for_a_stipend(bot, monkeypatch, question, stipend, answer):    # noqa: F811
    set_bank(bot, monkeypatch)
    monkeypatch.setattr(bot, "expected_stipend", stipend)
    modal, field = text_question(bot, monkeypatch, question)
    bot.answer_questions(modal, set(), "Remote")
    assert field.value == answer


# ------------------------------ matching the answer bank ------------------------------
@pytest.mark.parametrize("asked, saved", [
    ("How many years of experience do you have with MATLAB?", "How many years of experience do you have with Java?"),
    ("Do you have experience in Rust?", "Do you have experience in C++?"),
    ("Do you have experience in C?", "Do you have experience in C++?"),
    ("Do you have experience in C#?", "Do you have experience in C++?"),
    ("Do you have 6+ years of experience?", "Do you have 1+ years of experience?"),
    ("Are you based in Kochi?", "Are you based in Delhi?"),
    ("Have you worked at Acme Two?", "Have you worked at Acme One?"),
    ("What is your current CTC?", "What is your expected CTC?"),
    ("Expected salary in $?", "Expected salary in ₹?"),
    ("Are you not willing to relocate?", "Are you willing to relocate?"),
])
def test_a_different_question_never_shares_an_answer(bot, monkeypatch, asked, saved):    # noqa: F811
    set_bank(bot, monkeypatch, **{saved: "Yes 1"})
    assert bot.answer_from_question_bank(saved) == "Yes 1"
    assert bot.answer_from_question_bank(asked) is None


@pytest.mark.parametrize("asked", [
    "How many years of work experience do you have with Python?*",
    "How many year of experience do you have in Python",
])
def test_the_same_question_in_other_words_is_still_found(bot, monkeypatch, asked):    # noqa: F811
    set_bank(bot, monkeypatch, **{"How many years of experience do you have with Python?": "1"})
    assert bot.answer_from_question_bank(asked) == "1"


def test_variants_that_disagree_are_not_used(bot, monkeypatch):    # noqa: F811
    set_bank(bot, monkeypatch, **{"Experience with Python": "1", "Experience in Python": "2"})
    assert bot.answer_from_question_bank("Your experience in the Python") is None
    assert bot.answer_from_question_bank("Experience in Python") == "2"


# ------------------------------ visa and work permit ------------------------------
H1B = "Will you now or in the future require sponsorship for an employment visa (e.g., H-1B)?"


@pytest.mark.parametrize("question, location, expected", [
    (H1B, "Pune, Maharashtra, India", "No"),
    (H1B, "Pune City", "No"),
    (H1B, "Unknown", "No"),
    (H1B, "Boston, MA", "Yes"),
    (H1B, "United States", "Yes"),
    ("Will you require sponsorship to work in the United States?", "Pune, Maharashtra, India", "Yes"),
    ("Do you require visa sponsorship to work in the UK?", "India", "Yes"),
    ("Do you need sponsorship to work in India?", "Boston, MA", "No"),
    ("Are you legally authorized to work in the United States?", "India", "No"),
    ("Are you authorized to work in India?", "India", "Yes"),
    ("Are you authorized to work in the country where this job is located?", "Berlin, Germany", "No"),
    ("Are you legally authorized to work in the U.S. without sponsorship?", "India", "No"),
    ("Are you authorized to work here without visa sponsorship?", "India", "Yes"),
    ("Are you authorized to work in the United States and do not require sponsorship?", "India", "No"),
    ("Do you require a work authorization?", "India", "No"),
])
def test_visa_answers_follow_the_country(bot, monkeypatch, question, location, expected):    # noqa: F811
    modal, mouse, _ = radio_group(bot, monkeypatch, question, ["Yes", "No"])
    bot.answer_questions(modal, set(), location)
    assert mouse.clicked.text == expected


def test_a_saved_sponsorship_answer_is_not_reused_for_a_job_abroad(bot, monkeypatch):    # noqa: F811
    set_bank(bot, monkeypatch, **{H1B: "No"})
    for location, expected in (("India", "No"), ("Boston, MA", "Yes")):
        modal, mouse, _ = radio_group(bot, monkeypatch, H1B, ["Yes", "No"])
        bot.answer_questions(modal, set(), location)
        assert mouse.clicked.text == expected


@pytest.mark.parametrize("question", ["Are you a citizen of Cuba or Syria?", "Will you require a work permit in the country where you currently reside?"])
def test_saved_answers_that_do_not_depend_on_the_job_are_kept(bot, monkeypatch, question):    # noqa: F811
    set_bank(bot, monkeypatch, **{question: "No"})
    assert bot.saved_answer(question, "Boston, MA") == "No"


@pytest.mark.parametrize("question", [
    "We cannot offer visa sponsorship. Are you able to move forward?",
    "Do you hold a valid B1 visa?",
    "What is your work authorization status?",
    "Do you have an agreement that restricts your right to work for us?",
    "Have you worked with a payment network (Visa/Mastercard)?",
])
def test_the_word_visa_alone_is_not_a_sponsorship_question(bot, question):    # noqa: F811
    assert bot.work_authorization_answer(question.lower(), "India") is None


# ------------------------------ degrees ------------------------------
@pytest.mark.parametrize("question", ["Do you have a Master's degree?", "Have you completed a master's degree in Computer Science?", "Do you hold a PhD?"])
def test_a_masters_degree_question_gets_no(bot, monkeypatch, question):    # noqa: F811
    monkeypatch.setattr(bot, "resume_context", "Bachelor of Technology in Engineering, degree, college")
    modal, mouse, _ = radio_group(bot, monkeypatch, question, ["Yes", "No"])
    bot.answer_questions(modal, set(), "India")
    assert mouse.clicked.text == "No"


@pytest.mark.parametrize("question", ["Do you have a degree in Law?", "Do you have 5+ years of full stack experience?", "Are you a certified Scrum Master?"])
def test_words_in_the_resume_do_not_make_an_answer_yes(bot, monkeypatch, question):    # noqa: F811
    monkeypatch.setattr(bot, "resume_context", "Bachelor degree, engineering, full stack, frontend, backend")
    modal, mouse, _ = radio_group(bot, monkeypatch, question, ["Yes", "No"])
    bot.answer_questions(modal, set(), "India")
    assert mouse.clicked is None and bot.unanswered_questions


# ------------------------------ pay ------------------------------
@pytest.mark.parametrize("question, expected", [
    ("What is your current CTC?", "240000"),
    ("What is your expected annual salary?", "480000"),
    ("Current CTC (in LPA)", "2.4"),
    ("Expected CTC in lac", "4.8"),
    ("What is your current monthly in-hand salary?", "20000"),
    ("Expected stipend", "40000"),
    ("Last drawn stipend", "20000"),
    ("What is your current CTC in USD?", ""),
    ("Expected salary (AED)", ""),
    ("What is your expected bonus?", ""),
    ("What is your current and expected CTC?", ""),
    ("What is your annual salary?", ""),
    ("Are you comfortable with a salary of 15000?", ""),
    ("How many years of experience do you have with payroll?", ""),
])
def test_pay_uses_the_unit_of_the_question(bot, monkeypatch, question, expected):    # noqa: F811
    modal, field = text_question(bot, monkeypatch, question)
    bot.answer_questions(modal, set(), "India")
    assert field.value == expected
    assert bool(bot.unanswered_questions) == (expected == "")


def test_rupees_are_not_typed_into_a_job_abroad(bot, monkeypatch):    # noqa: F811
    modal, field = text_question(bot, monkeypatch, "What is your expected salary?")
    set_bank(bot, monkeypatch, **{"What is your expected salary?": "480000"})
    bot.answer_questions(modal, set(), "Boston, MA")
    assert field.value == ""


def test_plain_numbers_have_no_useless_decimals():
    assert [rules.plain_number(n) for n in (40000.0, 2.4, 6.0, 8.5)] == ["40000", "2.4", "6", "8.5"]


# ------------------------------ the kind of answer ------------------------------
def test_how_many_needs_a_number(bot, monkeypatch):    # noqa: F811
    question = "How many projects have you built?"
    set_bank(bot, monkeypatch, **{question: "Yes"})
    assert bot.answer_from_question_bank(question) is None
    set_bank(bot, monkeypatch, **{question: "2"})
    assert bot.answer_from_question_bank(question) == "2"


@pytest.mark.parametrize("number, options, picked", [
    ("1", ["Less than 1 year", "1-2 years", "3+ years"], 1),
    ("1", ["10+", "0", "1"], 2),
    ("1", ["2-4 years", "5+ years"], None),
    ("0", ["0-1 years", "1-3 years"], 0),
    ("4", ["1/5", "4"], 1),
])
def test_a_number_picks_the_option_that_holds_it(bot, number, options, picked):    # noqa: F811
    assert bot.match_answer_to_option(number, options) == picked


def test_a_placeholder_is_never_an_answer(bot, monkeypatch):    # noqa: F811
    set_bank(bot, monkeypatch, **{"Which shift do you prefer?": "Select an option"})
    modal, select = dropdown(bot, monkeypatch, "Which shift do you prefer?", ["Select an option", "Day", "Night"])
    bot.answer_questions(modal, set(), "India")
    assert select.picked is None and bot.unanswered_questions


@pytest.mark.parametrize("question", ["Are you willing to relocate to our Pune location?", "Name of your college", "What is your code editor?"])
def test_a_word_in_the_question_does_not_pull_in_a_wrong_setting(bot, monkeypatch, question):    # noqa: F811
    modal, field = text_question(bot, monkeypatch, question)
    bot.answer_questions(modal, set(), "India")
    assert field.value == "" and bot.unanswered_questions


# ------------------------------ old answers that LinkedIn filled in ------------------------------
@pytest.mark.parametrize("overwrite, blocked", [(True, True), (False, False)])
def test_an_unconfirmed_prefilled_answer_stops_the_application(bot, monkeypatch, overwrite, blocked):    # noqa: F811
    question = "How many years of experience do you have with COBOL?"
    monkeypatch.setattr(bot, "overwrite_previous_answers", overwrite)
    modal, _ = text_question(bot, monkeypatch, question, value="1")
    bot.answer_questions(modal, set(), "India")
    assert bot.unverified_answers == ({question} if blocked else set())


def test_a_prefilled_email_is_not_a_guess(bot, monkeypatch):    # noqa: F811
    monkeypatch.setattr(bot, "overwrite_previous_answers", True)
    modal, field = text_question(bot, monkeypatch, "Email address", value="someone@example.com")
    bot.answer_questions(modal, set(), "India")
    assert field.value == "someone@example.com" and not bot.unverified_answers


# ------------------------------ questions_to_review.csv ------------------------------
def test_answers_waiting_for_review_are_never_used(bot, monkeypatch, tmp_path):    # noqa: F811
    header = "question_text,answer,field_type,created_at\n"
    (tmp_path / "bank.csv").write_text(header + "Known?,No,radio,x\n", encoding="utf-8")
    (tmp_path / "review.csv").write_text(header + "Waiting?,Yes,radio,x\n", encoding="utf-8")
    monkeypatch.setattr(bot, "question_review_file", str(tmp_path / "review.csv"))
    monkeypatch.setattr(bot, "question_answer_bank", bot.load_question_answer_bank(str(tmp_path / "bank.csv")))
    assert bot.answer_from_question_bank("Known?") == "No"
    modal, mouse, _ = radio_group(bot, monkeypatch, "Waiting?", ["Yes", "No"])
    bot.answer_questions(modal, set(), "India")
    assert mouse.clicked is None and bot.unanswered_questions


@pytest.mark.parametrize("fallback", [True, False])
def test_a_guess_is_logged_without_its_answer(bot, monkeypatch, tmp_path, fallback):    # noqa: F811
    review = tmp_path / "review.csv"
    monkeypatch.setattr(bot, "question_review_file", str(review))
    monkeypatch.setattr(bot, "fallback_yes_and_1", fallback)
    for modal in (radio_group(bot, monkeypatch, "Do you know COBOL?", ["Yes", "No"])[0],
                  dropdown(bot, monkeypatch, "Do you know Fortran?", ["Select an option", "Yes", "No"])[0],
                  text_question(bot, monkeypatch, "How many years of experience do you have with Ada?")[0]):
        bot.answer_questions(modal, set(), "India")
    with review.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 3 and {row["answer"] for row in rows} == {""}


# ------------------------------ AI ------------------------------
class _Model:
    def __init__(self, reply): self.reply = reply
    def invoke(self, prompt):
        self.prompt = prompt
        return type("Message", (), {"content": self.reply})()


@pytest.mark.parametrize("reply", ["UNKNOWN", "unknown.", '"UNKNOWN"'])
@pytest.mark.parametrize("options", [None, ["Yes", "No"], ["Yes", "No", "Unknown"]])
def test_an_unsure_ai_gives_no_answer(reply, options):
    client = connections.AIClient(_Model(reply))
    assert connections.answer_question(client, "Do you know COBOL?", options=options, question_type="single_select" if options else "text") == ""


@pytest.mark.parametrize("reply, options, expected", [
    ("No", ["Not sure", "Yes"], "No"),
    ("1", ["10+ years", "0"], "1"),
    ("Yes.", ["Yes", "No"], "Yes"),
])
def test_an_ai_answer_is_not_forced_onto_a_lookalike_option(reply, options, expected):
    client = connections.AIClient(_Model(reply))
    assert connections.answer_question(client, "Pick one", options=options, question_type="single_select") == expected


def test_the_prompt_gives_the_facts_and_forbids_guessing():
    client = connections.AIClient(_Model("UNKNOWN"))
    connections.answer_question(client, "Do you know COBOL?", user_information_all="FACT: knows Python")
    assert "FACT: knows Python" in client.model.prompt and "UNKNOWN" in client.model.prompt
    assert "prefer" not in prompts.ai_answer_prompt


# ------------------------------ when a run stops ------------------------------
@pytest.mark.parametrize("sent, limit, reached", [(34, 35, False), (35, 35, True), (500, 0, False)])
def test_the_application_limit(bot, monkeypatch, sent, limit, reached):    # noqa: F811
    monkeypatch.setattr(bot, "easy_applied_count", sent)
    monkeypatch.setattr(bot, "max_applications_per_run", limit)
    started = []
    monkeypatch.setattr(bot, "apply_to_jobs", lambda terms: started.append(1))
    monkeypatch.setattr(bot, "buffer", lambda *a: None)
    assert bot.application_limit_reached() is reached
    bot.run(1)
    assert bool(started) is not reached


def test_a_round_without_new_applications_ends_the_run(bot, monkeypatch):    # noqa: F811
    monkeypatch.setattr(bot, "easy_applied_count", 4)
    monkeypatch.setattr(bot, "external_jobs_count", 0)
    monkeypatch.setattr(bot, "max_applications_per_run", 35)
    monkeypatch.setattr(bot, "dailyEasyApplyLimitReached", False)
    assert "no new applications" in bot.reason_to_stop(4)
    assert bot.reason_to_stop(3) is None
