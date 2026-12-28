<picture>
  <source media="(max-width: 600px)" srcset="assets/hero-phone.png">
  <img src="assets/hero.png" alt="LinkedIn Auto Apply Bot. Stop typing the same answers. It finds jobs that fit your rules and fills in Easy Apply for you." width="100%">
</picture>

<div align="center">

<a href="#quick-start"><img src="assets/button-start.png" alt="Quick start" height="48"></a>
<a href="#watch-the-walkthrough"><img src="assets/button-watch.png" alt="Watch the walkthrough" height="48"></a>

**Free, open source, and it runs on your own computer.**

[Visit the website](https://easy-apply-bot.vercel.app)

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-2323C9?style=flat-square)](https://www.python.org/downloads/)
[![MIT license](https://img.shields.io/badge/License-MIT-2323C9?style=flat-square)](LICENSE)
[![Windows, macOS, Linux](https://img.shields.io/badge/Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-2323C9?style=flat-square)](docs/install.md)

</div>

<img src="assets/demo.gif" alt="Senior and Java jobs are skipped and the JavaScript job is kept. Then saved answers fill in an application form." width="100%">

## What it does

<picture>
  <source media="(max-width: 600px)" srcset="assets/features-phone.png">
  <img src="assets/features.png" alt="Skips the wrong jobs. Learns your answers. Remembers every application. Says hello to the hiring team if you turn it on. AI only if you want it. Runs on your computer." width="100%">
</picture>

## How it works

<picture>
  <source media="(max-width: 600px)" srcset="assets/steps-phone.png">
  <img src="assets/steps.png" alt="You, once: add your profile and resume, choose the jobs you want, list the words to avoid, press Start applying. The bot, for every job: checks title and company, reads the description, skips it if a rule says no, opens Easy Apply, fills in your answers, saves any new question, submits, and records it." width="100%">
</picture>

Want to check each form before it is sent? Start the bot from a terminal and it waits on the review page. [Every step in detail](docs/how-it-works.md)

## Watch the walkthrough

<!-- DEMO_VIDEO -->
<a href="https://easy-apply-bot.vercel.app/#walkthrough"><img src="assets/demo-poster.png" alt="Watch the walkthrough, five minutes with voice and subtitles" width="100%"></a>

Five minutes, every feature: search and filters, form filling, AI answers, connection requests, messages, follow-ups, and the Y Combinator bot. The video opens on the website, where you can jump to any part. Shown with sample data.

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

[Portfolio](https://rizwansaifi571.github.io/) · [LinkedIn](https://www.linkedin.com/in/rizwansaifi2614/) · [GitHub](https://github.com/Rizwansaifi571) · [Docs](docs/README.md) · [Contribute](CONTRIBUTING.md) · [License](LICENSE) · [Notice](NOTICE)

Not affiliated with LinkedIn.

</div>
