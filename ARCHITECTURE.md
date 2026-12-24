# Budget Vs Actual MIS Builder: Application Architecture

Owner: Vipin Nair, F&A, CIIE Initiatives
Status: Design, ready to build in Claude Code
Version: 0.1 (24.12.2026)

## 1. What the application does

The user drops in the FCRA and Non FCRA GL dumps exported from ERPNext. The application gives back:

1. A ready to use **Budget Vs Actual Excel workbook** with live formulas, in the house format:
   - project sheets, monthly and cumulative
   - a Combined Overview for the whole organisation
   - budget head-wise views
   - grant balance recos
   - interest earned
   - startup support
2. **Monthly trend sheets** (project-wise and budget head-wise) for FCRA and Non FCRA.
3. **Insights**, worked out in Python and written up in plain language: burn rate, run rate to 31 March, under and over spend, heads at risk, spend plan gaps.
4. A **management PPT** and a short **Spend Plan pack for each project manager** (Excel plus a few slides), ready to email.

The aim is to cut the monthly MIS cycle from a few days of manual work to under an hour, with the same tie-outs we do by hand today. Every head should tie to the GL, every reco should tie to the books, and the Overview should equal the sum of the projects.

## 2. Who uses it

| User | What they do |
|---|---|
| F&A team (Vipin, Sagar) | Upload GL dumps, review the exceptions screen, fix mappings, download the outputs |
| Manager F&A (Roshan Daniel), Amit Sir | Review and sign off the month, read the insights |
| Management (CEO office) | Receive the organisation PPT and Overview |
| Project managers (BII 2.0, WEE, WFII, AI4FI, SAP, Fintech, MUFG and others) | Receive their own project pack with the spend plan and flags |

## 3. Design principles

1. **Deterministic numbers, AI only for words.** Every figure is computed in Python and written to Excel as a formula or a traced value. The LLM never computes or changes a number. It only explains numbers it is given, and its text is checked against those numbers before it is used.
2. **Configuration, not code, for anything that changes.** This covers projects, cost centre mapping, budget heads, overhead rates, interest accounts, sanction amounts, dates and startup lists. All of these live in config tables that the F&A team can edit.
3. **Tie-out first.** A month is not "ready" until every check passes or the user accepts an exception with a reason.
4. **Clear format.** The layout can change to fit the content (Vipin Nair, 24.12.2026). Number format `#,##0;(#,##0);"-"`. No dashes or AI style wording in notes.
5. **Data stays inside.** GL data is FCRA sensitive. Raw transactions never go to the LLM. Only aggregated figures by project, head and month are sent, and only when the user turns insights on.
6. **Reproducible.** Every run is saved with its inputs, config version and outputs, so any past month can be regenerated exactly.

## 4. High level architecture

```mermaid
flowchart LR
    U[User: drag and drop GL dumps, budget file] --> FE[Web UI]
    FE --> API[FastAPI backend]
    API --> ING[Ingestion and validation]
    ING --> NORM[Normalisation and classification]
    NORM --> ENG[Computation engine]
    CFG[(Config DB: projects, mappings, budgets, rates)] --> NORM
    CFG --> ENG
    ENG --> CHK[Tie-out checks]
    CHK -->|exceptions| FE
    ENG --> INS[Insights engine: Python analytics]
    INS --> LLM[LLM narrative, optional]
    ENG --> XL[Excel builder]
    INS --> XL
    INS --> PPT[PPT builder]
    XL --> OUT[(Run store: inputs, outputs, logs)]
    PPT --> OUT
    OUT --> FE
    OUT --> MAIL[Distribution: email to management and PMs]
```

The pipeline runs in this order:

1. Upload
2. Parse and validate the files
3. Classify each GL line (expense or balance sheet, project, budget head, month)
4. Compute actuals, overhead, interest and recos
5. Run the tie-out checks
6. The user reviews any exceptions
7. Generate the Excel, insights, PPT and PM packs
8. Download or email

