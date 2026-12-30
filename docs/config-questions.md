# `config/questions.py` — Easy Apply answers

What the tool should say when an application asks you something. Open
`config/questions.py`, or use the **Profile** and **Run settings** tabs of the control panel.

## Resume

| Setting | What it is |
|---|---|
| `default_resume_path` | Relative path to the resume to upload, e.g. `"all resumes/default/resume.pdf"`. **Optional** — if the file is not found, the tool keeps using the resume you last uploaded to LinkedIn |

## Experience and profile

| Setting | What it is |
|---|---|
| `years_of_experience` | A number in quotes, e.g. `"6"`. This is what gets typed into "how many years of experience do you have" questions. It is **not** the same as `current_experience` in [`config/search.py`](config-search.md), which decides whether a job is skipped |
| `website` | Portfolio URL, or `""` to leave the question unanswered |
| `linkedIn` | Your LinkedIn profile URL |
| `linkedin_headline` | Your headline, e.g. `"Full Stack Developer with Masters in Computer Science and 4+ years of experience"`, or `""` |
| `linkedin_summary` | Your summary. Use `\n` for line breaks in a `"..."` string, or use `"""..."""` and write it across lines |
| `cover_letter` | Your cover letter. Same formatting rules as the summary |
| `user_information_all` | Free-form facts about you, and rules for answering, that the **AI** must use — name, years of experience, key skills, location, work authorization, anything an answer might need. The AI never adds experience that is not here: a skill you leave out gets No, 0 or "I have not used it yet". When a personal or legal fact is missing, the question is logged and the job is skipped. Only used when AI is on (see [secrets](config-secrets.md)) |
| `recent_employer` | Name of your most recent employer, e.g. `"Not Applicable"` |
| `confidence_level` | `"1"` to `"10"` in quotes. Used for "on a scale of 1-10, how much experience do you have..." questions |

Leaving any of these as `""` means the question is left unanswered. Some companies make
them compulsory.

## CSV answer history

For questions that vary by employer, append answers to
[`all excels/question_answers.csv`](../all%20excels/question_answers.csv) using this header:

```csv
question_text,answer,field_type,created_at
How many years of experience do you have in Ticketing Tools?,0,text,2026-09-30T10:00:00Z
```

The bot loads this file before asking AI for an answer. Question labels are normalized, common
validation prefixes are ignored, and a variant matches only when nothing but filler words differ: a
different city, company, skill, currency or number of years is a different question. When the
same question appears more than once, the last non-empty row wins, so the file can be an
append-only export like the one produced by your application history. `field_type` and
`created_at` are retained for compatibility and auditing; matching uses `question_text`.

Questions that are not in the answer bank are also recorded in
[`all excels/questions_to_review.csv`](../all%20excels/questions_to_review.csv). An answer from your
settings or AI is saved in the `answer` column; it is empty when there was no answer or only a
guess. The bot never uses an answer from this file. Review those rows,
correct them if needed, and append the approved rows to `question_answers.csv`. Duplicate review
rows are suppressed.

CSV answers are used for dropdowns, radio buttons, text fields, textareas, and ordinary skill
checkboxes. Legal consent, certification, background-check, and similar attestation checkboxes
still require a manual click, unless you turn on `tick_consent_boxes`. Even then, a box that states a
fact (citizenship, "I used no AI") or a cost (fees, bond, unpaid) is left for you.

## Work authorization

These are **three different questions**, and someone on a valid work visa answers them
differently. The tool matches them in this order — sponsorship, then authorization, then
citizenship — because "sponsor a new U.S. work visa or work authorization" is a
sponsorship question, not an authorization one.

| Setting | The question it answers | Valid values |
|---|---|---|
| `require_visa` | "Will you now or in the future require sponsorship, or a new/transferred visa?" | `"Yes"` or `"No"` |
| `legally_authorized` | "Are you legally authorized to work in this country?" — i.e. do you **already** have permission (citizen, permanent resident, or a valid work visa such as H-1B or OPT) | `"Yes"` or `"No"` |
| `us_citizenship` | "What is your citizenship status?" | `"U.S. Citizen/Permanent Resident"`, `"Non-citizen allowed to work for any employer"`, `"Non-citizen allowed to work for current employer"`, `"Non-citizen seeking work authorization"`, `"Canadian Citizen/Permanent Resident"`, `"Other"`, or `""` to leave it unanswered |

> **`legally_authorized` is not the opposite of `require_visa`.** Someone on a valid work
> visa answers **`"Yes"` to both**: they are authorized to work today, and they will need a
> transfer or a new petition later.

`require_visa` and `legally_authorized` describe the `country` in your settings. When a question
names another country, or names none and the job is in another country, the tool answers that you
need sponsorship and are not authorized. An example such as "(e.g. H-1B)" does not name a country.

`legally_authorized` is only settable by editing `config/questions.py` — it has no field in
the control panel. It defaults to `"Yes"`.

`require_visa = "Yes"` is also the switch that activates the sponsorship filters in
[`config/search.py`](config-search.md#visa-sponsorship-filtering). With `require_visa = "No"`
those settings do nothing at all.

## Salary and notice period

| Setting | What it is |
|---|---|
| `desired_salary` | Numbers only, no quotes, e.g. `1200000`. Some companies only accept digits |
| `expected_stipend` | Monthly stipend you expect for an internship, e.g. `30000`. `0` uses `desired_salary` divided by 12 |
| `current_ctc` | Your current salary, numbers only, no quotes |
| `notice_period` | Days, no quotes, e.g. `30` |

The tool reshapes these to fit the question it is asked:

- If a salary question contains **"lakh"**, **"lac"** or **"LPA"**, the value is given in lakhs —
  `2400000` is answered as `"24"`, `850000` as `"8.5"`.
- If a salary question asks **per month**, or for a **stipend** or **in-hand** pay, the value is divided by 12 — `2400000` is
  answered as `"200000"`, `850000` as `"70833"`.
- If your `country` is India, pay in another currency, or for a job in another country, is left
  unanswered.
- If a notice-period question contains **"month"** or **"week"**, the value is divided by 30
  or 7 respectively — `notice_period = 66` is answered as `"66"`, or `"2"` in months, or
  `"9"` in weeks.

## Manual-input and answer settings

| Setting | Default | What it does |
|---|---|---|
| `pause_before_submit` | `True` | Pause on the final screen of every application so you can check it before it is sent. The dialog offers **Submit Application**, **Discard Application**, or **Disable Pause** (which turns pausing off for the rest of this run only). **Treated as `False` when `run_in_background = True`** |
| `tick_consent_boxes` | `False` | Tick privacy, terms, data-processing, background-check and "my information is accurate" boxes for you. `False` leaves them empty and skips a job that requires one |
| `fallback_yes_and_1` | `False` | Guess "Yes" or "1" when nothing else has an answer. `False` leaves the question empty and skips the job |
| `pause_at_failed_question` | `True` | Pause and wait for you when the tool cannot confidently answer a question. If set to `False` the job is skipped. Also treated as `False` when `run_in_background = True` |
| `overwrite_previous_answers` | `False` | The tool remembers the answer it gave to a question and reuses it. Set to `True` to overwrite a saved answer with the current config value. A question that LinkedIn filled in with an old answer nothing confirms then skips the job |

For a dry run that fills everything in and stops without submitting, see
[`stop_before_submit`](config-settings.md#dry-runs-stop_before_submit).

## Not yet implemented

`currency` (the currency tag appended to salary answers for employers that accept text
input) is commented out in the file and marked *In development*.

---

[← Back to docs index](README.md) · [Configuration overview](configuration.md)
