#!/usr/bin/env python3
"""Check the CI monitor's progress from a separate launchd job."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time


def notify(message):
    # This check must also work when the main monitor cannot import its modules.
    script = 'on run argv\ndisplay notification (item 1 of argv) with title "CI監視の稼働確認"\nend run'
    try:
        return subprocess.run(['/usr/bin/osascript', '-e', script, message],
                              capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def check(root, alert_after, now, announce):
    heartbeat = root/'watch-heartbeat'
    try:
        observed = heartbeat.stat().st_mtime_ns
    except FileNotFoundError:
        observed = None

    path = root/'watch-health.json'
    try:
        previous = json.loads(path.read_text())
    except FileNotFoundError:
        previous = None
    state = {'heartbeat': observed, 'since': now, 'alerted': False}
    if previous:
        if previous['heartbeat'] == observed and previous['since'] <= now:
            state['since'] = previous['since']
        state['alerted'] = previous['alerted']

    stalled = now - state['since'] >= alert_after
    if stalled and not state['alerted']:
        state['alerted'] = announce('監視の巡回が進んでいません。CI・デプロイなどの通知が遅れている可能性があります。')
    elif state['alerted'] and observed is not None and observed != previous['heartbeat']:
        if announce('監視の巡回が再開しました。'):
            state['alerted'] = False
        else:
            state = previous

    with tempfile.NamedTemporaryFile(mode='w', dir=root, delete=False) as temp:
        json.dump(state, temp)
    os.replace(temp.name, path)
    return {'stalled': stalled, 'alerted': state['alerted']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--stale-after', type=float, required=True)
    args = parser.parse_args()
    if args.stale_after <= 0:
        parser.error('--stale-after must be positive')
    # One-shot LaunchAgents need a clock shared across Python processes and paused during macOS sleep.
    clock = getattr(time, 'CLOCK_UPTIME_RAW', time.CLOCK_MONOTONIC)
    result = check(args.state_dir, args.stale_after, time.clock_gettime(clock), notify)
    if result['stalled']:
        print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
