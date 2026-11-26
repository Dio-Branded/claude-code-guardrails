# -*- coding: utf-8 -*-
"""Leaves an email as a DRAFT in Gmail, built from a DRAFT_*.md file. It never sends.

    python create_draft.py notes/DRAFT_Email_Vendor.md
    python create_draft.py DRAFT.md --account work
    python create_draft.py DRAFT.md --attachment C:/path/a.pdf --attachment C:/path/b.pdf

File header (lines that start with #; everything after is the body):

    # To: one@example.org, other@example.org
    # CC: copy@example.org
    # BCC: hidden@example.org
    # Subject: Subject text
    # Attachment: C:\\full\\path\\file.pdf      (one line per file)
    # Account: personal                         (a key of ACCOUNTS below)

It only writes and saves. The email stays in Drafts and the person sends it by hand.
It attaches to the Chrome that is already open on the debugging port and works in a NEW TAB,
so it does not step on whatever is open in the main window.
"""
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

PORT = 9222
PROFILE = os.path.join(os.environ.get("TEMP", "."), os.environ.get("CHROME_PROFILE", "assistant_profile"))
# Account name -> text that identifies that mailbox in the Gmail tab title. Replace with your own.
ACCOUNTS = {"personal": "@gmail.com", "work": "example.org"}
ADDRESS = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
BODY = "div[role='textbox'][contenteditable='true']"


def read_draft(path):
    lines = open(path, encoding="utf-8-sig").read().splitlines()
    meta = {"to": [], "cc": [], "bcc": [], "subject": "", "attachments": [], "account": ""}
    i = 0
    while i < len(lines) and (lines[i].startswith("#") or not lines[i].strip()):
        m = re.match(r"#\s*(To|CC|BCC|Subject|Attachment|Account)\s*:\s*(.+)", lines[i], re.I)
        if m:
            key, value = m.group(1).lower(), m.group(2).strip()
            if key in ("to", "cc", "bcc"):
                meta[key] += [c.strip() for c in re.split(r"[,;]", value) if c.strip()]
            elif key == "attachment":
                meta["attachments"].append(value)
            else:
                meta[key] = value
        i += 1
    meta["body"] = "\n".join(lines[i:]).strip()
    return meta


def problems(meta):
    """Everything is validated BEFORE the browser opens: nothing is created from a half-valid file."""
    out = []
    if (meta["account"] or "personal").lower() not in ACCOUNTS:
        out.append("unknown account: %s" % meta["account"])
    if not meta["subject"]:
        out.append("the '# Subject:' line is missing")
    if not meta["body"]:
        out.append("the body is empty")
    for c in meta["to"] + meta["cc"] + meta["bcc"]:
        if not ADDRESS.match(c):
            out.append("malformed address: %s" % c)
    for path in meta["attachments"]:
        if not os.path.isfile(path):
            out.append("attachment does not exist: %s" % path)
    return out


def browser():
    o = Options()
    try:
        urllib.request.urlopen("http://127.0.0.1:%d/json/version" % PORT, timeout=2)
        o.debugger_address = "127.0.0.1:%d" % PORT
        d = webdriver.Chrome(options=o)
        d.switch_to.new_window("tab")
        return d
    except Exception:
        pass
    o.add_argument("--user-data-dir=%s" % PROFILE)
    o.add_argument("--profile-directory=Default")
    o.add_argument("--remote-debugging-port=%d" % PORT)
    o.add_argument("--window-size=1500,1150")
    o.add_experimental_option("detach", True)
    o.add_experimental_option("excludeSwitches", ["enable-automation"])
    return webdriver.Chrome(options=o)


def index_of(d, account):
    """The /u/N number changes with the order in which the accounts signed in: the mailbox is found by its address."""
    mark = ACCOUNTS[account]
    for n in range(6):
        d.get("https://mail.google.com/mail/u/%d/#inbox" % n)
        time.sleep(6)
        if "/u/%d/" % n not in d.current_url:
            break
        if mark in d.title:
            m = re.search(r"[\w.+-]+@[\w.-]+", d.title)
            return n, (m.group(0) if m else mark)
    return None, None


def wait_for(cond, seconds, step=1.0):
    end = time.time() + seconds
    while time.time() < end:
        r = cond()
        if r:
            return r
        time.sleep(step)
    return None


