"""Notify members once per merged health removal, using trusted main only."""
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

raw = os.environ.pop("WEBRING_OWNER_OVERRIDES", "")
try:
    owners = json.loads(raw)
    if not isinstance(owners, dict) or not owners:
        raise ValueError
    for host, login in owners.items():
        if not re.fullmatch(r"[a-z0-9.-]+", host) or "." not in host:
            raise ValueError
        if not re.fullmatch(r"[a-zA-Z0-9](?:-?[a-zA-Z0-9])*", login) or len(login) > 39:
            raise ValueError
except (ValueError, TypeError):
    raise SystemExit("Missing or invalid owner overrides") from None

repo = os.environ["GITHUB_REPOSITORY"]
number = int(os.environ["PR"])


def api(path, *args):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{repo}/{path}", *args]))


def submitter(url):
    # Follow the first addition, ignoring later formatting and restoration commits.
    commits = subprocess.check_output(
        ["git", "log", "--reverse", "--format=%H", "-S", url, "--", "index.html"],
        text=True).splitlines()
    if not commits:
        return None
    authors = {p["user"]["login"] for p in api(f"commits/{commits[0]}/pulls")
               if p["merged_at"] and p["base"]["ref"] == "main"
               and p["user"]["type"] == "User" and p["user"]["login"] != repo.split("/")[0]}
    return next(iter(authors)) if len(authors) == 1 else None


def removed(text, prefix):
    return set(re.findall(r'^' + prefix + r'\s*// \[webring-health\] .*?"website"\s*:\s*"([^"]+)"',
                          text, re.MULTILINE))


pr = api(f"pulls/{number}")
if not (pr["merged_at"] and pr["user"]["login"] == "github-actions[bot]"
        and pr["head"]["ref"] == "webring-health/remove-failing"
        and pr["head"]["repo"]["full_name"] == repo and pr["base"]["ref"] == "main"):
    raise SystemExit("Expected a merged bot removal PR")

files = api(f"pulls/{number}/files")
patch = next(f["patch"] for f in files if f["filename"] == "index.html")
targets = removed(patch, r"\+") & removed(Path("index.html").read_text(), "")
seen = set()
page = 1
while True:
    comments = api(f"issues/{number}/comments?per_page=100&page={page}")
    seen.update(c["body"] for c in comments if c["user"]["login"] == "github-actions[bot]")
    if len(comments) < 100:
        break
    page += 1

for url in sorted(targets):
    row = next((r for r in pr["body"].splitlines()
                if r.startswith("| ❌ |") and f"]({url})" in r), None)
    if not row:
        continue
    login = owners.get(urlsplit(url).hostname) or submitter(url)
    if not login:
        print("Skipping unresolved contributor")
        continue
    marker = f"<!-- removal-notice:{url} -->"
    if any(marker in body for body in seen):
        continue
    widget = f"[widget](https://github.com/{repo}#widget-template)"
    if "no webring widget found" in row:
        reason = "appears to be missing the webring widget"
        action = f"Add the {widget} back and the daily checker will automatically open a PR to reinstate you!"
    else:
        reason = "failed the webring health check"
        action = f"Please check your site and the {widget}. The daily checker will open a PR to reinstate you once it passes again!"
    body = (f"Hey @{login}! 👋 Your site {reason}, so it’s been temporarily removed from the ring."
            f"\n\n{action}\n\n{marker}")
    if os.getenv("DRY_RUN"):
        print("Would notify one member")
    else:
        subprocess.run(["gh", "api", f"repos/{repo}/issues/{number}/comments", "--input", "-", "--silent"],
                       input=json.dumps({"body": body}), text=True, check=True)
