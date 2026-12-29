# `config/settings.py` — how the bot runs

Behaviour of the tool itself, rather than what it says in an application. Mostly the
**Run settings** tab of the control panel.

## LinkedIn behaviour

| Setting | Default | What it does |
|---|---|---|
| `close_tabs` | `False` | Whether to close the tabs opened for external (non-Easy-Apply) applications. **If you set this to `False`, close all tabs before closing the browser.** |
| `follow_companies` | `False` | Follow a company when submitting an Easy Apply application to it |

## Contacting the hiring team

The **Networking** tab of the control panel. After an application is submitted, the bot
contacts the people under "Meet the hiring team" of that job. Everyone found is recorded in
`all excels/outreach_history.csv` and shown on the applied jobs page, even when this is off.

| Setting | Default | What it does |
|---|---|---|
| `connect_hr` | `False` | Send a connection request, or a direct message when the person is already a 1st-degree connection. Nobody is contacted twice |
| `connect_request_message` | a short note | Note sent with the request, shortened to LinkedIn's 200-character limit. Placeholders: `{first_name}`, `{job_title}`, `{company}`, `{job_link}`, `{my_name}`. Empty = no note |
| `connect_without_note` | `True` | Without Premium, LinkedIn allows only a few personalised notes a month. `True` keeps sending requests without a note after that, `False` stops sending them |
| `hr_direct_message` | a short message | Sent to existing connections. Same placeholders. Empty = never message |
| `hr_referral_message` | a short message | The **Ask for a referral** text when you press **Message** on the applied jobs page. Same placeholders. Never sent automatically |
| `hr_follow_up_message` | a short message | Sent when you press **Follow up** on the applied jobs page. Same placeholders. Never sent automatically |
| `max_connect_requests_per_day` | `10` | Daily cap. LinkedIn restricts accounts that send too many invitations |

### Contacting people from the applied jobs page

The **People** tab of the applied jobs page lists every hiring contact, plus the connection
requests that are pending on LinkedIn. Pick one person or several to connect, message or
withdraw a request. You always see and confirm the text first, also when `connect_hr` is off.

- **Refresh from LinkedIn** reads your pending requests and your 400 newest connections, and
  sends nothing. It keeps only connections who are hiring contacts, in
  `all excels/linkedin_network.json`.
- `max_connect_requests_per_day` counts requests from here and from the bot together. One run
  sends at most 25 messages or withdraws at most 50 requests.
- Only people who accepted can be messaged. After a withdrawal LinkedIn blocks a new request to
  that person for up to 3 weeks.
- **Follow up** is offered 3 days after your last message. The conversation is checked first:
  when the last message is theirs, nothing is sent and the person is marked "Replied".
- The first task opens a LinkedIn window that stays open for the next ones. It closes when you
  close it, when you close the start window, or when the bot starts applying (both use the same
  browser). With `run_in_background` on, it closes after every task.

## Continuous running (beta)

| Setting | Default | What it does |
|---|---|---|
| `run_non_stop` | `False` | Keep running until you stop it, a limit is reached or a full round gives no new applications. **Treated as `False` when `run_in_background = True`** |
| `max_applications_per_run` | `35` | Stop after this many Easy Apply applications. `0` = no limit. Also applies to a single run |
| `alternate_sortby` | `True` | Alternate the "sort by" filter between runs |
| `cycle_date_posted` | `True` | Cycle through the "date posted" filter between runs |
| `stop_date_cycle_at_24hr` | `True` | Stop that cycle at "Past 24 hours" rather than going wider |

## Files and logs

| Setting | What it is |
|---|---|
| `file_name` | Where the applied-jobs history CSV is written, e.g. `"all excels/all_applied_applications_history.csv"`. Everything after the last `/` is the filename |
| `failed_file_name` | Same, for failed applications |
| `logs_folder_path` | Where run logs go, e.g. `"logs/"` |
| `log_level` | How much detail is written to `logs/log.txt` and printed while the tool runs: `"DEBUG"` for everything, `"INFO"` for the normal running commentary, `"WARNING"` for only what went wrong, `"ERROR"` for only crashes. Case-insensitive; anything unrecognised falls back to `"INFO"` |

## Run behaviour

| Setting | Default | What it does |
|---|---|---|
| `click_gap` | `1` | Maximum seconds to wait between clicks. Non-negative whole numbers only |
| `run_in_background` | `False` | Hide the Chrome window. May reduce performance. **Turning this on forces `pause_before_submit`, `pause_at_failed_question` and `run_non_stop` to `False`** — the safety pauses cannot work with no window to look at |
| `disable_extensions` | `False` | Disable browser extensions. Better for performance |
| `safe_mode` | `True` | Open Chrome in a clean **guest profile**. Turn this on if Chrome takes too long to open, or if you have several browser profiles |
| `smooth_scroll` | `False` | Smooth rather than instantaneous scrolling. Can reduce performance |
| `keep_screen_awake` | `True` | Keep the screen active and stop the machine sleeping. Temporarily deactivates while a dialog box is up (pause before submit, help needed on a question). The alternative is to set your OS sleep settings to Never |
| `auto_manage_driver` | `True` | Download and match the right Chrome driver automatically. If `False`, install a matching ChromeDriver yourself — see [install step 5](install.md#manual-install) |
| `showAiErrorAlerts` | `False` | Alert on errors from the AI API connection |

## Dry runs: `stop_before_submit`

| Setting | Default | What it does |
|---|---|---|
| `stop_before_submit` | `False` | Fill in **every** application and stop at the Review step **without submitting** |

Useful for testing the tool, or for checking what it would answer before you trust it with
a real application. Each application is filled in completely, reaches the Review screen,
and is then discarded.

Two things worth knowing:

- A `stop_before_submit` stop is **not** counted as a failure. It is counted as a skip, so a
  clean dry run reads as skipped rather than as an all-failed run.
- It takes priority over `pause_before_submit` — the application is discarded before the
  confirmation dialog would appear.

`stop_before_submit` is only settable by editing `config/settings.py`; it has no field in
the control panel.

## In development

| Setting | Status |
|---|---|
| `generated_resume_path` | Folder for generated resumes. Part of the **experimental, in-development** resume generator |

---

[← Back to docs index](README.md) · [Configuration overview](configuration.md)
