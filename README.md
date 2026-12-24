# Budget Vs Actual MIS Builder

Turns the monthly ERPNext GL dumps (FCRA and Non FCRA) into the Budget Vs Actual workbook.
Read ARCHITECTURE.md for the design and CLAUDE.md for the rules.

## Open it in the browser

https://vipinnairv.github.io/iimavproject/ is the full app. Python runs inside the browser tab, so the files are read on your
computer and nothing is uploaded. It opens empty. Projects, cost centres and budget amounts are added under
Projects and budgets, and they are never kept in this repo. It keeps the month in
that browser only, so save a backup every month. Sending emails, more than one user and Our workbook need the copy that runs
on a computer.

After a change in `api/`, `core/` or `web/`, build it again with `npm run build` in `web/`, `npm pack pyodide@314.0.8` in an
empty folder, and then `uv run python -m scripts.build_pages <the unpacked package folder>`.

## Status

Phases 0 to 5 of ARCHITECTURE.md are built.

## Projects and budgets

A new copy has only the account rules. Under Projects and budgets each project gets its name, budget heads, cost centres and
budget amounts. When the GL dump is added first, Make a project fills the heads from the cost centre names and only the
amounts are left to type. Many projects can come together from an Excel file: get the format there, fill the sheet Budgets
and load it. Save as Excel gives the same file back with everything in it. Cost centres of a GL dump that are with no project
are listed on that screen, to be placed or left out. Saving tests the whole config, and the earlier version is kept.

## Build the config from the workbook

This is optional, for the Catalyst workbook only.

Keep the workbook, the two Nov 2026 GL dumps and the two trial balances of 31.10.2026 in one folder, then run:

```bash
uv run python -m scripts.seed_from_workbook tests/golden
```

This only reads the files. It writes projects, budget heads, overhead rules, startup lists and the cost
centre map to `config_seed/`, with a list of cost centres to confirm in `unmapped_cost_centres.csv`.
Git ignores all of these because they hold project data. Only `rules.yaml` is kept in git.

## Open the app

`start.bat` is enough. It asks before it installs uv, if uv is missing. LibreOffice is needed only for Our workbook.

```bash
uv run python -m api
```

On Windows `start.bat` does the same with a double click. It opens at http://localhost:8000 on the same computer only. The
first person makes the first user, who is the Reviewer and adds the others under Settings. ARCHITECTURE.md section 16 has
what each role can do.

Export to Excel, at the top of every screen, makes the full MIS workbook and downloads it.

Drop both GL dumps under This month. Entries that the rules cannot place come up first, with the options beside each one.
They stay out of every total till someone chooses. Choices are saved in `runs/decisions.csv` with the name, reason and time,
and hold for later dumps too.

Once nothing is waiting, the Dashboard and Project reports show the full Budget Vs Actual with
overhead, interest, funds available and the grant recos. The Checks view lists every tie-out. A check that does
not tie can be fixed, or accepted with a reason. After that the run can be saved in `runs/<as on date>/` with its
inputs, config and results. The next run is compared with it, so backdated entries come up by themselves.

Adding the trial balances is optional. They show whether the GL dumps are complete. Keep the date in the file
name, like `31.10.2026`.

### The Excel workbook

When no check is left to fix, **MIS workbook** under Files and email builds the file. All summaries are formulas on
the GL Detail sheets. Before the download the app recalculates the file in LibreOffice, compares the main figures with its
own and checks the file structure. Without LibreOffice on the computer the file is still made, and the app says that the
formulas were not tested. To check it against the official xlsx schema too, set `BVA_XSD_DIR` to the folder with `sml.xsd`.

### Insights, deck and project packs

The Dashboard lists the heads to look at. Notes has the sentences for the files, and they can be edited. A figure in an edited note
that the app does not have gives a warning. **Deck and project packs** builds a deck of 10 slides for management and a zip
with a folder for each project. Each folder has 4 slides, a spend plan for the project manager to fill and a draft email.
The limits of the flags are in `config_seed/rules.yaml` under `settings`.

The notes come from fixed sentences. To let an LLM word them, install the extra, sign in, and fill `llm_model` in
`rules.yaml`:

```bash
uv sync --extra llm
```

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

It stays off till someone switches it on for the run. Only totals by project and head are sent, with codes in place of
names. Each reply is checked against the figures of the app and the writing rules. After three wrong replies the fixed
sentences stay. What was sent and received is saved in `runs/llm_log/`.

### Email

A Reviewer fills the addresses and the mail server under Files and email, looks at each email, ticks the ones to send and
presses Send. Send a trial to yourself first. With Microsoft 365 the Reviewer signs in on the page of Microsoft. With other
mail servers the password is used once and not kept. If the app cannot reach the mail server,
**Get as Outlook drafts** gives the same emails as files. The sent log stays with the saved run.

### Microsoft 365, one time set up by IT

IT does this once in the Microsoft Entra admin centre:

1. Under App registrations, make a new registration for accounts of this organisation only.
2. Under Authentication, add the platform Mobile and desktop applications with the return address
   `http://localhost:8000/api/mail/microsoft/back`. On a server, set `BVA_URL` to its https address and use that address here.
3. On the same page, allow public client flows. No client secret is needed.
4. Under API permissions, add the delegated Microsoft Graph permissions Mail.Send and User.Read, and give admin consent if
   the organisation asks for it.
5. Send the Directory (tenant) ID and the Application (client) ID to F&A. They go under Addresses and mail server.

These permissions let the app send only as the person who is signed in. It cannot read any mailbox. The sign in lasts about an
hour and is kept in memory only. Each email with its files can be about 2 MB.

### Spend plans and our own workbook

Spend plans takes the files that project managers send back and shows the gap against the present rate. The deck has
these figures too. Our workbook takes the last Catalyst workbook and gives an updated copy, with a list of the cells that
do not agree and of what is left to do by hand.

### On a server for the team

Set `BVA_HOST=0.0.0.0` and `BVA_HOSTS` to the name of the server, and put HTTPS in front of it. `docker compose up` runs the same
app. The Docker files have not been tried yet. Runs, users and choices are in `runs/`, so back up that folder and `config_seed/`.

### Figures the GL cannot give

`config_seed/` keeps these, each with its source. Update them when they change:

- `fund_lines.yaml`: carry forward and receipts
- `reco_items.yaml`: reconciling items such as a tranche not yet in the GL
- `manual_entries.yaml`: expenses that are in the MIS and not in the GL
- `grant_ledgers.yaml`: grant ledgers with the opening balance of the year

## Run the tests

```bash
uv run pytest
```

The tests against the workbook are skipped when the source files are not there. If the files are in
another folder, set `BVA_GOLDEN_DIR` to it.

## Folders

- `core/` has all business logic and no web code
- `api/` has the web app: sign in, roles and the calls of the screen
- `web/` has the React screen. After a change run `npm ci` and `npm run build` in it
- `config_seed/` has the starting config
- `scripts/` reads the first config from the workbook. `core/` must not import them
- `tests/golden/` has the source files, which stay off git

Keep this repo private. The scripts and documents carry grant amounts and party names.
