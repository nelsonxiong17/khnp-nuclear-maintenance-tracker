# KHNP nuclear maintenance tracker

Scrapes the five KHNP maintenance pages daily at **11:43 AM Singapore time** (03:43 UTC), using GitHub Actions. Each successful run saves a dated Excel workbook under `Outputs/` and commits it back to the repository.

## Install on GitHub

1. Create a new repository named `khnp-nuclear-maintenance-tracker` (public or private) at https://github.com/new. Initialize it with a README if uploading via the web UI.
2. Extract the supplied ZIP and upload the **contents**, not the containing folder, to the root of the default branch (normally `main`). Ensure `.github/workflows/daily_khnp.yml` and `Outputs/.gitkeep` are included. If the web upload omits dotfiles, create these paths using **Add file > Create new file** or push with Git.
3. In **Settings > Actions > General**, ensure GitHub Actions is enabled. The workflow requests `contents: write`; repository/organization policies and branch protection must allow its bot to push to the default branch. If applicable, select **Read and write permissions** under Workflow permissions and save.
4. Go to **Actions > Daily KHNP nuclear maintenance tracker > Run workflow** and select the default branch. Verify the run succeeds and the XLSX appears in `Outputs/`. The daily schedule will operate automatically thereafter. GitHub may delay scheduled runs; they are not a real-time guarantee.

No personal access token or other secrets are needed for a normally configured repository. If publishing the repository, confirm that you are comfortable with its historical maintenance outputs being publicly accessible.

## Output

- File name: `KHNP_maintenance_YYYYMMDD.xlsx`, using the Singapore calendar date.
- `data`: reactor name (Korean, whitespace removed), maintenance start and end dates (YYYY.MM.DD), and scrape date.
- `comparison`: all current and prior reactor names, English mapping from the original script, prior/current dates, `has_changed`, signed day changes, and `change_type`.
- The first successful run has only `data`. Later runs compare with the most recent strictly earlier valid filename date, even after missed days. Same-day manual reruns replace that day's workbook and still compare against the preceding available day.
- `start_date_change` = prior start minus new start; `end_date_change` = new end minus prior end; their sum is the net increase in scheduled maintenance duration in days. Positive values indicate earlier starts, later ends, or longer maintenance respectively. If either date is absent, the corresponding delta is blank; the total is blank unless both deltas can be calculated.
- `change_type`: unchanged, dates_revised, maintenance_added, maintenance_removed, reactor_added, or reactor_missing. A missing reactor is not assumed to mean maintenance cancellation. Review missing reactors for source coverage changes. New reactor names absent from the original mapping retain their Korean name and have an empty English name.
- HTTP errors, empty pages, unrecognised date formats, or conflicting duplicate reactor rows fail the job rather than save a misleading workbook. The scraper assumes one maintenance period per reactor, as in the original. If KHNP changes the source structure, inspect the failed run and adjust the parser.

## Run locally

Python 3.12 recommended:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scrape_khnp.py
```

The offline tests use synthetic HTML and workbooks only. They do not validate current live KHNP availability, structure, access from GitHub-hosted runners, or actual GitHub permissions. Use the initial manual Actions run to verify these.

## Source

Adapted from the supplied `KHNP - nuclear maintenance.py`, preserving the original URL pattern and Korean/English name mapping. Data source: https://npp.khnp.co.kr/ON004004002005001 through https://npp.khnp.co.kr/ON004004002005005.
