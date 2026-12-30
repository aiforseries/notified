# Notified 2.0: do the work

1.0 tells a practice what to file, for which client, and by when. 2.0 helps to do it: read the notice, collect the papers, work out the figures, write the letter, get it checked, and keep the record.

It stays free, open source, offline and on one PC. No account, no API keys, no AI. Chartered Accountants come first. Company Secretary work gets the same care, but is never the first thing a CA sees.

## What is new, in user terms

**Work.** Every notice, audit, assessment or meeting is a job with a client, a due date, a person and five or six steps. Open it and you see the one step to do next. When it is finished, it is stamped.

| Job | Steps |
|---|---|
| Notice (GST, income tax, TDS) | Read, Papers, Figures, Reply, Check, Send |
| Audit or assessment | Plan, Papers, Books, Report, Sign-off |
| Board meeting or AGM | Agenda, Notice, Meeting, Minutes, After |

**Letters.** Pick a letter and a client, and it fills itself in. Anything missing is marked in amber. You can type anywhere in it, change a fact beside it, and save it as a Word file.
- CA: reply to a notice, request for documents, engagement letter, management representation letter.
- CS: meeting notice, minutes, certified resolution.

**Papers.** Each client has a folder on your own PC. Files added to a job land there under sensible names. They are ordinary files: open, copy or print them without Notified.

**Registers.** Notices and appeals, UDINs and DSC expiry, for the whole practice. Members or partners, directors and charges, on each client. They fill up as you work: signing an audit adds the UDIN, and an expiring DSC is flagged before you sign.

**Estimates.** Interest and late fee, with the working shown, the source of the rate, and the date it was checked. Always marked "Estimate". You can type your own rate.

## How it fits with 1.0

One new item in the side bar: **Work**. It has three tabs: Jobs, Letters, Registers. Everything else goes where people already look.

| 1.0 screen | What 2.0 adds |
|---|---|
| Today | An in-tray for notices, open jobs, papers awaited, UDINs and DSCs that need a look |
| Clients | Work, Papers and Registers tabs beside the overview |
| Calendar | Job dates beside filing dates |
| Something happened | "Notice received" starts a job. A decision at a board meeting starts the filing that follows |
| Search (Ctrl K) | Finds jobs, letters and files too |
| Settings | Papers folder; backup includes papers |
| Register, Sources, Digests | No change |

"Your practice" in Settings (CA, CS or both) decides what comes first. Nothing is hidden.

## Order of building

1. **2.0: notices from start to finish.** Jobs, papers, the reply letter and document request, the notices register, GST interest, and the backup that includes papers. It is the most useful single thing for a CA and it proves every shared part.
2. **2.1: audits and assessments.** Audit steps, engagement and representation letters, UDINs, DSC expiry.
3. **2.2: meetings.** Board meeting and AGM, meeting notice, minutes, resolutions, members, directors and charges.
4. **2.3: more estimates and templates.** Other interest and late fees, each only once sourced; templates that a firm can edit for itself.

Each release is useful alone. Nothing half-built is shown.

## Storage

- **Database:** new tables only, in the same file. 1.0 tables are not changed, so 1.0 can still open the file. Likely tables: `jobs`, `job_steps`, `job_items` (papers wanted, checks, agenda, areas), `drafts`, `papers`, `register_entries`, `estimates`, `job_log`.
- **Papers:** files in `Documents\Notified\Papers\<client>\<job>`. The database keeps the path, size and a fingerprint, so a file moved or changed outside the app is noticed and never silently lost. Files are copied in, and the original stays where it was. Deleting goes to the Recycle Bin.
- **Letters:** the answers and the edited text are saved. Each saved Word file is kept as a version. Changes made later in Word stay in Word and are not read back.
- **Word files:** made on the PC with an open source library. Word is not needed to create them.
- **Reading a notice:** the text is read from the PDF on the PC with `pypdf`, which 1.0 already uses. The person confirms every field. A scanned PDF has no text, so the same form appears empty.
- **Backup:** the 1.0 backup leaves out saved PDFs and rejects files it doesn't know. 2.0 needs a new backup format that includes papers, shows the size first, and still restores 1.0 backups. 1.0 will not be able to restore a 2.0 backup, and the app must say so.

