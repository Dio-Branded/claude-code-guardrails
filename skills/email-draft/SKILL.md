---
name: email-draft
description: Leaves an email as a DRAFT in Gmail with recipients, subject, body and attachments, without sending it. Use when asked to "draft the email", "leave it in drafts", "prepare the email for X", or whenever an email is written that the person will send themselves (to a vendor, a public office, a recruiter, a client), even if the word "draft" is not used.
---

# Email draft in Gmail

The person sends their own email. What saves them time is finding the message already in Drafts, complete,
so they only review it and press send. This skill does that and nothing else.

## Steps
1. **Write the draft file** in the folder of the matter it belongs to, named
   `DRAFT_Email_<recipient>_<YYYY-MM-DD>.md`. It stays as a copy even if Gmail fails. Format:

       # DRAFT - Email to <who> (send from <account>)
       # To: one@example.org, other@example.org
       # CC: copy@example.org
       # Subject: Subject text
       # Attachment: C:\full\path\file.pdf
       # Account: personal

       Dear team,
       ...

   The `#` lines at the top are the header; the body starts at the first line without `#`.
   One `# Attachment:` line per file, with the full path. `# BCC:` also exists.
2. **Create the draft** by running the script, without reading it first:

       python scripts/create_draft.py <file.md>

   Options: `--account work` and `--attachment <path>` (repeatable). It takes about a minute. Before the
   browser opens it validates addresses, subject, body and that every attachment exists.
3. **Read the last line of the output** and act on it:
   - `DRAFT SAVED in <address>`: done. The script already checked that the subject shows up in Drafts.
   - `NO SESSION for the ... account`: that account is not signed in on the automation profile. Ask the
     person to sign in there; do not try another route.
   - `FAILED` or `NOT VERIFIED`: the compose tab is left open. Look at Drafts before retrying, because
     every run creates a new draft and they can pile up.
4. **Report** which account it landed in, for whom, with what subject and how many attachments, and that
   it was not sent.

## Writing
- The body is plain text: no bold, no tables, no Markdown. Lists use `1.` or `-`.
- Addresses come from a verified source (a document, the official site, an earlier email). If there is no
  source, ask; never guess an address.
- Say where each figure the recipient could dispute came from (date, amount, case number), and tell the
  person which ones to double-check before sending.

## Limits
- The script only writes and saves. Nothing is ever added that presses the send button or uses a send
  keyboard shortcut: email leaves only by the person's own hand. The `guard.py` hook in this repository
  backs that rule up from the outside.
- Do not delete or edit existing drafts. If one needs fixing, say which one to delete and create a new
  one, or describe the change so the person makes it in Gmail.
- It works in a new tab of the automation Chrome and leaves the other tabs alone.
- Gmail only.

## If it stops working
- Gmail rejects `innerHTML` (Trusted Types): that is why the body is inserted as text nodes. If the editor
  changes, check the selector `div[role='textbox'][contenteditable='true']`.
- The attachment goes through `input[type='file'][name='Filedata']` and counts as uploaded when one
  `input[name='attach']` per file appears.
- Gmail saves the draft when it detects a keystroke; the script types a space and deletes it.
