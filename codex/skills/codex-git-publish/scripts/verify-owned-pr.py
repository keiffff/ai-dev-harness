#!/usr/bin/env python3
"""Check the GitHub and worktree facts for a standing owned-PR update."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

PR_URL = re.compile(r"https://([a-zA-Z0-9][a-zA-Z0-9.-]*)/([\w.-]+/[\w.-]+)/pull/([1-9][0-9]*)", re.ASCII)
GH_READONLY = str(Path.home() / ".local/bin/gh-readonly")


class Ineligible(ValueError):
    pass


def read(command, label):
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise Ineligible(f"{label} failed (exit {result.returncode})")
    return result.stdout.rstrip("\n")


def github(host, endpoint, label):
    return json.loads(read([GH_READONLY, "api", "--hostname", host, endpoint], label))


def verify(pr_url, remote, account, *, track=False):
    match = PR_URL.fullmatch(pr_url)
    if not match or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]*", remote):
        raise Ineligible("Specify a GitHub PR URL and a named Git remote")
    host, repo, number = match.groups()
    if any(part in {".", ".."} for part in repo.split("/")):
        raise Ineligible("Invalid PR repository path")

    branch = read(["git", "symbolic-ref", "--quiet", "HEAD"], "Current branch check")
    push_urls = read(["git", "remote", "get-url", "--push", "--all", remote], "Push URL check")
    mirror = subprocess.run(
        ["git", "config", "--type=bool", "--get", f"remote.{remote}.mirror"],
        capture_output=True, text=True, check=False,
    )
    if mirror.returncode not in (0, 1) or (mirror.returncode == 0 and mirror.stdout.strip() != "false"):
        raise Ineligible("Push remote must use normal, non-mirror updates")

    viewer = github(host, "user", "Authenticated GitHub user check")
    if viewer["login"].casefold() != account.casefold() or viewer["type"] != "User":
        raise Ineligible("Authenticated GitHub user differs from the configured personal account")
    pr = github(host, f"repos/{repo}/pulls/{number}", "GitHub PR check")
    if pr["state"] != "open" or not viewer["id"] or pr["user"]["id"] != viewer["id"]:
        raise Ineligible("The target PR must be open and created by the authenticated user")
    head = pr["head"]
    head_repo = head["repo"]
    if branch != f'refs/heads/{head["ref"]}':
        raise Ineligible("Current branch differs from the PR head branch")
    branch = head["ref"]
    if branch == head_repo["default_branch"] or (
        head_repo["id"] == pr["base"]["repo"]["id"] and branch == pr["base"]["ref"]
    ):
        raise Ineligible("The PR head is a default or base branch")

    # Git expands pushInsteadOf and pushurl in get-url. Use one canonical
    # destination from the API and never print a mismatched URL.
    ssh_url = head_repo["ssh_url"]
    https_url = head_repo["clone_url"]
    if push_urls not in (ssh_url, https_url, https_url.removesuffix(".git")):
        raise Ineligible("The remote must have one push URL matching the PR head repository")

    head_branch = github(
        host, f'repos/{head_repo["full_name"]}/branches/{quote(branch, safe="")}', "GitHub head branch check",
    )
    if head_branch["name"] != branch or head_branch["protected"] is not False:
        raise Ineligible("Unable to confirm an unprotected PR head branch")
    if head_branch["commit"]["sha"] != head["sha"]:
        raise Ineligible("The PR head and branch tip differ")
    verified = {"pr": pr_url, "author": viewer["login"], "remote": remote, "branch": branch, "sha": head["sha"]}
    if track:
        try:
            from pr_body_followup import record_verified

            record_verified({**verified, "push_url": push_urls, "head_repo_id": head_repo["id"]}, viewer["id"])
        except (OSError, ValueError, KeyError, ImportError, subprocess.TimeoutExpired):
            print("Could not record PR body follow-up for this verified head.", file=sys.stderr)
    return verified


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr_url")
    parser.add_argument("remote")
    parser.add_argument("account", help="Personal GitHub login from the user's standing authorization")
    args = parser.parse_args()
    try:
        result = verify(args.pr_url, args.remote, args.account, track=True)
    except Ineligible as exc:
        parser.exit(1, f"{exc}\n")
    except (KeyError, TypeError, ValueError, OSError):
        parser.exit(1, "Unable to verify the GitHub PR or local Git state\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
