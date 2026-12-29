# Troubleshooting

## The panel does not open

Run `python app.py` in the project folder and open the address it prints. If port 5000 is busy,
the app picks another one.

## Chrome or the driver fails

Check that Google Chrome is installed and up to date. The matching driver is managed for you.
See [Installation](install.md#manual-install) to manage it yourself.

## Jobs are being skipped

The run log gives the reason for each one. Loosen that [filter](config-search.md#skipping-irrelevant-jobs).
If the reason is a missing answer, open `all excels/questions_to_review.csv`, add the answer to
your [answer bank](config-questions.md#csv-answer-history) and run again.

## I want to test without sending

Set `stop_before_submit = True` in `config/settings.py` and use a small search. Each application
is filled in, then discarded at the Review step. See [dry runs](config-settings.md#dry-runs-stop_before_submit).

## It does not pause before sending

The pause only works when you start the bot from a terminal with `python runAiBot.py`. Runs
started from the control panel never pause.

## The bot stopped by itself

LinkedIn limits Easy Apply applications per day. The bot stops when LinkedIn says so. Run it
again the next day.

It also stops when your AI limit is used up, because every job with a new question would be
skipped after that. Free Gemini keys have a small daily limit for each model. Run the bot again when
it resets, choose another **AI model** under Account, or add credit with your AI provider.

## Still stuck?

See [Support](support.md).

---

[← Back to docs index](README.md)
