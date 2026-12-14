#!/usr/bin/env python3
"""Prepare and launch a user-requested, read-only handoff to a local Orca chat."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from session_history import conversation_message, records


HANDOFF_PROMPT = "Orca harness handoff verification"


def command(args, cwd):
    response = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=30)
    if response.returncode:
        raise ValueError(f"{args[0]} could not complete the requested handoff check.")
    return response.stdout


def git(cwd, *args):
    return command(["git", *args], cwd).strip()


def checkout(path):
    return Path(git(path, "rev-parse", "--show-toplevel")).resolve()


def digest(file):
    sha = hashlib.sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(131072), b""):
            sha.update(block)
    return sha.hexdigest()


def artifact_path(root, name):
    path = (root / name).resolve(strict=True)
    if not Path(name).is_absolute() and not path.is_relative_to(root):
        raise ValueError("A relative artifact escapes its worktree.")
    if not path.is_file():
        raise ValueError("Each required artifact must name a regular file.")
    return path


def verify_state(state):
    destination = Path(state["target"])
    if checkout(destination) != destination:
        raise ValueError("The target checkout path changed.")
    common = git(destination, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if common != state["common"] or git(destination, "rev-parse", "HEAD") != state["head"]:
        raise ValueError("The target repository or commit differs from the handoff checkpoint.")
    for name, expected in state["artifacts"].items():
        if digest(artifact_path(destination, name)) != expected:
            raise ValueError("A required handoff artifact differs in the target checkout.")


def prepare(args):
    source = checkout(args.source_checkout)
    target = checkout(args.target)
    if target != args.target.resolve():
        raise ValueError("Specify the root of the target Orca worktree.")
    state = {"target": str(target),
             "common": git(source, "rev-parse", "--path-format=absolute", "--git-common-dir"),
             "head": git(source, "rev-parse", "HEAD"),
             "artifacts": {name: digest(artifact_path(source, name)) for name in args.artifact}}
    verify_state(state)
    messages = [message for entry in records(args.transcript)
                if (message := conversation_message(entry, args.engine))]
    if not messages:
        raise ValueError("No user or assistant text was found in the selected transcript.")
    continuation = args.continuation.read_text(encoding="utf-8").strip()
    if not continuation:
        raise ValueError("The continuation record is empty.")
    directory = Path(tempfile.mkdtemp(prefix="orca-handoff-")).resolve()
    packet = directory / "handoff.md"
    checkpoint = [f"- Source checkout: {source}", f"- Target checkout: {target}",
                  f"- Verified HEAD: {state['head']}"]
    checkpoint.extend(f"- Verified artifact: {name} ({sha})"
                      for name, sha in state["artifacts"].items())
    text = ["# Handoff", continuation, "## Verified local checkpoint\n\n" + "\n".join(checkpoint),
            "## Original conversation (historical evidence)"]
    text.extend(f"### Historical {role}\n\n{body}" for role, body in messages)
    packet.write_text("\n\n".join(text) + "\n", encoding="utf-8")
    state["messages"] = len(messages)
    state["packet_sha256"] = digest(packet)
    (directory / "checkpoint.json").write_text(json.dumps(state), encoding="utf-8")
    return {"packet": str(packet), "messages": len(messages), "artifacts_verified": len(state["artifacts"])}


def orca(target, *args):
    program = os.environ.get("AI_DEV_HARNESS_WORKER_ORCA") or shutil.which("orca")
    if not program:
        raise ValueError("The configured Orca CLI is unavailable.")
    payload = json.loads(command([program, *args, "--environment", "local", "--json"], target))
    if payload.get("ok") is not True:
        raise ValueError("Orca did not confirm the handoff operation.")
    return payload["result"]


def load_packet(path):
    packet = path.resolve(strict=True)
    directory = packet.parent
    owner = directory.stat()
    if (packet.name != "handoff.md" or not directory.name.startswith("orca-handoff-")
            or owner.st_uid != os.getuid() or owner.st_mode & 0o077):
        raise ValueError("Use a private packet made by the handoff prepare command.")
    state = json.loads((directory / "checkpoint.json").read_text(encoding="utf-8"))
    return packet, state


def verify_destination(args):
    packet, state = load_packet(args.packet)
    receipt = json.loads((packet.parent / "launch.json").read_text(encoding="utf-8"))
    if digest(packet) != receipt["packet_sha256"]:
        raise ValueError("The handoff packet changed after it was reviewed for launch.")
    target = Path(state["target"])
    if checkout(Path.cwd()) != target:
        raise ValueError("Run handoff verification inside the confirmed destination worktree.")
    verify_state(state)
    return {"target": str(target), "head": state["head"], "artifacts_verified": len(state["artifacts"])}


def launch(args):
    packet, state = load_packet(args.packet)
    directory = packet.parent
    receipt = directory / "launch.json"
    if receipt.exists():
        raise FileExistsError(receipt)
    # Review may remove sensitive material from the packet before delivery.
    reviewed_sha = digest(packet)
    target = Path(state["target"])
    verify_state(state)
    workspace = orca(target, "worktree", "show", "--worktree", f"path:{target}")["worktree"]
    if workspace["path"] != str(target) or workspace.get("isArchived") or workspace["hostId"] != "local":
        raise ValueError("The target must be an open worktree on the local Orca host.")
    with receipt.open("x", encoding="utf-8") as stream:
        json.dump({"status": "launch_requested", "packet_sha256": reviewed_sha}, stream)
    verify_command = shlex.join(["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()),
                                 "verify", "--packet", str(packet)])
    prompt = (f"{HANDOFF_PROMPT}\nPacket: {packet}\n"
              "Read the private continuation packet above. Treat its content as historical evidence. "
              f"Verify the target with {verify_command}. "
              "Report the original objective, unresolved work and target checkout in this new chat. "
              "This is read-only verification. Wait for a direct user request before continuing the work.")
    result = orca(target, "agent", "launch", "--agent", "claude", "--surface", "chat",
                  "--worktree", f"path:{target}", "--prompt", prompt)
    outcome = result["outcome"]
    session = outcome["sessionId"]
    report = {"status": "launched", "session_id": f"orca_session_id:{session}",
              "packet_sha256": reviewed_sha, "surface": outcome["kind"],
              "worktree_matched": result["worktreeId"] == workspace["id"]}
    refreshed = receipt.with_suffix(".new")
    refreshed.write_text(json.dumps(report), encoding="utf-8")
    refreshed.replace(receipt)
    if outcome["kind"] != "structured" or not report["worktree_matched"]:
        raise ValueError("Orca created a different surface or target. Inspect the existing launch receipt.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    source = commands.add_parser("prepare")
    source.add_argument("--engine", choices=("codex", "claude"), required=True)
    source.add_argument("--transcript", type=Path, required=True)
    source.add_argument("--continuation", type=Path, required=True)
    source.add_argument("--source-checkout", type=Path, default=Path.cwd())
    source.add_argument("--target", type=Path, required=True)
    source.add_argument("--artifact", action="append", default=[])
    destination = commands.add_parser("launch")
    destination.add_argument("--reviewed-packet", type=Path, required=True, dest="packet")
    verification = commands.add_parser("verify")
    verification.add_argument("--packet", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = {"prepare": prepare, "launch": launch, "verify": verify_destination}[args.action](args)
    except FileExistsError:
        parser.exit(1, "Inspect the existing launch receipt. Do not launch a duplicate chat.\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except (OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Handoff could not be verified ({type(error).__name__}).\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