## Main risks

| Risk | What we do |
|---|---|
| **Template wording is wrong or out of date** | A practising CA and CS review every template before release. Each shows who reviewed it and when. The app says it is a starting point. |
| **A rate or time limit is wrong** | Same rule as 1.0: a source, a checked date and a confidence for each. No source, no built-in rate; the person types it. Reply dates come from the notice itself. |
| **Special relaxations and exceptions** | Estimates say what they leave out. The figure can always be changed. |
| **Personal data (PAN, DIN, addresses, DSC details)** | Hidden on screen until asked for, never in a file name, log or client digest. Plain advice to use a Windows password and disk encryption. |
| **DSC passwords** | Never stored. There is no field for one, and the note beside the register says so. |
| **Lost papers** | Backup includes them, a missing file is flagged, and nothing is deleted without the Recycle Bin. |
| **It gets heavy for a first-time user** | One main button on each step, no setup, and every part works without the others. |

## Left out

- Filing on any portal, or logging in to one.
- Sending email or messages. The app makes the file and you send it.
- AI drafting or summaries.
- Several PCs sharing one database, a client login, or cloud sync.
- Billing and time sheets.
- Reading scanned notices. This needs text recognition, which can be looked at later.
- Case law and legal advice.

## Checked for the mockup (30 December 2026)

| Used in the mockup | Source | Note |
|---|---|---|
| GST scrutiny notice in ASMT-10, reply in ASMT-11, up to 30 days or as extended | [CGST Rules, rule 99, CBIC](https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/rules/cgst_rules/active/chapter11/rule99_v1.00.html) | Official |
| Interest runs from the due date to the date of payment | [CGST Rules, rule 88B, CBIC](https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/rules/cgst_rules/active/chapter9/rule88b_v1.00.html) | Official |
| 18% a year under section 50(1) | [Notification 13/2017-Central Tax](https://gstcouncil.gov.in/sites/default/files/2024-04/notfctn-13-central-tax-english.pdf) | Official text of 2017. Later changes were seen only in search results, so check the amended text before release |
| Form 26 replaces 3CA, 3CB and 3CD from tax year 2026-27, due 30 September 2027 | [Form 26 FAQs, Income Tax Department](https://www.incometaxindia.gov.in/documents/d/guest/form-26-faqs) and the 1.0 rule file | Seen as search extracts; the date is also in the 1.0 rules |
| 7 days' notice of a board meeting, section 173(3) | [Section 173, ca2013.com](https://ca2013.com/173-meetings-of-board/) | Not an official site, seen as a search extract. The mockup keeps a spare day |
| UDIN within 60 days of signing | [ICAI UDIN FAQs](https://udin.icai.org/faqs) | Seen as a search extract. The mockup counts the signing day, the safer reading |

Everything marked as a search extract must be read in full before it goes into the app. The quorum is left for the person to check, because we have not sourced it.

## Questions for the owner

1. **Who will review the template wording?** Recommended: one practising CA for the CA letters and one CS for the meeting papers, named in the app. Letters should not be released without this.
2. **Should notices come first, as 2.0, with audits in 2.1 and meetings in 2.2?** Recommended: yes.
3. **Should papers be copied into Notified's folder, or left where they are and linked?** Recommended: copied. Links break when files move, and a backup would miss them.
4. **Should backups that hold papers have a password?** Recommended: optional, off at first, with a clear warning that a forgotten password cannot be recovered.
5. **Should a firm be able to change the templates?** Recommended: yes, in 2.3, by editing a copy in Word. The originals stay available.
6. **Is one PC still right, with two or more people in an office?** Recommended: yes for all of 2.x. Sharing is a separate and much larger piece of work.
