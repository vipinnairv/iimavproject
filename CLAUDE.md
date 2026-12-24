# CLAUDE.md: Budget Vs Actual MIS Builder

Read ARCHITECTURE.md first. This file holds the rules that must not be broken while building.

## Project in one line
Drag and drop the ERPNext GL dumps (FCRA and Non FCRA) and get a ready Budget Vs Actual workbook (monthly, combined, head-wise, with recos and interest), management insights, a PPT and per project manager spend plan packs for CIIE Initiatives.

## Golden rules
1. Numbers come only from Python. The LLM writes words about numbers it is given, and never invents or changes a figure. Every number in LLM text is checked against the metrics JSON.
2. Every summary must tie: lines to GL total, heads to project, projects to Overview, trend to cumulative, reco unreconciled within ±5. Never ship a run with a failed check unless the user has accepted it with a reason.
3. Anything that may change sits in config, not code: projects, cost centre map, heads, overhead rates, account patterns, interest map, startup lists, dates.
4. Raw GL lines never go to the LLM. Send aggregates only, and only when insights are switched on for the run.

## House format for every output (Excel, PPT, notes, emails)
- The layout and look can change to fit the content (Vipin Nair, 24.12.2026). `core/outputs/excel/styles.py` holds the look of the workbook. Blue text is a typed input and black is a formula.
- Number format `#,##0;(#,##0);"-"`; percentages `0%`.
- Amounts in text are written as Rs 4.5 Lacs or Rs 2.09 Cr, and dates as 30.11.2026 or 30-Nov-2026.
- Writing must read as a person wrote it. Never use:
  - em or en dashes
  - "not X, it's Y" and its variants (rather than X, instead of X)
  - reflexive groups of three
  - bullet lists with bold mini headers
  - stock AI words (leverage, delve, robust, seamless, elevate, crucial, streamline, landscape)
  - a closing line that repeats the point

  `core/insights/style.py` enforces this on all generated text.

## GL rules (each needs a test)
- net = Debit (INR) minus Credit (INR). Drop rows without a Posting Date.
- Balance sheet accounts are matched by the pattern in `config_seed/rules.yaml`. Allow rule: Provident Fund - NFC is an expense even though "Fund - NFC" matches. NPS Employer Contribution is a payable, not an expense.
- Exclude:
  - Period Closing Vouchers
  - year end "Expense Transfer" / "Expense Reversal" JVs
  - capitalisation JVs
- Overhead is computed monthly:
  - MSDF 2: budget ratio, 12.4992% for FY 2026-27 (Vipin Nair, 24.12.2026)
  - BMGF 2, BMGF WEE, GF AI4FI and Fintech: 15%
  - SISFS: 5%
  - MUFG: budget ratio

  Overhead cost centre bills are not added again.
- Interest is net of premature closure reversals and is shown as a receipt, not an expense. It moves to the grant at year end, so it is a reco item until then.
- Rules given by Vipin Nair on 24.12.2026:
  - Bank charges are never an expense. They reduce Grant received or Currency Gain. In SISFS they are part of Management Fees.
  - Prepaid expense accounts are never counted.
  - Asset purchases are expenses of the cost centre they are booked in.
  - IDEX 22 is reported as one cost centre with a split by head and account.
  - MUFG: Financial Assistance is Operations Exp (Catalytic Support), all the rest is Administrative Exp.
  - BMGF WFII is not considered for now.
  - When a line is not clear, ask in the app with all options beside the entry. Never place it by guess.
- The as on date is given by the user. A mid-month cut shows as "Nov-26 (till 25th)".

## Excel engineering rules
- New workbooks: XlsxWriter. Summaries use SUMIFS on the GL Detail sheets. Budgets, opening balances and TB figures are the only hardcoded inputs, and each has a source note.
- Updating a user's existing workbook: lxml direct XML edits only (see `scripts/xl.py`). Never save a user file with openpyxl, because it breaks pivots with calculated items.
- After inserting rows or sheets:
  - extend shared formula `ref` ranges
  - shift merges and `localSheetId`
  - keep row `spans` valid
  - set the sharedStrings `count` to the real number of references
- Before any download, run `outputs/excel/validate.py`. It checks:
  - shared formulas
  - merge overlaps
  - style bounds
  - row and column order
  - the XSD
  - the LibreOffice recalc, which must show no new errors
- Test that the file opens in Excel with no repair prompt.

## Testing
- `tests/golden/` holds the Nov 2026 FCRA and Non FCRA dumps and the signed off "Catalyst Budget Vs Actual FY 2026-27 30.11.2026.xlsx".
- The core golden test rebuilds Nov 2026 and compares every project head, overhead, interest and reco figure, to the rupee.
- Add a test for every rule in the GL rules section.

## Scripts
`scripts/seed_from_workbook.py` reads the first config from the workbook and `scripts/xl.py` is a workbook editor. Do not import them into `core/`.
The other scripts of the manual MIS hold real figures, so they stay off git.

## Working style
- GitHub Pages serves `index.html` and `pages/` in public. Never put project data, GL dumps or config files other than `rules.yaml` in them.
- Small commits, one module at a time, with tests.
- The screen follows THEME.md. After a change in `web/src`, run `npm run build` in `web/` and commit `web/dist` too.
- Ask before changing any business rule. Rules come from F&A (Vipin Nair), and the reasons are in ARCHITECTURE.md section 8.
