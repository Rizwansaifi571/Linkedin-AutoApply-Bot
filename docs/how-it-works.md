# How it works

## What happens to a single job

1. The bot opens your search on LinkedIn and reads the list of results.
2. It checks the title and company first, and skips a job that has a word you banned.
3. It opens the job and reads the **About the job** text.
4. It checks the description: your skip words, security clearance, required experience and visa
   sponsorship.
5. If the job passes, it opens **Easy Apply** and goes through the form step by step.
6. Each question is answered in this order:
   your [answer bank](config-questions.md#csv-answer-history), your profile settings, then AI if
   it is on. AI gives the strongest answer your facts support, and leaves a personal or legal question open
   when your facts do not cover it. A job with an unanswered required
   question is skipped. **Answer unknown questions with Yes / 1** guesses instead; it is off by default.
7. It reaches the Review step and submits, or pauses, or stops. See below.
8. The result is saved to your history.

Consent and certification checkboxes ("I certify", "I agree", "I consent to a background check")
are not ticked for you, unless you turn on **Tick consent boxes for me**.

The bot does not type into the past jobs LinkedIn lists under **Work experience**. If a job has no dates
and the same company is listed again, the bot removes that copy from the application. Your LinkedIn
profile is not changed.

## Review before sending

| You want to | Do this |
|---|---|
| Check each application before it is sent | Start the bot from a terminal with `python runAiBot.py` and keep `pause_before_submit` on. Runs started from the control panel never pause |
| Test without sending anything | Set `stop_before_submit = True` in `config/settings.py`. Each application is filled in, then discarded at the Review step. See [dry runs](config-settings.md#dry-runs-stop_before_submit) |

Start with a narrow search and watch the first run.

## The answer bank loop

1. A question that is not in your answer bank goes to `all excels/questions_to_review.csv`, with
   the answer from your settings or AI, or an empty answer. The bot does not use this file.
2. You check the row and write the answer you want.
3. You add it to `all excels/question_answers.csv`.
4. The next run answers that question by itself.

## Files it writes

| File | What it holds |
|---|---|
| `all excels/all_applied_applications_history.csv` | Applications that were sent, and company-site jobs that wait for you |
| `all excels/all_failed_applications_history.csv` | Applications that could not be completed |
| `all excels/questions_to_review.csv` | New questions that wait for your answer |
| `all excels/question_answers.csv` | Your answer bank |
| `all excels/outreach_history.csv` | Hiring team members you contacted |
| `all excels/yc_applied_jobs.csv` | Jobs from the [Y Combinator bot](yc-bot.md) |
| `logs/` | Run logs, and screenshots of some failures |

## LinkedIn's daily limit

LinkedIn limits how many Easy Apply applications you can send in a day. When it shows that
message, the bot stops. Start it again the next day.

## What stays on your computer

- The control panel only answers on `127.0.0.1`, so other computers cannot open it.
- Your settings, answers, history and logs are ordinary files in this folder, and Git ignores them.
- Your application answers go to LinkedIn, because that is what applying means.
- If you turn on a cloud AI provider, questions, job descriptions and your profile text go to
  that provider. A local model keeps them on your computer.
- The panel asks GitHub whether a newer version exists.

## Good habits

- Don't leave legal, immigration, salary or identity decisions to automation.
- There is no promise of interviews or offers.
- Read the [disclaimer and terms](legal.md) before you use it.

## Built with

Python, Selenium, undetected-chromedriver, Flask, LangChain and LangGraph.

---

[← Back to docs index](README.md)
