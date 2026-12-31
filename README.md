# Notified

Free, open-source Windows app that pulls the latest Indian regulatory updates relevant to chartered accountants into one place: an in-app results browser, an Excel tracker, PDFs, full-text search and a client-ready digest. It also keeps your client list and works out what each client has to file, and by when, and takes a tax notice from the PDF to the reply.

No account, no API keys, no subscription. Download `Notified.exe` from [Releases](https://github.com/aiforseries/notified/releases/latest) and double-click it. The file is new and not signed, so Windows may show a blue warning: choose **More info**, then **Run anyway**. The SHA-256 of the file is beside it, to compare. Then add a client, or press **Fetch updates** to see what the regulators have published.

## What it covers (73 sources)

| Group | Sources |
|---|---|
| ICAI & Audit | ICAI announcements, exposure drafts open for comment; NFRA circulars, orders, consultation papers, inspection / AQR / FRQR reports and guidelines, press briefs |
| MCA | e-Gazette (Ministry of Corporate Affairs rules & notifications), PIB press releases |
| Direct Tax | CBDT notifications / circulars / updates (e-filing portal), e-Gazette CBDT notifications, PIB CBDT releases |
| GST & Customs | CBIC GST + Customs notifications, circulars, instructions; GSTN advisories; PIB CBIC releases; DGFT notifications, public notices, trade notices, circulars |
| SEBI | Circulars, master circulars, regulations, gazette notifications, press releases |
| RBI | Notifications (incl. FEMA), master directions / circulars, press releases |
| Labour | Ministry of Labour (Labour Code rules, notifications, press releases), EPFO, ESIC, e-Gazette Labour |
| Data Protection & Cyber | e-Gazette MeitY (DPDP Act / Rules, IT Act), PIB MeitY releases; CERT-In advisories, directions and guidelines |
| Insolvency & Valuation | IBBI regulations, circulars, notifications, guidelines, discussion papers, press releases |
| IFSC / GIFT City | IFSCA circulars, regulations, notifications, guidelines, press releases |
| Corporate Law | ICSI standards & updates; CCI regulations, press releases, combination approvals |
| Insurance & Pension | IRDAI circulars, regulations, notifications, guidelines; PFRDA circulars, regulations, notifications, guidelines |

High-volume feeds (RBI press releases, PIB Finance, CCI combination approvals) are unticked by default.
mca.gov.in and incometaxindia.gov.in block automated access, so they are reached through the e-Gazette and PIB instead.

## Features

- **Today** – what is overdue, what is due this week, and what is waiting for you.
- **Work** – drop a GST, income tax or TDS notice (PDF) and Notified reads the client, reference, dates and amounts on your PC for you to confirm. Then it goes step by step: collect the papers, work out the figures, write the reply (Word or PDF), check it, and keep the acknowledgement. The same screen is your register of notices.
- **Clients** – add a client (or import a list from Excel), answer a few yes or no questions, and see what applies to them. Leave an answer on *Not sure* and the filing shows as *Check if this applies*; it is never hidden.
- **Compliance calendar** – GST, income tax, TDS, PF and ESI, MCA and SEBI due dates across all clients, by month or as a list. Each filing has its steps, a link to the portal, and a place for the filing date, acknowledgement number and notes. Dates that could not be fully confirmed say *Confirm this date*.
- **Record an event** – pick an event (AGM held, director appointed, new GST registration, …) and its date to get the forms and tasks that follow, with their due dates.
- **Client digests** – one PDF per client with only the updates and dates that affect them, under your firm's name and logo.
- **Backup** – everything in one file, papers included if you want, and back again.
- **Register** – every update as a dated register entry: regulator, type, reference number and title, newest first. Search titles, reference numbers *and the text inside downloaded PDFs*; filter by regulator, topic or owner. Tabs show what is Open, Action, Noted, Not relevant or on your Watchlist, with counts. Open an entry to read it beside the list, open it on the regulator's site or open the PDF, and stamp it with a status, owner, due date and notes. "Copy summary" gives text ready to paste in an email or WhatsApp.
- **Fast triage** – `1`-`4` stamp the selected entry and move on, `x` selects for bulk stamping, assigning or due dates. `/` search, `↑ ↓` move, `Enter` open, `o` open on site, `Esc` close, `?` lists every shortcut.
- **Dates from updates** – a button in the register: entries with a due date, grouped Overdue / This week / Later, plus dates suggested from titles ("extended to 31st January 2027") that you accept with one click. Suggestions are deliberately cautious; a title without a clear deadline gets none, so they are not a complete list.
- **Watchlist** – your own terms (a client's industry, a section, a form number), matched as whole words in titles, reference numbers and indexed PDF text. Matches lead the notification after a background check.
- **Excel tracker** – `Latest fetch` (what you just fetched), `All updates` (history), `Events & notices` (webinars, courses, student and admin notices, kept out of the way) and `Sources` (what was checked, with links). Titles link to the official page; Status is a dropdown coloured like the app's stamps. Status / Owner / Due / Notes are kept across refreshes, whether you edit them in Excel or in the app; if both changed, the newer edit wins. Before v0.6 first rewrites your tracker it keeps a copy (`... (before v0.6).xlsx`); a tracker that can't be read is kept under a new name, never overwritten.
- **Sources** – for each source, when it was last read successfully, the date of its latest item, and the error with a link to the site when it needs checking by hand.
- **Key changes** – new or amended rules, regulations, master directions, frameworks and standards, and requirements taking effect, are flagged *Key change* in the register, the tracker and the digest (which lists them on its cover).
- **Digest PDF** – an A4 summary of a period grouped by topic, with a deadlines & extensions box, ready to send to a partner or client. Choose everything, key changes and deadlines, or only what you marked Action, and see what will be in it first. Entries marked Not relevant are left out, and your team's owners and notes are printed only if you switch on *Include team notes*.
- **Duplicates merged** – the same document seen via the regulator, e-Gazette and PIB shows as one row ("Also at").
- **Topic tags** – keyword rules (Audit, Risk, Controls & Internal Audit, GST, Labour & Payroll, Deadline / Extension, Posted late, …); events/CPE, student/exam, enforcement news and internal admin notices are tagged so they can be hidden. Edit `tag_rules.json` in the output folder to tune.
- **Posted late** – a document that appears after its date was already checked is still caught and flagged. If you have not run Notified for a while, the next run also covers the gap (up to 180 days).
- **Runs in the background** – optional daily / weekly checks from the system tray with a Windows notification ("5 new updates: SEBI 3, RBI 2"); can start with Windows. If every site fails, for example because the PC has just woken without a network, it tries again later instead of counting the day as checked.
- **Update check** – tells you when a newer Notified is on GitHub (can be turned off in Settings). The download is checked against the SHA-256 GitHub records for it; each release also carries `Notified.exe.sha256`.
- Five themes, each light, dark or matching Windows. The window uses Windows' built-in Edge WebView2, so nothing extra to install on Windows 10/11.

## Command line

```
Notified.exe --cli --days 7                    # fetch with the sources/PDF choices saved in the app
Notified.exe --cli --since 01-04-2026 --pdf SEBI,RBI --digest digest.pdf   # add --digest-notes to print owners and notes
Notified.exe --search "related party"          # search history + PDF text
Notified.exe --list                            # list source ids
```

The prompt comes back before the results do. To wait for them, add `| more` (Command Prompt) or `| Out-Host` (PowerShell).

## Caveats

- Compliance due dates are worked out from rules shipped with the app and from what you enter. They are a guide: confirm them on the official site before you rely on them.
- Notices are read by rules, not AI, and nothing is sent anywhere. What the app is not sure of stays blank. Scanned and password-protected PDFs can't be read, so their details are typed in. Check everything against the notice, and read a reply before you send it.
- Titles, dates and links are as published by each regulator; always rely on the official document.
- CBDT circulars come from the e-filing portal's Latest News, which does not carry all of them: of circulars 1 to 7 of 2026 it listed only 1, 2, 6 and 7. Check incometaxindia.gov.in by hand for the rest.
- Many regulators go months without publishing in a category (SEBI master circulars, PFRDA regulations, NFRA orders), so an empty source is usually quiet, not broken. A page whose listing cannot be found is reported as an error rather than as "nothing new".
- A daily GitHub check (`Source health` workflow, `tools/health.py`) reads every source and tells apart *quiet* (nothing lately, older items still read), *suspicious* (nothing in 400 days) and *failing*. It retries failures, and opens an issue only when a source is bad two days running. CBIC, DGFT, EPFO and ESIC only answer Indian networks, so the cloud check skips them; run `python tools/health.py` locally to include them.
- GitHub pauses scheduled workflows after 60 days without repository activity, and the daily check stops with it. The workflow opens a reminder issue ten days before; push a commit, or re-enable it under Actions > Source health.
- Site certificates are verified first. Several government sites ship broken certificate chains; for those the app continues without verification, site by site, and logs it.
- Government sites change layouts. A broken source shows as ERROR on the tracker's *Sources* sheet and in the app's Sources view (with a link to check manually) and never stops the others. When only part of a source could be read it shows as Partial, and that period is read again on a later fetch.
- PDF search needs the PDFs downloaded (tick "Save PDFs" for a regulator). Scanned PDFs and Hindi text aren't searchable.

## Build from source

```powershell
python -m venv .venv; .venv\Scripts\activate
./build.ps1                                # -> dist\Notified.exe
python -m notified                         # run the app from source
python -m notified.probe sebi --days 30    # live-test adapters
python tools/run_tests.py                  # all tests, no network needed
```

Every push and pull request runs the tests on Ubuntu and Windows. Pushing a tag `v*` runs them again, builds the exe on GitHub Actions and attaches it to a Release with its SHA-256.

To add a source: subclass `Source` in a module under `notified/sources/` (see `base.py`), list it in the module's `SOURCES`, and add the module name to `MODULES` in `sources/__init__.py`. Only use openly published listings. `fetch()` must raise when the listing is missing: an empty list means "read it, nothing in range".

## Licence

MIT
