"""Poll locally configured desktop notification sources from the existing monitor."""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys


def schema(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS desktop_cursors (
            source TEXT PRIMARY KEY, cursor TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS desktop_deliveries (
            source TEXT, event TEXT, message TEXT NOT NULL, url TEXT,
            status TEXT NOT NULL DEFAULT 'pending', PRIMARY KEY(source,event));
    ''')
    columns = db.execute('PRAGMA table_info(desktop_deliveries)')
    if not any(column[1] == 'url' for column in columns):
        try:
            db.execute('ALTER TABLE desktop_deliveries ADD COLUMN url TEXT')
        except sqlite3.OperationalError:
            if not any(column[1] == 'url' for column in db.execute('PRAGMA table_info(desktop_deliveries)')):
                raise


def collect(ci, root, name, script, timeout):
    with ci.database(root) as db:
        prior = db.execute('SELECT cursor FROM desktop_cursors WHERE source=?', (name,)).fetchone()
    result = subprocess.run([sys.executable, '-B', str(script)],
                            input=prior['cursor'] if prior else 'null',
                            capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        if result.returncode == os.EX_NOPERM:
            raise PermissionError('既存の接続設定またはログインキーチェーンを確認してください。')
        raise ValueError('通知元のデータを読み取れませんでした。')
    response = json.loads(result.stdout)
    cursor, events = response['cursor'], response['events']
    if not isinstance(cursor, dict) or not isinstance(events, list):
        raise ValueError('Invalid desktop source response')
    rows = []
    for event in events:
        key, message = event['id'], event['message']
        if not isinstance(key, str) or not isinstance(message, str) or not key or not message:
            raise ValueError('Invalid desktop event')
        rows.append((name, key, message, ci.notification_url(event.get('url'))))
    with ci.database(root) as db:
        db.executemany('INSERT OR IGNORE INTO desktop_deliveries(source,event,message,url) VALUES (?,?,?,?)', rows)
        db.execute('INSERT OR REPLACE INTO desktop_cursors VALUES (?,?)', (name, json.dumps(cursor)))


def deliver(ci, root, name, title):
    with ci.database(root) as db:
        pending = db.execute('SELECT event,message,url FROM desktop_deliveries WHERE source=? AND status="pending"',
                             (name,)).fetchall()
    for row in pending:
        key = (name, row['event'])
        with ci.database(root) as db:
            claimed = db.execute('UPDATE desktop_deliveries SET status="dispatching" '
                                 'WHERE source=? AND event=? AND status="pending"', key).rowcount
        if claimed:
            options = {'url': row['url']} if row['url'] else {}
            status = 'notified' if ci.notify(row['message'], title=title, **options) else 'failed'
            with ci.database(root) as db:
                db.execute('UPDATE desktop_deliveries SET status=?,message="",url=NULL WHERE source=? AND event=?',
                           (status, *key))


def cycle(ci, root, paused, timeout, alert_after):
    try:
        config = json.loads((root/'desktop-sources.json').read_text())
        sources = [(name, Path(entry['script']), entry['title']) for name, entry in config.items()]
        if any(not script.is_absolute() or not isinstance(title, str) or not title for _, script, title in sources):
            raise ValueError('Invalid desktop source configuration')
    except FileNotFoundError:
        return
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        print('Desktop notification source configuration could not be read.', file=sys.stderr)
        return
    for name, script, title in sources:
        key = f'desktop-source:{name}'
        try:
            if name not in paused:
                collect(ci, root, name, script, timeout)
                ci.recovered(root, key, announce=False)
        except PermissionError:
            paused.add(name)
            ci.report_problem(root, key, '既存の接続設定またはログインキーチェーンを確認してください。', 1, title=title)
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired, sqlite3.Error):
            ci.report_problem(root, key, '通知元のデータを読み取れませんでした。', alert_after, title=title)
        deliver(ci, root, name, title)
