# Sales dashboard

A sales tracking app I built for a small art company. It replaces separate Excel files: online shops, resellers, fairs and studio sales are in one view, compared with the previous year.

The user interface and most of the documentation are in Finnish.

![Front page](docs/etusivu.png)

*The company's name and logo have been removed. All data in the screenshots is made up.*

## What it does

- Shows sales by month, channel, product and VAT rate, compared with the same period last year
- Tracks resellers and the sales they report
- Tracks fairs: sales, costs and result
- Imports sales from Excel, and lets you add, edit and search them by hand
- Backs up the database automatically and can restore a backup
- Can be packaged as a Mac app, so the user does not need a terminal

Sales data stays on the user's own computer. Direct connections to the online shops were left out for privacy reasons.

![Resellers](docs/jalleenmyyjat.png)

## How it was built

I am not a professional developer. I defined what was needed and tested the result. Claude Code wrote most of the code with a team of four agents: one plans, one codes, one tries to break the result and one decides whether it is ready. The idea for the team came from a video by @bengusberg.

- [`.claude/agents`](.claude/agents): instructions for the four agents
- [`README-agenttitiimi.md`](README-agenttitiimi.md): how the team works (in Finnish)
- [`.claude/skills/ui-design`](.claude/skills/ui-design/SKILL.md): rules for the interface

## Tech

Python, Streamlit, pandas, Altair, SQLite, and a small Swift wrapper for the Mac app.

## Try it

Needs Python 3.11 or newer.

```bash
cd myyntiseuranta
python3 -m venv venv
venv/bin/pip install -r requirements.txt
export MYYNTI_DATA_KANSIO=/tmp/myynti-demo
venv/bin/python demodata.py
venv/bin/streamlit run app.py
```

Run the tests with `venv/bin/python -m unittest discover -s tests`. More details in Finnish: [`myyntiseuranta/README.md`](myyntiseuranta/README.md).

## About this copy

This is a cleaned copy of a private repository, so the commit history is not included.
