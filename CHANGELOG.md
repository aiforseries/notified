# Changelog

## 1.0.0

**What to file, for which client, by when.**

**New**
- **Clients:** add a client, answer a few yes or no questions, and Notified works out the due dates. Import a list from Excel
- **Compliance calendar:** month and list views of what is due across clients, with GST, income tax, TDS, PF and ESI, MCA and SEBI dates
- **Something happened:** pick an event, such as an AGM, a new director or a new GST registration, and get the forms, dates and steps. A notice can carry its reference number
- **Today:** what is overdue, what is due this week and what needs a look
- **Client digests:** one PDF per client with only the updates and dates that affect them, with your firm's name and logo
- **Mark filed:** keep the filing date, acknowledgement number and notes; mark several at once, with undo
- **Search:** Ctrl+K also finds a filing by its acknowledgement number and an event by everyday words, such as scrutiny
- **Themes:** Ink, Oxblood, Graphite, Aubergine and Paper, each light, dark or matching Windows
- **Back up and restore** everything in one file

**Changed**
- The green look is gone, in the app, the icon, the Excel tracker and the PDFs
- Changing the output folder can copy your data to the new one

**Fixed**
- Your data is found again after OneDrive moves your Documents folder
- A note typed just before closing the window is saved
- Notified no longer holds up a Windows shutdown or restart
- The first notification after starting the app now appears
- Opening Notified from the tray no longer shrinks a maximised window
- Windows clearing its temporary files no longer breaks an app left running for days
- `Notified.exe --search` and `--list` show their results again
- Status colours show in Excel
- On a small laptop screen the window opens to fit it

**Decisions made while building this**
- Ink is the default theme
- The practice setting (CA, CS or both) starts on CA. It changes what comes first and never hides anything
- A question left on Not sure never hides a filing: it shows as "Check if this applies"
- A client with open questions shows how many, and is never listed as having nothing due
- Trusts are asked if they need an audit: the return is due 31 October with one and 31 July without one
- Listed companies exempt from the corporate governance rules, or on an SME exchange, don't get the deadlines those rules set
- Dates that could not be fully confirmed say "Confirm this date" and why
- Notified does not guess that a client crossed a tax audit limit; you answer that question
- A filed entry is never changed when its event or client details change later
- No AI summaries in this version

**Good to know**
- Due dates are a guide. Confirm them on the official site before you rely on them
- Unspent CSR money, the yearly report on investment abroad (APR) and the new ESI Form 8B are included. We could not confirm that the ESIC portal accepts Form 8B yet
- Copying your data to a folder that has an old tracker keeps that tracker there under a new name
- A client that deducts TDS only on salary still sees Form 140. Mark it "Doesn't apply"
- Extensions are found in the updates you fetch; you confirm each one before any date moves

## 0.6.0

**From reading updates to acting on them.**

**New**
- **Deadlines:** due dates in one view, grouped Overdue / This week / Later, with dates suggested from titles
- **Watchlist:** add client names or terms and see every match, including inside saved PDFs
- **Faster triage:** status tabs, keys `1`-`4` to mark, bulk edit, undo
- **Reading pane:** details open beside the list, with a summary ready to paste into email or WhatsApp
- **Sources:** see when each site was last read and which need a look
- **Digest:** preview it first; choose everything, key changes and deadlines, or only what you marked Action

**Fixed**
- Saving in Excel no longer overwrites what you marked in the app
- Formal circulars and notifications are no longer hidden as events or admin notices
- Gaps between fetches are caught up, up to 180 days back
- Similar titles on the same day no longer open the wrong PDF
- An unreadable tracker is kept, not overwritten

**Changed**
- Digests leave out Not relevant entries, and print team notes only if you ask
- The tracker has a new Due column; your old tracker is kept as a copy

**Good to know**
- Quit the old version from its tray icon before starting this one
- The e-filing portal does not list every CBDT circular; check incometaxindia.gov.in too
