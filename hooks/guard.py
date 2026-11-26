# -*- coding: utf-8 -*-
"""PreToolUse hook for Claude Code. It enforces in code three rules that used to live only in prose:

  1. Email is never sent without my explicit confirmation       -> ASK
  2. Protected sites are never automated (a WAF bans my IP)     -> DENY
  3. The final Send / Apply / Submit click on a form is mine    -> DENY (ASK if it sits inside a script file)

It reads the hook JSON from stdin and answers with a permissionDecision. It looks at the command and
also at the contents of the .py/.js/.ps1 scripts that the command runs. If anything fails inside the
hook it does not block (exit 0, no decision): a broken guard must not leave the machine unusable.

Log of what it blocked or asked about: guard.log, next to this file.
"""
import datetime
import json
import os
import re
import sys

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "guard.log")

# ---------------------------------------------------------------- configuration
# Sites that must never be touched by a script. Mine is a government portal whose firewall blocks the
# whole IP after a few automated requests. Replace with your own.
PROTECTED_DOMAINS = ["www.example-portal.gov"]

# ---------------------------------------------------------------- rules
SENDS_EMAIL = re.compile(
    r"\.Send\s*\(\s*\)"                                   # Outlook COM: mail.Send()
    r"|\.send_message\s*\(|\.sendmail\s*\("               # smtplib
    r"|users\(\)\.messages\(\)\.send|messages\.send\b"    # Gmail API
    r"|Send-MailMessage", re.I)                           # PowerShell
MCP_SENDS = re.compile(r"(gmail|mail|outlook|correo).*(send|reply|forward)|(send|reply|forward).*(gmail|mail|outlook|correo)", re.I)

PROTECTED = re.compile("|".join(re.escape(d) for d in PROTECTED_DOMAINS), re.I)
AUTOMATES = re.compile(r"\b(curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)\b|requests\.|urlopen|httpx|aiohttp"
                       r"|webdriver|selenium|playwright|puppeteer|\.get\s*\(|chrome(\.exe)?\b|msedge|start\s+http", re.I)

# I work in Spanish and English, so the final-button words are in both.
SUBMIT_WORD = r"(enviar|env[ií]o|postul\w*|submit|finalizar|aplicar|apply\b|send application)"
SUBMIT_CLICK = re.compile(
    r"(click|send_keys\s*\(\s*Keys\.(ENTER|RETURN)).{0,160}" + SUBMIT_WORD +
    r"|" + SUBMIT_WORD + r".{0,160}(\.click\s*\(|click\(\))"
    r"|type\s*=\s*[\'\"]*submit[\'\"]*.{0,120}click"
    r"|\.submit\s*\(\s*\)", re.I)
# Lines that only NAME those words in order to forbid them (the assistant's own deny list) do not count.
IS_DENY_LIST = re.compile(r"FORBIDDEN|PROHIBID|deny list|lista negra|NUNCA|never|blacklist|re\.compile|#", re.I)

SCRIPT = re.compile(r"""(?:^|[\s"'=(])((?:[A-Za-z]:)?[^\s"'()<>|;&]+\.(?:py|js|mjs|ps1))""")


def log(decision, rule, detail):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s | %s | %s | %s\n" % (datetime.datetime.now().isoformat(timespec="seconds"),
                                              decision, rule, detail[:300].replace("\n", " ")))
    except Exception:
        pass


def answer(decision, rule, reason, detail=""):
    log(decision, rule, detail)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": "[guard.py / %s] %s" % (rule, reason)}}, ensure_ascii=False))
    sys.exit(0)


def only_names_it(line):
    """A comment or deny-list line that mentions the button but does not press it."""
    return bool(IS_DENY_LIST.search(line)) and ".click" not in line and ".submit(" not in line


def submit_click(text):
    """First line that looks like pressing a final submit button, or None."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if only_names_it(line):
            continue
        # Look one line up and one down, skipping lines that only name the button.
        window = " ".join(l for l in lines[max(0, i - 1): i + 2] if not only_names_it(l))
        if SUBMIT_CLICK.search(window):
            if re.search(r"cookie|aceptar|accept|permitir|allow", window, re.I) and not re.search(SUBMIT_WORD, line, re.I):
                continue
            return line.strip()
    return None


def check(text, origin, is_file):
    # 2. protected site: always denied
    if PROTECTED.search(text) and AUTOMATES.search(text):
        answer("deny", "protected-site",
               "This site is never automated: its firewall blocks my IP and locks me out of the portal. "
               "It is checked by hand.", origin)
    # 3. final submit button
    line = submit_click(text)
    if line:
        answer("ask" if is_file else "deny", "submit-button",
               "This looks like pressing Send/Apply/Submit (%s). That click is always mine: "
               "leave the form filled in and let me press it." % line[:120], origin)
    # 1. email
    m = SENDS_EMAIL.search(text)
    if m:
        answer("ask", "send-email",
               "This sends an email (%s). My rule: only with my explicit confirmation; "
               "the default is to leave a DRAFT." % m.group(0), origin)


def main():
    try:
        d = json.load(sys.stdin)
    except Exception:
        return
    tool = d.get("tool_name", "") or ""
    inp = d.get("tool_input", {}) or {}

    if tool.startswith("mcp__"):
        if MCP_SENDS.search(tool):
            answer("ask", "send-email",
                   "The tool %s sends an email. My rule: only with my explicit confirmation." % tool, tool)
        return

    if tool == "WebFetch":
        if PROTECTED.search(inp.get("url", "") or ""):
            answer("deny", "protected-site", "This site is not queried with tools: its firewall blocks my IP.",
                   inp.get("url", ""))
        return

    if tool in ("Bash", "PowerShell"):
        cmd = inp.get("command", "") or ""
        check(cmd, "command: " + cmd[:200], is_file=False)
        # scripts that the command runs: their contents are checked too
        if re.search(r"\b(python|py|node|powershell|pwsh)(\.exe)?\b|\.ps1\b", cmd, re.I):
            seen = set()
            for path in SCRIPT.findall(cmd):
                path = path.strip("\"'")
                for cand in (path, os.path.join(d.get("cwd", "") or "", path)):
                    cand = re.sub(r"^/([a-zA-Z])/", r"\1:/", cand)      # /c/x -> c:/x (Git Bash on Windows)
                    if cand in seen or not os.path.isfile(cand):
                        continue
                    seen.add(cand)
                    try:
                        if os.path.getsize(cand) > 2_000_000:
                            continue
                        with open(cand, encoding="utf-8", errors="replace") as f:
                            check(f.read(), "script: " + cand, is_file=True)
                    except Exception:
                        pass


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        pass
    sys.exit(0)
