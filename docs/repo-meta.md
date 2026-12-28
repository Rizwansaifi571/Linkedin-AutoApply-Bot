# Repository page

Text for the GitHub page of this project, and the commands that set it.

## About

> Free, local LinkedIn Easy Apply bot with a control panel, smart filters, an answer bank and optional AI.

Website: https://rizwansaifi571.github.io/

## Topics

`linkedin`, `easy-apply`, `job-search`, `job-application`, `automation`, `selenium`, `python`,
`flask`, `langchain`, `ollama`, `local-first`

## First release notes

**LinkedIn Auto Apply Bot 26.01.20.5.08** (the number in `VERSION`)

- Local control panel for your profile, search, filters and run settings
- Search and filters that work with LinkedIn's new jobs page
- Answer bank for form questions, with a list of new questions to review
- Optional AI through OpenAI, Gemini, DeepSeek, or a local server such as Ollama
- Applied jobs page with search, daily chart and CSV export
- Hiring team contact: connection requests, messages and follow-ups
- Separate bot for Work at a Startup by Y Combinator

LinkedIn's User Agreement prohibits bots. Accounts can be restricted, and you are responsible
for your use. Not affiliated with LinkedIn.

## Commands

```bash
gh repo edit Rizwansaifi571/Linkedin-AutoApply-Bot \
  --description "Free, local LinkedIn Easy Apply bot with a control panel, smart filters, an answer bank and optional AI." \
  --homepage "https://rizwansaifi571.github.io/" \
  --add-topic linkedin,easy-apply,job-search,job-application,automation,selenium,python,flask,langchain,ollama,local-first

gh release create v26.01.20.5.08 --title "LinkedIn Auto Apply Bot 26.01.20.5.08" --notes-file notes.md
```

The social card is `assets/social-preview.png`. Upload it under **Settings, General, Social preview**.
