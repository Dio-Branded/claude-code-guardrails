# Claude Code guardrails and skills

Two small pieces from the Claude Code setup I use every day: a safety hook that keeps an agent from
taking three actions that must stay with a person, and a skill that prepares email as a draft and never
sends it.

I use Claude Code for recurring office workflows: assembling document packages, checking the status of
open processes and preparing email. The agent does the preparation. Sending, submitting and anything else
that leaves my hands for good stays with me. This repository is the part of that setup that is general
enough to share.

```
hooks/
  guard.py                PreToolUse hook: asks or denies before three kinds of action
  test_guard.py           25 cases, no dependencies
  settings.example.json   how the hook is registered
skills/
  email-draft/
    SKILL.md              when to use the skill and how
    scripts/create_draft.py   builds the draft in Gmail and verifies it is there
```

## Why a hook

I had three rules written in my instructions file:

1. Never send an email without my explicit confirmation.
2. Never automate one specific government portal. Its firewall blocks the whole IP after a few scripted
   requests, and then I cannot use the portal myself.
3. Never press the final Send, Apply or Submit button on a form. Fill it in and leave the click to me.

Written rules work most of the time. For actions that cannot be undone, most of the time is not enough,
so the rules moved from prose to code. The prose stays; the hook is the net under it.

## What the hook does

Claude Code calls `guard.py` before every Bash, PowerShell, WebFetch and MCP tool call and passes the
call as JSON on stdin. The hook answers with a permission decision, or stays silent and lets the call
through.

| Rule | What it looks for | Decision |
|---|---|---|
| Sending email | Outlook `.Send()`, `smtplib`, the Gmail API, `Send-MailMessage`, MCP mail tools that send, reply or forward | Ask me |
| Protected site | The protected domain together with anything that automates a request (curl, requests, Selenium, Playwright and so on) | Deny |
| Final button | A click on Send, Apply or Submit, `form.submit()`, `type=submit` followed by a click | Deny in a command; ask if it is inside a script file |

Tools that only create a draft or read mail pass without a prompt.

### Design decisions

- **It reads the scripts, not only the command.** `python fill_form.py` says nothing by itself, so the
  hook opens the `.py`, `.js` and `.ps1` files that a command runs and checks their contents.
- **Ask versus deny.** Email is sometimes legitimate, so the hook asks. The protected site is never
  legitimate, so it denies. A submit click typed straight into a command is denied; inside a script file
  it asks, because a file can contain the word for good reasons and I can read it before deciding.
- **It fails open.** If the hook itself breaks (bad input, an exception), it exits without a decision. A
  broken guard should not leave the machine unusable. The written rule still applies.
- **Lines that only name the button do not count.** A comment such as `# NEVER click Submit here`, or
  the assistant's own deny list, mentions the button without pressing it. Those lines are skipped, also
  when they sit next to a real line of code.
- **Cookie banners are not submissions.** Accepting a cookie notice is a click near the word "accept",
  not the end of a form.
- **Two languages.** I work in Spanish and English, so the button words are in both ("enviar",
  "postular", "submit", "apply").
- **Everything it stops is logged** to `guard.log`, with the time, the decision, the rule and the start
  of the command.

### What it does not cover

- Code that builds the string at run time or is obfuscated.
- A script called from another script: only the files named in the command are opened.
- Anything done outside Claude Code.
- False positives exist. A command that only writes a note containing the protected domain and a
  network word is denied too. I write that note with the editor tool instead of loosening the rule.

## Install

1. Copy `hooks/guard.py` somewhere stable and set `PROTECTED_DOMAINS` at the top to your own list.
2. Merge `hooks/settings.example.json` into `~/.claude/settings.json`, with the real path to `guard.py`.
3. Run the tests: `python hooks/test_guard.py`.

To turn it off: `/hooks` inside Claude Code, or remove the `hooks` key from the settings file.

## Tests

```
$ python hooks/test_guard.py
25/25 cases OK
```

Each case feeds the hook the same JSON that Claude Code sends and checks the decision: sending mail from
a one-liner, from a script and through an MCP tool; saving a draft; requests to the protected site;
submit clicks in a command and in a file; a form filler that only says "never click Submit"; a cookie
banner; ordinary commands; and broken input, which must never block.

## The email-draft skill

The skill is the other half of the same idea. The agent writes the message to a small Markdown file
(recipients, subject, attachments and body), and `create_draft.py` turns that file into a Gmail draft
through a browser session that is already signed in.

- Everything is validated before the browser opens: addresses, subject, body and that each attachment
  exists. A half-valid file creates nothing.
- After saving, the script opens Drafts and checks that the subject is really there. It reports
  `DRAFT SAVED`, `NO SESSION`, `FAILED` or `NOT VERIFIED`, and the skill says what to do in each case.
- There is no code path that sends. If someone added one, the hook above would ask first.
- The Markdown file stays in the project folder as a record of what was drafted.

`ACCOUNTS` at the top of the script maps an account name to the text that identifies that mailbox;
replace it with your own. The script needs Python, Selenium and Chrome.

## License

MIT. See `LICENSE`.
