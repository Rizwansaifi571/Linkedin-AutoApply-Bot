# Y Combinator bot

`runYCBot.py` applies to jobs on [Work at a Startup](https://www.workatastartup.com/), the job
board of Y Combinator. It is separate from the LinkedIn bot and has no page in the control panel.

## Run it

```
python runYCBot.py
```

Log in to workatastartup.com in the Chrome window it opens. The bot waits up to 5 minutes for you.

> [!WARNING]
> It sends real messages. Set `YC_DRY_RUN = True` first to see what it would write.

## What it does

1. Opens the job board with your search term.
2. Collects the job links and reads each description.
3. Writes a message for the job with AI. With AI off, or when AI fails, it uses a template.
4. Clicks Apply, fills in the message and sends it.
5. Saves the job to `all excels/yc_applied_jobs.csv`.

## Settings

They are at the top of `runYCBot.py`.

| Setting | Default | What it does |
|---|---|---|
| `YC_SEARCH_TERMS` | a list of roles | What to search for |
| `YC_APPLICATIONS_PER_TERM` | `30` | Messages to send per search term |
| `YC_OPEN_TO_RELOCATE` | `True` | Ticks "I'm open to relocating" when it is shown |
| `YC_DRY_RUN` | `False` | `True` writes the message but does not send it |

It also uses your name, experience, visa answers and `bad_words` from the normal settings.

---

[← Back to docs index](README.md)
