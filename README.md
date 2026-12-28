<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <img src="assets/hero-light.svg" alt="LinkedIn Auto Apply Bot. Easy Apply, done by your own rules. A job card moves through filter, form and review." width="100%">
</picture>

<div align="center">

**A free bot that finds jobs and fills LinkedIn Easy Apply on your computer.**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-14B8A6?style=flat-square)](https://www.python.org/downloads/)
[![MIT license](https://img.shields.io/badge/License-MIT-8B5CF6?style=flat-square)](LICENSE)
[![Local-first](https://img.shields.io/badge/Local--first-127.0.0.1-14B8A6?style=flat-square)](docs/how-it-works.md#what-stays-on-your-computer)

[Demo](#full-demo) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Docs](docs/README.md)

</div>

<img src="assets/demo.gif" alt="A job with Senior in the title is skipped, known answers are filled in, a new question is saved, and the bot waits on the review page." width="100%">

## Quick start

You need Python 3.10 or newer, Google Chrome and a LinkedIn account.

1. **Download**

   ```powershell
   git clone https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot.git
   ```

2. **Open the panel.** Or double-click `start.bat`.

   ```powershell
   cd Linkedin-AutoApply-Bot
   .\start.bat
   ```

3. **Fill in Profile, Search and Filters**, then press **Start applying**.

<details>
<summary><b>macOS and Linux</b></summary>

```bash
cd Linkedin-AutoApply-Bot
# macOS
chmod +x start.command && ./start.command
# Linux
chmod +x start.sh && ./start.sh
```

</details>

## Features

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/features-dark.svg">
  <img src="assets/features-light.svg" alt="Precise search, smart filters, an answer bank, optional AI, runs locally, and hiring team contact." width="100%">
</picture>

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/pipeline-dark.svg">
  <img src="assets/pipeline-light.svg" alt="Six steps: search, filter, answer, review, submit, history. A question that is not in the answer bank is saved for you." width="100%">
</picture>

The review pause works when you start the bot from a terminal. [Every step in detail](docs/how-it-works.md)

## Full demo

<!-- DEMO_VIDEO -->
<img src="assets/demo-poster.png" alt="The applied jobs page with sample applications." width="100%">

Shown with sample data on a demo job page.

## In numbers

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/charts-dark.svg">
  <img src="assets/charts-light.svg" alt="You do 4 steps once, the bot does 8 for every job. Lines of code by language. AI providers: OpenAI, DeepSeek, Gemini or a local server." width="100%">
</picture>

## Control panel

Click a picture to enlarge it. The data is made up.

<table>
<tr>
<td width="50%"><a href="assets/panel-account-light.png"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/panel-account-dark.png"><img src="assets/panel-account-light.png" alt="Account page: LinkedIn sign-in and AI help"></picture></a></td>
<td width="50%"><a href="assets/panel-profile-light.png"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/panel-profile-dark.png"><img src="assets/panel-profile-light.png" alt="Profile page: name, phone and city"></picture></a></td>
</tr>
<tr>
<td><a href="assets/panel-search-light.png"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/panel-search-dark.png"><img src="assets/panel-search-light.png" alt="Search page: job titles and the filters LinkedIn will use"></picture></a></td>
<td><a href="assets/panel-filters-light.png"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/panel-filters-dark.png"><img src="assets/panel-filters-light.png" alt="Filters page: words that make the bot skip a job"></picture></a></td>
</tr>
<tr>
<td><a href="assets/panel-run-settings-light.png"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/panel-run-settings-dark.png"><img src="assets/panel-run-settings-light.png" alt="Run settings page: how the bot behaves while it works"></picture></a></td>
<td><a href="assets/panel-history-light.png"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/panel-history-dark.png"><img src="assets/panel-history-light.png" alt="Applied jobs page: every application, with search and filters"></picture></a></td>
</tr>
</table>

## More

<details>
<summary><b>AI setup</b></summary>

- Off by default. The bot works without it.
- Choose OpenAI, Gemini or DeepSeek with your own API key.
- Or run it locally with Ollama or LM Studio, no key needed.
- [AI settings](docs/config-secrets.md#ai-setup-optional)

</details>

<details>
<summary><b>Answer bank</b></summary>

- Your answers live in `all excels/question_answers.csv`.
- New questions go to `questions_to_review.csv` with the answer that was used.
- By default, unknown yes/no questions get "Yes" and number questions get "1". Turn this off in **Run settings**.
- [Answer settings](docs/config-questions.md#csv-answer-history)

</details>

<details>
<summary><b>Filters</b></summary>

- Skip by title, description, company, clearance, experience or visa sponsorship.
- Whole words only, so "Java" never skips "JavaScript".
- [All filters](docs/config-search.md#skipping-irrelevant-jobs)

</details>

<details>
<summary><b>Y Combinator bot</b></summary>

- Applies on workatastartup.com with a personal message for each job.
- Start it with `python runYCBot.py`.
- It sends for real unless you set `YC_DRY_RUN = True`.
- [Y Combinator guide](docs/yc-bot.md)

</details>

<details>
<summary><b>Troubleshooting</b></summary>

- Panel does not open: run `python app.py` and use the address it prints.
- Jobs are skipped: read the log, then loosen that filter.
- It stopped early: LinkedIn's daily Easy Apply limit was reached.
- [All fixes](docs/troubleshooting.md)

</details>

> [!WARNING]
> LinkedIn's User Agreement prohibits bots and automated access. Accounts can be restricted, and you are responsible for your use. [Read the terms](docs/legal.md) first.

---

<div align="center">

Built by **Mohd Rizwan**

[Portfolio](https://rizwansaifi571.github.io/) · [LinkedIn](https://www.linkedin.com/in/rizwansaifi2614/) · [GitHub](https://github.com/Rizwansaifi571) · [Contribute](CONTRIBUTING.md) · [License](LICENSE) · [Notice](NOTICE)

Not affiliated with LinkedIn.

</div>
