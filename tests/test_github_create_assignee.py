import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / 'wrappers/bin/gh-user-approved.example'
URL = 'https://github.example/group/project/issues/12'


class GitHubCreateAssigneeTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(temp)
        tools = self.home / '.local/bin'
        tools.mkdir(parents=True)
        scripts = self.home / '.codex/skills/codex-git-publish/scripts'
        scripts.mkdir(parents=True)
        (scripts / 'create-assignee.py').symlink_to(ROOT / 'codex/skills/codex-git-publish/scripts/create-assignee.py')
        (tools / 'gh-readonly').symlink_to(ROOT / 'wrappers/bin/gh-readonly.example')
        self.config = self.home / '.codex/github-create-assignee.json'
        self.config.write_text(json.dumps({'host': 'github.example', 'account_id': 15}))
        self.log = self.home / 'commands.jsonl'
        gh = tools / 'gh'
        gh.write_text(f'#!{sys.executable}\n' + '''import json, os, sys
from pathlib import Path

args = sys.argv[1:]
with Path(os.environ['TEST_COMMANDS']).open('a') as stream:
    stream.write(json.dumps(args) + '\\n')
if args[:2] == ['repo', 'view']:
    if 'TEST_REPO_ERROR' in os.environ or '--repo' in args:
        raise SystemExit(4)
    print('https://github.example/group/project')
elif args[:1] == ['api'] and 'user' in args:
    print(json.dumps(dict(id=int(os.environ.get('TEST_USER', '15')), login='owner', type='User')))
elif args[1:2] == ['view']:
    print(json.dumps(dict(author=dict(login='owner'), assignees=[] if 'TEST_UNASSIGNED' in os.environ
                          else [dict(login='owner')])))
elif args[1:2] in (['create'], ['new']):
    resource = 'issues' if args[0] == 'issue' else 'pull'
    print(f'https://github.example/group/project/{resource}/12')
    if 'TEST_PARTIAL_CREATE' in os.environ:
        raise SystemExit(1)
''')
        gh.chmod(0o700)
        self.env = dict(os.environ, HOME=str(self.home), TEST_COMMANDS=str(self.log),
                        PATH=str(tools) + os.pathsep + os.environ['PATH'],
                        CODEX_CI_EVENTS_SCRIPT=str(self.home / 'no-ci.py'))

    def run_wrapper(self, *args, **environment):
        self.log.write_text('')
        result = subprocess.run([str(WRAPPER), '--confirm-user-requested', *args],
                                env=dict(self.env, **environment), text=True, capture_output=True)
        records = [json.loads(line) for line in self.log.read_text().splitlines()]
        return result, records

    def test_issue_and_pr_get_the_default_and_verify_it(self):
        for kind, verb in (('issue', 'create'), ('pr', 'create'), ('issue', 'new')):
            with self.subTest(kind=kind, verb=verb):
                args = ['--repo', 'group/project', '--title', 'Title', '--body', '--assignee']
                result, calls = self.run_wrapper(kind, verb, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls[2], [kind, verb, '--assignee', '@me', *args])
                self.assertEqual(calls[3], [kind, 'view', result.stdout.strip(), '--json', 'author,assignees'])

    def test_existing_self_assignment_is_verified_without_duplication(self):
        args = ['issue', 'create', '-a=@me', '-Rgroup/project']
        result, calls = self.run_wrapper(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[2], args)
        self.assertEqual(calls[0][:3], ['repo', 'view', 'group/project'])
        self.assertEqual(calls[-1][1], 'view')

    def test_other_assignees_explicit_opt_out_and_other_operations_pass_through(self):
        for args, expected in (
            (['issue', 'create', '-aother'], ['issue', 'create', '-aother']),
            (['pr', 'create', '--assignee=other'], ['pr', 'create', '--assignee=other']),
            (['issue', 'create', '--no-default-assignee', '--title', 'Title'], ['issue', 'create', '--title', 'Title']),
            (['issue', 'create', '--no-default-assignee'], ['issue', 'create']),
            (['issue', 'edit', '12', '--title', 'Title'], ['issue', 'edit', '12', '--title', 'Title']),
            (['api', 'graphql', '-f', 'query=contents'], ['api', 'graphql', '-f', 'query=contents']),
            (['pr', 'create', '--repo', 'another.example/group/project'], ['pr', 'create', '--repo', 'another.example/group/project']),
        ):
            with self.subTest(args=args):
                result, calls = self.run_wrapper(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, [expected])

    def test_different_viewer_and_no_local_opt_in_preserve_original_command(self):
        args = ['issue', 'create', '--title', 'Title']
        result, calls = self.run_wrapper(*args, TEST_USER='19')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1], args)
        self.config.unlink()
        result, calls = self.run_wrapper(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [args])

    def test_verification_failure_returns_existing_url_and_does_not_repeat_creation(self):
        result, calls = self.run_wrapper('issue', 'create', TEST_UNASSIGNED='1')
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout.strip(), URL)
        self.assertEqual(sum(call[:2] == ['issue', 'create'] for call in calls), 1)
        self.assertIn('Do not create it again', result.stderr)

    def test_partial_creation_preserves_exit_code_and_url(self):
        result, calls = self.run_wrapper('issue', 'create', TEST_PARTIAL_CREATE='1')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.strip(), URL)
        self.assertEqual(calls[-1][:2], ['issue', 'create'])

    def test_failed_repository_lookup_is_reported_before_creation(self):
        result, calls = self.run_wrapper('issue', 'create', TEST_REPO_ERROR='1')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(len(calls), 1)
        self.assertIn('creation was not attempted', result.stderr)


if __name__ == '__main__':
    unittest.main()
