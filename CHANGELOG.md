# Changelog

## 2.0.0

**Notices, from the day they arrive to the reply.**

**New**
- **Work:** a new screen with every notice of the practice: open, replied and closed, with the next step and the reply date
- **Drop the PDF:** the app reads the client, the kind of notice, the reference, the dates and the amounts on your PC, and shows where each one came from. You confirm before anything is saved
- **19 kinds of notice** for GST, income tax and TDS, each with the papers it needs, the form to reply in and the law behind it. Any other notice works too
- **Papers:** tick off what is in, drop files on the list, and get a letter that asks the client for the rest. Files are copied into one folder per notice
- **Figures:** the difference, what explains it, what is left, and an estimate of GST interest with the working and the source
- **Reply:** the letter fills itself in from the notice and your figures. Change any words you like, then save it as Word or PDF
- **Check and send:** a list of what is still open, a reply pack with the papers numbered in order, and a place for the acknowledgement number
- **More time granted?** Set the new date. The old one stays on record
- **Point by point:** the reply is written one point of the notice at a time, and a second person can read it and leave remarks
- **What applies to your clients:** answer one question for all clients on one page, instead of opening each client
- **Import your own list:** the Excel import reads your office's own headings, with GSTIN, PAN and who handles the client
- **Whose work:** show one person's work on Today, Calendar and Clients, and hand over several clients at once
- **Copy what is pending:** a message for a client with what is due, ready to paste
- **Board meetings:** plan one ahead and get the date for the notice. Record an AGM for many companies at once
- **Tell clients about an update:** one short text per client, and a tick when it is sent
- Clients can hold their GSTINs, PAN and address
- Ctrl+K finds a notice by its title, reference, client or papers

**Changed**
- **A new look:** white sheets on a desk inside a cloth cover, in all five themes, with more depth in the dark ones
- **Faster:** in a test with 300 clients, Clients opens in about 1 second instead of 4.6, and 40 client digests take half a second instead of 15
- Filing rows are calmer: red only when late, and nothing moves when you mark one filed
- One Undo everywhere, from the message or with Ctrl+Z
- "Handled by" is the one name for who looks after a client. Excel files with "Owner" still import
- All screens fit small laptop windows, and Windows high contrast is supported
- "Something happened" is now called Record an event. A notice recorded there offers "Set up the reply"
- A backup includes the papers. You can leave them out, and you see the size first
- Moving to another output folder can take the papers along

**Fixed**
- A half-filled client form keeps what you typed while the app is open
- If something can't be read or saved, the app says so where you are working, keeps your words and offers Try again
- Clicking or pressing Enter twice no longer adds a paper or a notice twice
- Moving a reply date in the Calendar moves it in the notice too, and a hearing goes with its notice

**Decisions made while building this**
- A detail the app is not sure of stays blank. It never guesses a reply date
- The reply date is kept in one place, so Work, Today and the Calendar always agree
- Your files are copied, never moved. Removing a paper puts it in a Removed folder, and deleting a notice leaves its papers
- No paper goes with the reply until you tick it
- The letter says an amount is accepted only when you tick that part. A payment date alone only works out the interest
- If a figure changes after you edit a paragraph, the app asks which text to keep
- PAN and GSTIN are covered on the client's page, and left out of file names and client digests
- If the points add up to more than the notice asks for, the app asks you to check. It doesn't correct the amounts
- "Yes for all" only ticks the answers. Nothing is saved until you press Save
- No AI, and nothing about a notice leaves your PC

**Good to know**
- The reader was tested on sample notices, not yet on real ones. Check every detail against the PDF
- Scans and PDFs with a password can't be read. You type the details, and a scan is kept with the work
- Interest is an estimate. It leaves out cash that was already in the ledger on the due date
- The app doesn't file for you. You file on the portal and note the acknowledgement
- Version 1.0 can't restore a backup made by 2.0
- If you edit a client in 1.0 after using 2.0, its GSTIN, PAN and address are lost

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