def compose(d, n, meta):
    q = {"view": "cm", "fs": "1", "tf": "cm", "su": meta["subject"]}
    for key in ("to", "cc", "bcc"):
        if meta[key]:
            q[key] = ",".join(meta[key])
    d.get("https://mail.google.com/mail/u/%d/?%s" % (n, urllib.parse.urlencode(q, quote_via=urllib.parse.quote)))
    box = wait_for(lambda: [e for e in d.find_elements(By.CSS_SELECTOR, BODY) if e.is_displayed()], 45)
    if not box:
        return "the compose window did not load"
    box = box[0]
    # The text goes before the signature, if the account has one.
    # Gmail rejects innerHTML (Trusted Types), so the body is built from text nodes and <br>.
    d.execute_script(
        "var c=arguments[0], lines=arguments[1], ref=c.firstChild,"
        "    signature=c.innerText.trim().length>0, f=document.createDocumentFragment();"
        "lines.forEach(function(l,i){"
        "  if(i) f.appendChild(document.createElement('br'));"
        "  f.appendChild(document.createTextNode(l));});"
        "if(signature){f.appendChild(document.createElement('br'));"
        "              f.appendChild(document.createElement('br'));}"
        "c.focus(); c.insertBefore(f, ref);"
        "c.dispatchEvent(new InputEvent('input',{bubbles:true}));",
        box, meta["body"].split("\n"))
    for k, path in enumerate(meta["attachments"], 1):
        field = d.find_elements(By.CSS_SELECTOR, "input[type='file'][name='Filedata']")
        if not field:
            return "could not find the attachment field"
        field[0].send_keys(os.path.abspath(path))
        uploaded = wait_for(lambda: len(d.find_elements(By.CSS_SELECTOR, "input[name='attach']")) >= k, 180)
        if not uploaded:
            return "attachment %s did not finish uploading" % os.path.basename(path)
        print("  attachment uploaded: %s" % os.path.basename(path), flush=True)
    # One keystroke and its deletion: that is what makes Gmail save the draft.
    box.send_keys(" ")
    box.send_keys(Keys.BACK_SPACE)
    time.sleep(8)
    return ""


def is_in_drafts(d, n, subject):
    d.switch_to.new_window("tab")
    d.get("https://mail.google.com/mail/u/%d/#drafts" % n)
    key = re.sub(r"\s+", " ", subject).strip()[:50]

    def look():
        for r in d.find_elements(By.CSS_SELECTOR, "tr.zA")[:15]:
            if r.is_displayed() and key in re.sub(r"\s+", " ", r.text):
                return True
        return False
    return bool(wait_for(look, 40, step=3))


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0].startswith("--"):
        sys.exit("usage: python create_draft.py DRAFT.md [--account personal|work] [--attachment path]")
    if not os.path.isfile(args[0]):
        sys.exit("NOTHING WAS CREATED: the file %s does not exist" % args[0])
    meta = read_draft(args[0])
    for i, a in enumerate(args):
        if a == "--account":
            meta["account"] = args[i + 1]
        if a == "--attachment":
            meta["attachments"].append(args[i + 1])
    found = problems(meta)
    if found:
        sys.exit("NOTHING WAS CREATED:\n  - " + "\n  - ".join(found))
    account = (meta["account"] or "personal").lower()

    d = browser()
    n, address = index_of(d, account)
    if n is None:
        sys.exit("NO SESSION for the '%s' account in this profile. Nothing was created." % account)
    print("account: %s (%s)" % (account, address), flush=True)
    compose_tab = d.current_window_handle
    try:
        failure = compose(d, n, meta)
    except Exception as e:
        failure = "%s: %s" % (type(e).__name__, str(e).splitlines()[0][:160])
    if failure:
        sys.exit("FAILED: %s. Check the compose tab, it was left open." % failure)
    if is_in_drafts(d, n, meta["subject"]):
        drafts_tab = d.current_window_handle
        d.switch_to.window(compose_tab)
        d.close()
        d.switch_to.window(drafts_tab)
        print("DRAFT SAVED in %s. Not sent." % address, flush=True)
        print("  to: %s" % ", ".join(meta["to"]), flush=True)
        if meta["cc"]:
            print("  cc: %s" % ", ".join(meta["cc"]), flush=True)
        print("  subject: %s" % meta["subject"], flush=True)
        print("  attachments: %d" % len(meta["attachments"]), flush=True)
    else:
        sys.exit("NOT VERIFIED: I cannot see the subject in Drafts. The compose tab was left open.")
