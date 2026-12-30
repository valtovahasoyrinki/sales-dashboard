# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository status

The application is a Streamlit sales-tracking dashboard in `myyntiseuranta/`
(Finnish identifiers and UI text). Run all commands from that directory; the
virtualenv lives in `myyntiseuranta/venv/`.

- Import atelier Excel sales (`EXCEL_TIEDOSTO`) into SQLite (`data/myynti.db`, gitignored; `--paivia N` for longer history):
  `venv/bin/python hae_data.py`
- Run the app: `venv/bin/streamlit run app.py`
- Tests: `venv/bin/python -m unittest discover -s tests -v`

Structure:
- `app.py` — entry point, `st.navigation` over the pages below.
- `dashboard.py` — main page, one year at a time (year total with monthly bars,
  resellers, channels/products/events, VAT summary, latest sales,
  "+ Lisää myynti" popover for manual entries).
- `naytot/` — sub-pages: `1_Tapahtumat.py` (events/fairs, result/ROI),
  `2_Jalleenmyyjat.py` (reseller cards, management, settlements/tilitys),
  `3_Myynnit.py` (sales list, search, CSV export, edit/delete manual rows).
- `common/` — shared code: `tietokanta.py` (SQLite schema, migrations,
  queries), `ui.py` (design tokens, CSS, chart/table builders, widget
  helpers), `mittarit.py` (Streamlit-free metrics and formatting),
  `alv.py` (VAT rates and category→rate mapping), `syote.py` (input
  parsing, e.g. euro amounts), `vienti.py` (CSV export), `schema.py`
  (data model).
- `common/varmuuskopio.py` (Streamlit-free) — automatic backup of the database
  to `Varmuuskopiot/` next to it (run from `app.py` before every page), optional
  iCloud Drive copy and restore; UI in `naytot/4_Varmuuskopiot.py`. In manual
  runs and tests, never point it at the real `data/` or iCloud: set
  `MYYNTI_DATA_KANSIO` and `HOME` to a temp directory.
- Amounts are stored gross (incl. VAT); VAT/net figures are estimates.
  Only `lahde='kasin'` rows are editable (imported rows return on re-import).
- `mac/` — Mac app wrapper (Swift + WKWebView) and `rakenna.sh`, which builds a
  local app or a shareable `.dmg` with bundled Python into `mac/dist/`
  (gitignored). The shared app keeps its database in
  `~/Library/Application Support/Myyntiseuranta/` (`MYYNTI_DATA_KANSIO`).
- `connectors/excel_tuonti.py` — Excel import used by `hae_data.py`. There
  are deliberately no API integrations (WooCommerce/iZettle were removed for
  privacy reasons); do not re-add them without the user's decision. Sales are
  entered manually or via Excel.
- Visual style: follow `.claude/skills/ui-design/SKILL.md`.

## 4-agent development team

This project uses a 4-agent Claude Code subagent setup, defined in
`.claude/agents/` (`architect.md`, `coder.md`, `tester.md`, `manager.md`).
See `README-agenttitiimi.md` for the full rationale (in Finnish). Use this
workflow for any non-trivial feature or task in this repo:

1. **architect** — engaged first, before any code exists. Asks clarifying
   questions, cuts big requests down to one small shippable slice, and writes
   a concrete plan for the coder. Never writes production code.
2. **coder** — implements exactly what the architect's plan describes, and
   fixes issues the tester/manager flag. Does not decide what to build.
3. **tester** — tries to actively break what the coder built (edge cases,
   error handling, broken states), and reports concrete repros. Does not fix
   anything itself.
4. **manager** — compares the plan, implementation, and test findings against
   each other and against the original request, prioritizes the 1–3 issues
   that actually matter, and gives a ship / needs-work verdict. Does not
   write or fix code.

Workflow: give the team one small product/feature at a time (not a broad
idea), review the result yourself like a customer, report what's wrong or
missing, and let the team iterate until the manager gives a ship verdict.