## 5. Technology choices

| Layer | Choice | Why |
|---|---|---|
| Backend | Python 3.12, FastAPI | Same language as all the analysis work so far; async upload handling |
| Data | pandas (polars later if files get large) | GL dumps are 20k to 200k rows, pandas is enough |
| Excel output | XlsxWriter for new workbooks; lxml direct XML edit for the "update my existing file" mode | XlsxWriter writes clean formulas and formats. openpyxl breaks pivots with calculated items, so it is not used to save user files |
| Recalc and verification | LibreOffice headless | Fills cached values and catches formula errors before download |
| PPT | python-pptx with a plain house template | Editable slides, no images of tables |
| Charts | Native Excel charts (XlsxWriter) and native PPT charts | Stay editable for management |
| LLM | Claude API (Anthropic SDK), model set in config | Narrative insights, PM notes, email drafts |
| Database | SQLite for users, sessions and the audit log. Runs and config are plain files | One team on one machine. Easy to read and to back up |
| Frontend | React + Vite + TypeScript, ECharts, plain CSS on the tokens of THEME.md | Drag and drop, interactive dashboard, exceptions screen. The built screen is in `web/dist`, so Node is needed only to change it |
| Jobs | None. Files are made while the user waits | The Nov 2026 run takes about 15 seconds in all |
| Packaging | `start.bat` or `start.sh` on a laptop, one Docker image for a server | One process serves the screen and the API |
| Tests | pytest with golden files | Rebuild the 30.11.2026 workbook from the Nov dumps and compare |

**MVP shortcut.** Phase 1 can be a Streamlit app over the same Python core, with no React yet. That puts a working tool in front of the team in a couple of weeks. The core package stays the same when the React UI replaces it.

## 6. Repository layout

```
bva-app/
  CLAUDE.md                      # rules for Claude Code (house style, GL rules, do and don't)
  ARCHITECTURE.md                # this file
  pyproject.toml
  docker-compose.yml
  core/                          # pure Python, no web code; all business logic lives here
    ingest/
      erpnext_gl.py              # read GL dump, detect FCRA or Non FCRA, standardise columns
      budget_file.py             # read budget template (per project, per head, sanctioned and revised)
      validators.py              # date range, duplicates, debit and credit balance, missing cost centres
    classify/
      accounts.py                # expense vs balance sheet rules
      cost_centres.py            # cost centre to project and budget head
      special_rules.py           # NPS payable, PF NFC, expense reversal JVs, capitalisation, period closing
    engine/
      actuals.py                 # monthly actuals by project, head, entity
      overhead.py                # overhead and management fee by project rule
      interest.py                # FD and savings interest by project and month, net of premature reversals
      recos.py                   # grant balance reco per project
      startup_support.py         # tranche paid and pending, counts
      overview.py                # combined organisation view, head-wise roll up
      trend.py                   # monthly trend tables
    checks/
      tieouts.py                 # every check returns pass, fail or accepted exception
    insights/
      metrics.py                 # burn rate, run rate, variance, forecast to 31 March, flags
      narrative.py               # builds the LLM prompt from metrics, validates the reply
      style.py                   # strips dashes and banned words, enforces house tone
    outputs/
      excel/
        writer.py                # XlsxWriter workbook builder
        styles.py                # Calibri, borders, number formats
        sheets/                  # one module per sheet type
        xml_update.py            # update an existing user workbook through lxml (from xl.py)
      ppt/
        builder.py
        template.pptx
      packs.py                   # per project manager pack
    config/
      schema.py                  # pydantic models for every config table
      loader.py
  api/
    main.py                      # FastAPI app
    accounts.py                  # users, sessions, audit log
    work.py                      # the shared working month
  web/                           # React app, with the built screen in web/dist
  config_seed/                   # starting config built from the current workbook
    projects.yaml
    cost_centre_map.csv
    budget_heads.yaml
    rules.yaml
  tests/
    golden/                      # Nov 2026 dumps and the signed off 30.11.2026 workbook
    test_classify.py
    test_engine.py
    test_tieouts.py
    test_excel_roundtrip.py
  scripts/                       # reads the first config from the workbook, and a workbook editor
```

