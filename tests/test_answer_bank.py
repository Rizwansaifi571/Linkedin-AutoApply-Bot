'''
Checks the saved answers in `all excels/question_answers.csv` against facts that must never be
wrong on an application. That file is personal and git-ignored, so the check on it is skipped
when it is missing; the rules themselves are always tested on made-up rows.
'''
import csv
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "all excels" / "question_answers.csv"
CONFIG = ROOT / "user_config.json"
COLUMNS = ["question_text", "answer", "field_type", "created_at"]
GRADUATION_YEAR = "2027"


def my_cgpa() -> str:
    '''My CGPA from the facts in the git-ignored user_config.json, or a made-up one without them.'''
    facts = json.loads(CONFIG.read_text(encoding="utf-8"))["questions"].get("user_information_all", "") if CONFIG.exists() else ""
    found = re.search(r"\bCGPA (\d+\.\d+)", facts)
    return found.group(1) if found else "9.99"


CGPA = my_cgpa()
MY_EMPLOYERS = ("eyes now", "epigenome", "shivoham")
NCR = r"\b(delhi|dellhi|ncr|noida|gurgaon|gurugram|ghaziabad|faridabad|india)\b"

CITY = r"(Pune|Mumbai|Bangalore|Bengaluru|Chennai|Hyderabad)"
LIVES_IN = re.compile(r"\b(are you|do you|is your)\b.{0,40}\b(based (in|out)|located|locating|local to|resid\w*|"
                      r"live in|living in|stay in|staying|current location)\b"
                      r"|\bare you (currently )?(from|in) " + CITY + r"\b|^are you from (?!software)"
                      r"|^current location .+\?", re.IGNORECASE)
WILLING = re.compile(r"relocat|willing|move to|ready to", re.IGNORECASE)
WORKED_AT = re.compile(r"\b([Hh]ave|[Ww]ere|[Aa]re|[Hh]as) you\b.{0,40}\b(worked (at|with|for)|employed (at|by)|employee of|working for)"
                       r"\s+(?=[A-Z])"
                       r"(?!AWS|Azure|Python|Flask|Machine|Docker|Git|LLM|Lang|Post|Pand|Num|Cloudflare|REST|SQL|React|Node|AI|U\.?S)")
TWO_PLUS_YEARS = re.compile(r"(?<![\d–-])\b([2-9]|1\d)\s*\+?\s*(or more\s+)?(([-–]|to)\s*\d+\s*\+?\s*)?(more\s+)?years?\b", re.IGNORECASE)
CURRENT_PAY = re.compile(r"\b(current|curent|last drawn|cctc|present|previous)\b.*\b(ctc|salary|compensation|stipend|pay)\b"
                         r"|\bcctc\b|\b(ctc|salary|compensation)\b.*\bcurrent\b", re.IGNORECASE)


def problems(rows: list[dict]) -> list[str]:
    '''Every rule broken by `rows`, as readable lines.'''
    found = []
    for row in rows:
        question, answer = row["question_text"], row["answer"].strip()
        low, says_yes = question.lower(), answer.lower().startswith("yes")

        def bad(why): found.append(f"{why}: {question[:120]!r} -> {answer[:60]!r}")

        if not answer or answer.lower() == "select an option":
            bad("blank answer")
        if re.search(r"\bc?gpa\b|\bcpi\b|grade point", low) and not re.search(r"master|10th|12th", low) \
                and re.search(r"\d", answer) and CGPA not in answer:
            bad("CGPA is not " + CGPA)
        if re.search(r"graduat|pass(ing|[- ]?out)|end year|complete.*(degree|graduation|education)", low):
            if any(year != GRADUATION_YEAR for year in re.findall(r"\b20\d\d\b", answer)):
                bad("graduation year is not " + GRADUATION_YEAR)
        if CURRENT_PAY.search(low) and not re.search(r"variable|bonus|stock|rsu", low) \
                and re.fullmatch(r"0+([.,]0+)?", answer):
            bad("current pay is 0")
        if low.startswith("how many") and not re.search(r"\d", answer):
            bad('"how many" answer is not a number')
        if says_yes and LIVES_IN.search(question) and not WILLING.search(low) and not re.search(NCR, low) \
                and not re.search(r"background|year,|degree|college|university|country", low):
            bad("lives outside Delhi NCR")
        if says_yes and WORKED_AT.search(question) and not any(name in low for name in MY_EMPLOYERS):
            bad("worked at a company that is not in my list")
        if says_yes and re.search(r"year", low) and "18 years" not in low and TWO_PLUS_YEARS.search(low) \
                and not re.search(r"age|\bbond\b|graduate", low):
            bad("claims 2+ years")
    return found


@pytest.mark.parametrize("question, answer", [
    ("What is your CGPA?", "8"),
    ("Which year did you graduate?", "2026"),
    ("What is your current CTC?", "0"),
    ("What is your current CTC per annum (in INR lakhs)?", "0.0"),
    ("How many years of experience do you have in AI/ML?", "Yes"),
    ("Are you based in Bangalore?", "Yes"),
    ("Current Location Pune?", "Yes"),
    ("Is your current location Mumbai?", "Yes"),
    ("Are you in Pune currently?", "Yes"),
    ("Have you previously worked with WNS?", "Yes"),
    ("Were you previously employed at PhonePe?", "Yes"),
    ("Are you a current or former employee of KPMG?", "Yes - Current or former employee of KPMG"),
    ("Do you have 2+ years of experience in data engineering?", "Yes"),
    ("Do you have at least 3 years' experience with APIs?", "Yes"),
    ("This role requires 2–6 years of experience. Do you meet this requirement?", "Yes"),
    ("What is your year of graduation?", "Select an option"),
])
def test_a_wrong_answer_is_caught(question, answer):
    assert problems([{"question_text": question, "answer": answer}])


@pytest.mark.parametrize("question, answer", [
    ("Percentage in 10th class / CGPA", "90"),
    ("What is the current Variable pay/Performance bonus?", "0"),
    ("Are you based in Delhi NCR?", "Yes"),
    ("Are you currently based in, or willing to relocate to, Bengaluru?", "Yes"),
    ("Are you 18 years of age or older?", "Yes"),
    ("Do you have 2+ years of experience?", "No"),
    ("Have you worked with AWS?", "Yes"),
    ("Are you comfortable working from our Mumbai office?", "Yes"),
    ("1-2 years of hands-on experience in software development", "Yes"),
])
def test_a_correct_answer_passes(question, answer):
    assert problems([{"question_text": question, "answer": answer}]) == []


@pytest.mark.skipif(not BANK.exists(), reason="no personal answer bank on this computer")
def test_my_answer_bank_has_no_wrong_facts():
    with BANK.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.reader(file))
    assert rows[0] == COLUMNS
    assert [i for i, row in enumerate(rows, 1) if len(row) != 4] == [], "rows without exactly 4 columns"
    found = problems([dict(zip(COLUMNS, row)) for row in rows[1:]])
    assert not found, "\n" + "\n".join(found)
