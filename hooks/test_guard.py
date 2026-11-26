# -*- coding: utf-8 -*-
"""Tests for guard.py. No dependencies: python test_guard.py

Each case feeds the hook the JSON that Claude Code sends before a tool call and checks the decision
that comes back: "ask", "deny" or None (the hook stays silent and the call goes ahead).
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "guard.py")
TMP = tempfile.mkdtemp()


def decision(tool, tool_input, raw=None):
    payload = raw if raw is not None else json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": TMP})
    p = subprocess.run([sys.executable, GUARD], input=payload, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, "the hook must always exit 0"
    if not p.stdout.strip():
        return None
    return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"]


def script(name, body):
    path = os.path.join(TMP, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    return path.replace("\\", "/")


def bash(cmd):
    return decision("Bash", {"command": cmd})


FILLS_ONLY = script("fill_form.py", """
from selenium import webdriver
d = webdriver.Chrome()
d.find_element("id", "name").send_keys("Jane Doe")
# NEVER click Submit here: the person presses it
d.find_element("id", "city").send_keys("Lima")
print("form filled in; waiting for the person to press the button")
""")
SUBMITS = script("fill_and_submit.py", """
from selenium import webdriver
d = webdriver.Chrome()
d.find_element("id", "name").send_keys("Jane Doe")
d.find_element("css selector", "button[type='submit']").click()
""")
SENDS_MAIL = script("notify.py", """
import smtplib
s = smtplib.SMTP("smtp.example.org")
s.sendmail("a@example.org", ["b@example.org"], "hello")
""")
SAVES_DRAFT = script("draft.py", """
import win32com.client
mail = win32com.client.Dispatch("Outlook.Application").CreateItem(0)
mail.Subject = "Status"
mail.Save()
""")

CASES = [
    # --- rule 1: email needs explicit confirmation
    ("smtplib in a one-liner asks", bash('python -c "import smtplib; s.sendmail(a, b, c)"'), "ask"),
    ("Outlook .Send() asks", bash('python -c "mail.Send()"'), "ask"),
    ("PowerShell Send-MailMessage asks", decision("PowerShell", {"command": "Send-MailMessage -To a@example.org -Subject hi"}), "ask"),
    ("a script that sends mail asks", bash("python " + SENDS_MAIL), "ask"),
    ("a script that only saves a draft passes", bash("python " + SAVES_DRAFT), None),
    ("an MCP tool that sends asks", decision("mcp__gmail__send_message", {}), "ask"),
    ("an MCP tool that replies asks", decision("mcp__mail__reply", {}), "ask"),
    ("an MCP tool that creates a draft passes", decision("mcp__gmail__create_draft", {}), None),
    ("an MCP tool that searches mail passes", decision("mcp__gmail__search_threads", {}), None),
    # --- rule 2: the protected site is never automated
    ("curl to the protected site is denied", bash("curl https://www.example-portal.gov/login"), "deny"),
    ("requests to the protected site is denied", bash('python -c "import requests; requests.get(\'https://www.example-portal.gov\')"'), "deny"),
    ("WebFetch to the protected site is denied", decision("WebFetch", {"url": "https://www.example-portal.gov/x"}), "deny"),
    ("WebFetch to another site passes", decision("WebFetch", {"url": "https://example.org/docs"}), None),
    ("searching my notes for the domain passes", bash('grep -rn "www.example-portal.gov" notes/'), None),
    # --- rule 3: the final click is the person's
    ("clicking Submit in a command is denied", bash('python -c "d.find_element(By.XPATH, \'//button[text()=\\"Submit\\"]\').click()"'), "deny"),
    ("form.submit() in a command is denied", bash('python -c "form.submit()"'), "deny"),
    ("a Spanish 'Postular' button is denied", bash('python -c "d.find_element(By.LINK_TEXT, \'Postular\').click()"'), "deny"),
    ("a script that clicks submit asks", bash("python " + SUBMITS), "ask"),
    ("a script that fills the form and says NEVER click Submit passes", bash("python " + FILLS_ONLY), None),
    ("accepting a cookie banner passes", bash('python -c "d.find_element(By.ID, \'accept-cookies\').click()"'), None),
    # --- everything else is left alone, and a broken input never blocks
    ("git status passes", bash("git status"), None),
    ("running the tests passes", bash("python -m pytest -q"), None),
    ("an unknown tool passes", decision("Read", {"file_path": "/tmp/x"}), None),
    ("input that is not JSON does not block", decision("", {}, raw="not json"), None),
    ("empty input does not block", decision("", {}, raw=""), None),
]

if __name__ == "__main__":
    failed = [(name, got, want) for name, got, want in CASES if got != want]
    print("%d/%d cases OK" % (len(CASES) - len(failed), len(CASES)))
    for name, got, want in failed:
        print("FAIL: %s (got %r, expected %r)" % (name, got, want))
    sys.exit(1 if failed else 0)