## 7. Data model

### 7.1 Input: GL dump (ERPNext General Ledger export)

The columns used are Posting Date, Account, Debit (INR), Credit (INR), Voucher Type, Voucher No, Cost Center, Party, Supplier, Employee Name, Against Account and Remarks.

Each line gets these derived fields:

| Field | Rule |
|---|---|
| net | Debit minus Credit |
| entity | FCRA or Non FCRA, from the file or the account suffix (- FC / - NFC) |
| month | Posting Date to month period |
| is_expense | Not a balance sheet account (see 8.1) |
| project, head | From the cost centre map |
| excluded_reason | Set if the line is dropped by a special rule |

### 7.2 Config tables

| Table | Key fields |
|---|---|
| projects | code, name, entity, sheet name, start and end dates, sanction amount, donor, project manager email, overhead rule, active flag |
| budget_heads | project, head code, head label, category (Manpower, Travel, Events and Programmes, Experts and Consultants, Marketing and Content, IT and Infrastructure, Impact Measurement and Research, Startup Support, Overhead), FY budget, revised budget |
| cost_centre_map | cost centre text, project, head, valid from, valid to |
| account_rules | pattern, treatment (expense, balance sheet, interest, grant receipt, exclude), note |
| overhead_rules | project, method (percent of direct, budget ratio, computed from cost centre), rate |
| interest_map | account pattern, cost centre, project, treatment (receipt to grant at year end, income only) |
| grant_ledgers | project, grant received accounts, capital fund accounts, opening balance |
| startup_list | project, startup, sanctioned, tranche 1, tranche 2, paid dates, voucher refs |
| reporting_period | as on date, FY, month labels |

The first version of all config tables is seeded from the current workbook (Catalyst Budget Vs Actual FY 2026-27 30.11.2026). Claude Code should write a one-time extractor for this.

### 7.3 Run store

Each run saves:
- the uploaded files and their hashes
- the config version
- the classified lines, as parquet
- the computed tables
- the check results with any accepted exceptions
- the outputs
- the user who ran it and when

## 8. Business rules learned from the manual MIS

These come from fixing real problems in the FY 2026-27 workbook. Each one needs a unit test.

### 8.1 Expense vs balance sheet
- An account is treated as balance sheet if its name matches this pattern:

  ```
  Payable|Receivable|Utility Account|Kotak|SBI|RBL|TDS|Advance|Grant received|Non Recurring Expenditure Out|Interest|FD |Fixed Deposit|Income|Mentoring Equity|CCPS|PIF|Security Deposit|Loan Fund|Incubation Charges|Foreign Exchange|Provision for|Opening|Total|Closing|Professional Tax|Accured|Accrued|\d{8,}|Fund - NFC|Endowment|Investment|Shares|Debentures|Capital|Revenue|Rent Received|Unspent
  ```

  This pattern moves into `account_rules`, so it can change without code.
- The pattern catches some genuine expense accounts too:
  - **Provident Fund - NFC** is caught by "Fund - NFC", but it is an expense. Shree N M Electrical needed its PF added back by hand. Add an explicit allow rule for this account.
  - **NPS Employer Contribution** sits in the payroll JV as a credit to a payable, so it is not an expense line. Keep it as balance sheet.

### 8.2 Lines to exclude
- Period Closing Vouchers.
- Year end JVs that move expenses to the grant ledger (narration has "Expense Transfer" or "Expense Reversal"). The expense stays where it was first booked, and the reversal shows only in the reco.
- Capitalisation JVs (narration has "capitalisation").
- Rectification JVs: keep them, since they net to nil, but flag them in the detail sheet.

