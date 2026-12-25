import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FOLLOWUP = load('followup', 'codex/skills/codex-git-publish/scripts/pr_body_followup.py')
WRITER = load('writer', 'codex/skills/claude-writing/scripts/compose_from_sources.py')


class FollowupTests(unittest.TestCase):
    url = 'https://github.example/example/project/pull/3'
    head = 'b' * 40
    args = ['--no-follow-tags', '--recurse-submodules=no', 'origin', 'HEAD:refs/heads/topic']

    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.config = self.root / 'config.json'
        self.config.write_text(json.dumps({'host': 'github.example', 'account_id': 15}))
        self.enterContext(patch.object(FOLLOWUP, 'CONFIG', self.config))
        self.enterContext(patch.object(FOLLOWUP.tempfile, 'gettempdir', return_value=str(self.root)))
        self.enterContext(patch.dict(os.environ, CODEX_THREAD_ID='task', CODEX_SOURCE_LEDGER_DIR=str(self.root / 'ledger')))
        self.enterContext(patch.object(FOLLOWUP, 'source_records', return_value=[{'seq': 3, 'text': 'Update the PR.'}]))
        self.verified = {
            'pr': self.url, 'author': 'person', 'remote': 'origin', 'branch': 'topic', 'sha': 'a' * 40,
            'push_url': 'git@github.example:example/project.git', 'head_repo_id': 12,
        }
        self.directory = FOLLOWUP.entry('task', self.url)
        self.pending = {**self.verified, 'owner_id': 15, 'source': 3, 'head': self.head}

    def stop(self, session='task', active=False):
        output = io.StringIO()
        with redirect_stdout(output):
            FOLLOWUP.stop({'hook_event_name': 'Stop', 'session_id': session, 'stop_hook_active': active})
        return json.loads(output.getvalue()) if output.getvalue() else None

    def track(self):
        with patch.object(FOLLOWUP, 'checkout', return_value='/checkout'):
            FOLLOWUP.record_verified(self.verified, owner_id=15)

    def push(self, status, flag, args=None):
        args = self.args if args is None else args
        home = self.root / 'home'
        tools = self.root / 'bin'
        (home / '.codex/hooks').mkdir(parents=True, exist_ok=True)
        tools.mkdir(exist_ok=True)
        scripts = home / '.codex/skills/codex-git-publish/scripts'
        scripts.mkdir(parents=True, exist_ok=True)
        script = scripts / 'pr_body_followup.py'
        if not script.exists():
            script.symlink_to(FOLLOWUP.__file__)
            (home / '.codex/hooks/source_ledger.py').symlink_to(ROOT / 'hooks/codex/source_ledger.py')
            ledger = load('fixture_ledger', 'hooks/codex/source_ledger.py')
            for index in range(3):
                ledger.append_prompt('task', f'Request {index}.')
        (home / '.codex/pr-body-followup.json').write_bytes(self.config.read_bytes())
        commands = {
            ('git', 'rev-parse', '--show-toplevel'): '/checkout',
            ('git', 'remote', 'get-url', '--push', '--all', 'origin'): self.verified['push_url'],
            ('git', 'symbolic-ref', '--quiet', 'HEAD'): 'refs/heads/topic',
            ('git', 'rev-parse', 'HEAD'): self.head,
        }
        fake = tools / 'git'
        porcelain = flag + '\tHEAD:refs/heads/topic\taaaaaaa..bbbbbbb'
        fake.write_text(f'''#!{sys.executable}
import sys
args = tuple(sys.argv[1:])
if args[0] == 'push':
    print(repr(args))
    print({porcelain!r})
    sys.exit({status})
print({commands!r}[('git', *args)])
''')
        fake.chmod(0o700)
        result = subprocess.run([str(ROOT / 'wrappers/bin/git-user-approved.example'), 'push',
                                 '--confirm-user-requested', *args], capture_output=True, text=True,
                                env=dict(os.environ, HOME=str(home), TMPDIR=str(self.root),
                                         PATH=str(tools) + os.pathsep + os.environ['PATH']))
        self.assertEqual(result.returncode, status, result.stderr)
        expected = ['push', '--porcelain', *args] if args == self.args else ['push', *args]
        self.assertEqual(result.stdout.splitlines()[0], repr(tuple(expected)), result.stderr)

    def test_only_real_approved_push_arms_stop_and_unrelated_turns_pass(self):
        self.track()
        self.push(1, '!')
        self.push(0, '=')
        self.push(0, ' ', ['origin', 'main'])
        self.assertIsNone(self.stop())
        self.push(0, ' ')
        self.assertIsNone(self.stop(session='other-thread'))
        with patch.object(FOLLOWUP, 'source_sequence', return_value=4):
            self.assertIsNone(self.stop())
        self.assertEqual(self.stop()['decision'], 'block')
        self.assertIn('incomplete', self.stop(active=True)['systemMessage'])
        self.assertIsNone(self.stop(active=True))

    def test_record_is_only_for_the_configured_account(self):
        FOLLOWUP.record_verified(self.verified, owner_id=16)
        self.assertFalse(self.directory.exists())

    def test_skip_requires_a_quote_from_the_original_request(self):
        FOLLOWUP.save(self.directory / 'pending.json', self.pending)
        args = ['followup', 'skip', self.url, 'Keep the PR body unchanged.']
        with patch.object(sys, 'argv', args):
            with self.assertRaisesRegex(FOLLOWUP.FollowupError, 'verbatim'):
                FOLLOWUP.main()
            with patch.object(FOLLOWUP, 'source_records', return_value=[{'seq': 3, 'text': args[-1]}]):
                FOLLOWUP.main()
        self.assertIsNone(self.stop())

    def prepare_review(self, new_body):
        FOLLOWUP.save(self.directory / 'pending.json', self.pending)
        response = io.StringIO()
        with (patch.object(FOLLOWUP, 'current_pr', return_value={'base': {'sha': 'base'}, 'body': 'Previously published\n'}),
              patch.object(FOLLOWUP, 'command', return_value='diff --git a/example.txt b/example.txt\n'),
              redirect_stdout(response)):
            FOLLOWUP.prepare(self.directory, self.pending)
        paths = json.loads(response.getvalue())
        work = Path(paths['writer_work_dir'])
        stub = self.root / 'writer-stub'
        body = json.dumps({'status': 'ready', 'body': new_body, 'delivery_notes': ''})
        stub.write_text(f'#!{sys.executable}\nprint({body!r})\n')
        stub.chmod(0o700)
        request = self.root / 'request.txt'
        request.write_text('Fix the report and publish it to the existing PR.')
        with patch.dict(os.environ, CLAUDE_STRATEGIC_REVIEW_WRAPPER=str(stub)):
            WRITER.run(request, Path(paths['final_diff']), work / 'body.md', work,
                       draft_file=Path(paths['existing_body']), medium='pr_body', sync_pr_body=True)
        return work

    def test_stale_body_cannot_finish_until_authored_result_is_read_back(self):
        body = 'Updated summary\n'
        work = self.prepare_review(body)
        output = io.StringIO()
        with patch.object(FOLLOWUP, 'current_pr', return_value={'base': {'sha': 'base'}, 'body': 'Previously published\n'}):
            with redirect_stdout(output):
                FOLLOWUP.verify_body(self.directory, self.pending, work, before_write=True)
            self.assertTrue(json.loads(output.getvalue())['needs_edit'])
            with self.assertRaisesRegex(FOLLOWUP.FollowupError, 'does not show the reviewed body'):
                FOLLOWUP.verify_body(self.directory, self.pending, work)
        self.assertFalse((self.directory / 'completed.json').exists())
        self.assertEqual(self.stop()['decision'], 'block')
        with (patch.object(FOLLOWUP, 'current_pr', return_value={'base': {'sha': 'base'}, 'body': body}),
              redirect_stdout(io.StringIO())):
            FOLLOWUP.verify_body(self.directory, self.pending, work)
        self.assertIsNone(self.stop(active=True))

    def test_unchanged_body_finishes_without_edit_and_concurrent_body_is_preserved(self):
        body = 'Previously published\n'
        work = self.prepare_review(body)
        with patch.object(FOLLOWUP, 'current_pr', return_value={'base': {'sha': 'base'}, 'body': 'Concurrent edit'}):
            with self.assertRaisesRegex(FOLLOWUP.FollowupError, 'changed during review'):
                FOLLOWUP.verify_body(self.directory, self.pending, work, before_write=True)
        output = io.StringIO()
        with (patch.object(FOLLOWUP, 'current_pr', return_value={'base': {'sha': 'base'}, 'body': body}),
              redirect_stdout(output)):
            FOLLOWUP.verify_body(self.directory, self.pending, work, before_write=True)
        self.assertFalse(json.loads(output.getvalue())['needs_edit'])
        with (patch.object(FOLLOWUP, 'current_pr', return_value={'base': {'sha': 'base'}, 'body': body}),
              redirect_stdout(io.StringIO())):
            FOLLOWUP.verify_body(self.directory, self.pending, work)
        self.assertIsNone(self.stop())


if __name__ == '__main__':
    unittest.main()
