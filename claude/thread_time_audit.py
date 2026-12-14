#!/usr/bin/env python3
"""Normalize timestamps from explicitly selected Claude conversation transcripts."""
from __future__ import annotations

import argparse
from datetime import datetime
from functools import lru_cache
import json
from pathlib import Path
import runpy
import subprocess
from zoneinfo import ZoneInfo

from session_history import conversation_message, records


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@lru_cache
def project_name(cwd):
    if not cwd or not Path(cwd).is_dir():
        return "-"
    result = subprocess.run(
        ["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True, text=True,
    )
    common = Path(result.stdout.strip())
    return common.parent.name if result.returncode == 0 and common.name == ".git" else "-"


def turns(entries, name):
    active = None
    for entry in entries:
        message = conversation_message(entry, "claude")
        stamp = entry.get("timestamp")
        if not message or not stamp:
            continue
        role, _ = message
        if role == "user":
            if active:
                yield active
            cwd = entry.get("cwd")
            active = {"thread": name, "project": project_name(cwd),
                      "startedAt": stamp, "completedAt": None, "completionStatus": "未確認"}
        elif (active and entry["message"].get("stop_reason") == "end_turn"
              and timestamp(stamp) >= timestamp(active["startedAt"])):
            active["completedAt"] = stamp
            active.pop("completionStatus", None)
    if active:
        yield active


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcripts", nargs="+", type=Path)
    parser.add_argument("--date", help="Report a single workday, using the shared audit boundary.")
    parser.add_argument("--start", help="Start date or time in the reporting timezone.")
    parser.add_argument("--end", help="End date or time in the reporting timezone.")
    parser.add_argument("--timezone", default="Asia/Tokyo")
    parser.add_argument("--day-boundary-hour", type=float, default=8.0)
    parser.add_argument("--format", choices=("json", "markdown", "html"), default="json")
    parser.add_argument("--title", help="Verified human title when one transcript is selected.")
    parser.add_argument("--project", help="Verified project name for the selected transcripts.")
    args = parser.parse_args()
    if args.title and len(args.transcripts) != 1:
        parser.error("--title requires one transcript")
    if (args.date and (args.start or args.end)) or bool(args.start) != bool(args.end):
        parser.error("use either --date or both --start and --end")
    try:
        zone = ZoneInfo(args.timezone)
        renderer = runpy.run_path(str(
            Path(__file__).resolve().parents[1] /
            "codex/skills/codex-thread-time-audit/scripts/extract_codex_thread_times.py"
        ))
        start_label, end_label = args.date or args.start, args.date or args.end
        if start_label:
            parse_date = renderer["parse_date"]
            start = parse_date(start_label, zone, day_boundary_hour=args.day_boundary_hour)
            end = parse_date(end_label, zone, end=True, day_boundary_hour=args.day_boundary_hour)
        rows = []
        for path in args.transcripts:
            for row in turns(records(path), args.title or path.stem):
                if start_label and not start <= timestamp(row["startedAt"]) < end:
                    continue
                if args.project:
                    row["project"] = args.project
                rows.append(row)
        rows.sort(key=lambda row: row["startedAt"])
        if args.format == "json":
            output = json.dumps(rows, ensure_ascii=False)
        else:
            for row in rows:
                row["startedAt"] = timestamp(row["startedAt"]).timestamp()
                if row["completedAt"]:
                    row["completedAt"] = timestamp(row["completedAt"]).timestamp()
            stats = {"rows": len(rows)}
            if args.format == "markdown":
                output = renderer["render_markdown"](rows, zone, stats, args.day_boundary_hour)
            else:
                output = renderer["render_html"](rows, zone, stats, start_label or "selected",
                                                  end_label or "selected", 15, args.day_boundary_hour,
                                                  agent="Claude")
        print(output)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"Transcript could not be read or normalized ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