### 8.3 Overhead and management fee
| Project | Rule |
|---|---|
| MSDF 2 | Budget ratio (overhead budget ÷ direct budget) × direct actual, 12.4992% for FY 2026-27 |
| BMGF 2, BMGF WEE, GF AI4FI, Fintech BMGF | 15% of direct cost |
| SISFS | 5% |
| MUFG | CIIE Expense = budget ratio (overhead budget ÷ direct budget) × direct actual |

Overhead cost centre bills, such as the WEE co-working rent, are covered by the computed overhead and are not added again. Overhead is worked out every month on that month's direct cost.

### 8.4 Interest
- Interest is FD and savings interest from the GL, net of interest reversed on premature closure.
- It is shown as a receipt line in each project and in Funds Available, never as an expense.
- It sits in income during the year and moves to the grant at year end. The reco shows it as a reconciling item.
- Accrued interest from the last payout date is only booked at year end. Say so in the notes.
- SISFS: Q1 interest was moved to the grant ledger by JV, but Q2 is still in income, so the reco needs a line for each quarter that is not yet transferred.
- For IDEX and IIMAvericks, savings interest is in income and not part of the grant. Show it as a note only.

### 8.5 Grant balance reco
- A = Balance as per Budget Vs Actual (carry forward + receipts + interest − actuals).
- B = Grant balance as per books (TB balance + GL movement after the TB date).
- Reconciling items: expenses not yet reversed against the grant (year end), capital items, interest still in income, receipts not yet in the GL.
- The unreconciled amount must be within ±5, otherwise it is an exception.

### 8.6 Startup support
- Count the companies with any amount paid in the FY. Show tranche 1, tranche 2, paid, pending and booked but unpaid (a purchase invoice exists but no payment yet).
- Single figure rows need a split rule. Keep this as a config default, not hardcoded.

### 8.7 Cut-off
- The as on date comes from the user, not from the latest posting date.
- The last month in the trend is labelled "Nov-26 (till 25th)" when the as on date falls mid-month.
- Backdated entries (posting date before the last run's as on date) are detected and listed, so differences from the last MIS are explained.

## 9. Computation engine

| Step | Inputs | Output |
|---|---|---|
| actuals | classified lines | project × head × month table |
| overhead | actuals, overhead rules | overhead per project and month |
| interest | interest lines, interest map | project × month interest |
| recos | totals, grant ledgers, TB | reco table per project |
| startup | lines tagged startup support, startup list | startup register |
| overview | all of the above | organisation totals; head-wise roll up by category |
| trend | all of the above | monthly trend tables |

All tables keep the line-level link (voucher numbers), so any cell can be drilled down to its GL lines.

## 10. Tie-out checks

Each check returns pass, fail or accepted (with a user, a reason and a timestamp).

1. Sum of classified expense lines = total expense per GL (by entity).
2. Every expense line with a cost centre is mapped to a project and head, or is listed as unmapped.
3. Each project's head totals = project total; Overview = sum of projects; head-wise Overview = project view.
4. Monthly trend total = cumulative actual for every head.
5. Each grant reco is unreconciled within ±5.
6. Interest per GL = interest shown in project sheets.
7. Backdated or edited entries since the last run are listed.
8. No head runs above budget without a flag.
9. The workbook structure check passes (section 11.3).

## 11. Excel builder

### 11.1 Sheets produced

| Sheet | Content |
|---|---|
| Combined Overview | Section A project-wise (Budget, Actual, Balance, Utilised %, Funds Available, Unreconciled); Section B budget head-wise; Section C interest earned |
| One sheet per project | Budget by head across years, current FY receipt vs actual, overhead, grant reco, startup list, notes |
| Start up Support | All projects, with tranche paid and pending |
| FCRA Monthly Trend | Section A project-wise, B interest, C budget head-wise, then a block per project with monthly heads |
| Non FCRA Monthly Trend | Same layout |
| Spend Plan | Months to 31 March by head: plan, actual, gap |
| Insights | Key flags with the numbers behind them |
| GL Detail (FCRA, Non FCRA) | Classified lines with project, head, month, voucher, narration; the summaries use SUMIFS on these |
| Checks | Every tie-out and its result |
| Read Me | Sources, as on date, rules, notes |

### 11.2 Formulas
- Summary cells use SUMIFS on the GL Detail sheets, so a corrected line flows through.
- Overhead, totals, balances and percentages are formulas.
- Monthly trend cells use SUMIFS by project, head and month.
- The only hardcoded inputs are budgets, opening balances and TB figures. Each one has a source note.

### 11.3 Structure safety
These issues have already broken the workbook once:
- **Shared formula ranges.** When rows are inserted, shared formula `ref` ranges must be extended. This caused the Excel repair prompt on 02.12.2026.
- **Row spans and string counts.** Keep the `spans` attributes and the sharedStrings count consistent.
- **Defined names.** Shift `localSheetId` when sheets are inserted.
- **Pivots.** Never save a pivot workbook with openpyxl.

Before every download, run a validator that checks:
- shared formula masters and dependents
- merged cell overlaps
- style index bounds
- row and column order
- the XSD for the sheets
- the LibreOffice recalc: no new errors

## 12. Insights engine

### 12.1 Metrics (Python, deterministic)
For each project and head:
- **Utilisation:** utilised % against budget, and against time elapsed in the FY.
- **Burn rate:** the average of the last three months.
- **Run rate to 31 March:** the projected year end actual and the projected unspent amount.
- **Flags:**
  - heads above 90% with months left
  - heads below 30% with under four months left
  - sudden monthly spikes (above two times the trailing average)
  - heads with nil spend for three months
- **Spend plan gap:** the planned spend from the PM's plan minus the run rate.
- **Interest earned** to date, and its expected use as noted in the minutes (for example, Summit 2028 from BII 2.0 interest).
- **Startup support:** sanctioned vs paid, and pending tranches.

### 12.2 Narrative (LLM, optional)
- **Input:** a JSON of metrics only, with no GL lines, party names or employee names.
- **Output:** short notes for management, a note per project manager and a draft email.
- **Prompt rules (from `style.py`):**
  - plain Indian business English
  - no em or en dashes
  - no "not X but Y" constructions
  - no stock AI words
  - no closing summary line
  - amounts in Rs Lacs or Cr
- **Validation:**
  - Every number in the reply must match a number in the input, to the rounding shown. If any number fails the match, the reply is rejected and regenerated.
  - Then `style.py` strips any dashes and banned words left over.
- **Fallback:** if the LLM is off, template sentences are built from the metrics.

## 13. PPT builder

### Management deck (8 to 10 slides)
1. Title and as on date
2. Organisation summary: Budget, Actual, Utilised %, Funds Available, Interest
3. FCRA vs Non FCRA split
4. Project-wise utilisation chart
5. Budget head-wise chart
6. Monthly trend chart (organisation)
7. Projects needing attention (flags table)
8. Startup support status
9. Spending to 31 March at the present rate, by project. The gap against the plans of project managers comes with Phase 5
10. Notes and open points

### Project manager pack (3 to 4 slides plus a one sheet Excel)
- Their project's head-wise budget vs actual
- Monthly trend
- Run rate to 31 March
- Flags
- Spend plan template, pre-filled with the run rate, for them to update and send back

Template: plain, Calibri, black text, one accent shade for charts only, no clip art.

## 14. Distribution
- `core/distribute/mail.py`. The mail password is asked for at the time of sending, or comes from `BVA_MAIL_PASSWORD`. It is never saved.
- CIIE uses Microsoft 365 (Vipin Nair, 24.12.2026). `core/distribute/microsoft.py` signs in on the page of Microsoft and sends through Microsoft Graph. IT sets it up once, as in the README. Till then the drafts can be downloaded and opened in Outlook.
- An email whose result is not known is never sent again by itself.
- Email via Microsoft 365 or Gmail SMTP, using an app password or OAuth set by IT.
- The management email has the Overview Excel and the deck. Each PM email has only their own pack.
- Nothing is sent without a preview screen and an explicit Send click.
- The sent log is stored with the run.

## 15. API
One working month is shared by the team. `GET /api/work` gives the whole screen, and every change returns it again.

| Paths under /api | Purpose |
|---|---|
| me, first, sign-in, sign-out, users, audit | Users, roles and the audit log |
| work, work/files, work/date | The month: files read, as on date, totals, checks and flags |
| entries, decisions | GL entries with filters, and the choice for an entry |
| checks/{id}/accept | Accept a check with a reason |
| notes, notes/llm | Notes that go into the files |
| make/{kind}, files/{name} | Make and download the workbook, decks, packs and the single file dashboard |
| save, runs, runs/{id}/sign, compare | Saved runs, sign off, and what changed between two of them |
| plans | Spend plans that came back from project managers |
| update-workbook | A copy of the Catalyst workbook brought to the new date |
| mail/settings, mail/preview, mail/drafts, mail/send | Emails with preview |
| config | View and edit the config tables |

## 16. Screens
1. **Dashboard:** filters by entity, project, category and month. A click on a chart filters the others, and a box or cell opens its GL entries.
2. **This month:** files and the as on date.
3. **Entries:** unclear entries first, with all options beside each one.
4. **Projects:** heads, months, notes and grant reco of each project.
5. **Checks**, **Notes**, **Files and email**, **Spend plans**, **Our workbook**, **Saved runs**.
6. **Settings:** config tables, users and the audit log, for the Reviewer.

| Can do | Viewer | Preparer | Reviewer |
|---|---|---|---|
| See the figures and download | Yes | Yes | Yes |
| Add files, place entries, edit notes, make files, save a run, take plans | | Yes | Yes |
| Accept checks, sign off, send emails, change config, manage users | | | Yes |

## 17. Security and compliance
- Run on an internal machine or a private server. No public hosting.
- Users log in, with roles for Preparer, Reviewer and Viewer.
- GL data is encrypted at rest by the disk encryption of the machine (BitLocker or similar). The app does not encrypt files itself. Keep the run store for 8 years to match FCRA record retention.
- The LLM is off by default per run. When it is on, only aggregates are sent and the payload is logged.
- An audit log covers every config change and accepted exception.

## 18. Build plan

| Phase | Scope | Done when |
|---|---|---|
| 0. Foundations | Repo, CLAUDE.md, config schema, seed extractor from the 30.11.2026 workbook | Config tables load and match the workbook |
| 1. Core engine | Ingest, classify, actuals, overhead, interest, recos, checks; Streamlit UI | Rebuilding Nov 2026 gives the same numbers as the signed off workbook (golden test) |
| 2. Excel output | New workbook builder in the house format, with formulas and the structure validator | Opens in Excel with no repair prompt; all checks pass |
| 3. Insights and PPT | Metrics, narrative with validation, management deck, PM packs | Management deck for Dec 2026 is generated and reviewed |
| 4. Web app | React UI, auth, run history, distribution | Team uses it for the Jan 2027 MIS |
| 5. Extras | Update the user's own workbook in place, run comparison, spend plan intake from PM replies | As needed |

## 19. Open questions for Vipin
1. Will budgets come from the existing workbook each year, or from a separate budget template that the app should define?
2. Should the TB be uploaded too, for the grant balance per books, or should books be built from the GL opening plus movement?
3. Which email system should be used: Microsoft 365 or Google Workspace?
4. Will it be hosted on an internal server for the team, or run on one laptop?
5. Who signs off the run in the app: Roshan Daniel, Amit Sir, or both?
