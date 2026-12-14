import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / 'claude/orca_worker.py'
POLICY = ROOT / 'hooks/claude/orca-worker-policy.py'


class OrcaWorkerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.cwd = self.root / 'checkout'
        self.cwd.mkdir()
        self.assigned = self.cwd / 'allowed.txt'
        self.assigned.write_text('before')
        self.scope = self.root / 'scope.json'
        self.scope.write_text(json.dumps({'cwd': str(self.cwd), 'write_paths': [str(self.assigned)]}))

    def check(self, tool, path):
        return subprocess.run(
            [sys.executable, str(POLICY), str(self.scope)],
            input=json.dumps({'hook_event_name': 'PreToolUse', 'cwd': str(self.cwd),
                              'tool_name': tool, 'tool_input': {'file_path': str(path)}}),
            text=True, capture_output=True,
        ).returncode

    def test_only_assigned_files_can_be_written_and_no_shell_is_available(self):
        self.assertEqual(self.check('Edit', self.assigned), 0)
        self.assertEqual(self.check('Write', self.cwd / 'other.txt'), 2)
        self.assertEqual(self.check('Bash', self.assigned), 2)
        self.assertEqual(self.check('mcp__anything__write', self.assigned), 2)

    def test_a_symlink_cannot_extend_the_scope(self):
        outside = self.root / 'outside.txt'
        outside.write_text('outside')
        self.assigned.unlink()
        self.assigned.symlink_to(outside)
        self.assertEqual(self.check('Read', self.assigned), 2)
        self.assertEqual(self.check('Edit', self.assigned), 2)

    def test_work_is_released_only_to_the_pane_confirmed_by_orca(self):
        spec = self.root / 'task.md'
        spec.write_text('Make a scoped change.')
        args = SimpleNamespace(worktree=str(self.cwd), edit=[self.assigned.name], spec_file=spec)
        start = runpy.run_path(str(LAUNCHER))['start']
        state = self.root / 'jobs'
        runtime = {
            'run-create': {'runId': 'run'},
            'task-create': {'taskId': 'task'},
            'dispatch': {},
            'dispatch-show': {'dispatch': {'id': 'dispatch', 'assignee_handle': 'other'}},
        }
        with patch.dict(start.__globals__, {
            'STATE': state, 'git_path': lambda *a: self.root,
            'target_worktree': lambda *a: (self.cwd, 'target'),
            'installed_program': lambda *_: '/usr/bin/true',
            'terminal': lambda *a: {'handle': a[1], 'worktreeId': 'target', 'paneKey': 'pane'},
            'orca': lambda *a: runtime[a[1]], 'close': lambda *_: True,
        }):
            with self.assertRaisesRegex(RuntimeError, 'assigned worker pane'):
                start(args)
            self.assertEqual(list(state.glob('*/launch.json')), [])
            runtime['dispatch-show']['dispatch']['assignee_handle'] = 'Scoped Claude worker'
            receipt = start(args)
        launch = Path(receipt['report']).with_name('launch.json')
        self.assertEqual(json.loads(launch.read_text())['dispatchId'], 'dispatch')
        self.assertEqual(json.loads(launch.read_text())['pane'], 'pane')

    def test_codex_review_uses_read_only_cli_with_only_supplied_evidence(self):
        review = runpy.run_path(str(LAUNCHER))['codex_review']
        for item, expected in (('agent_message', True), ('error', True), ('command_execution', False)):
            with self.subTest(item=item):
                state = self.root / item
                state.mkdir()
                (state / 'spec.md').write_text('Authorized example diff.')

                def run(command, **kwargs):
                    self.assertEqual(command[:4], ['codex', '-a', 'never', 'exec'])
                    self.assertIn('--ignore-user-config', command)
                    self.assertIn('read-only', command)
                    self.assertIn('shell_tool', command)
                    self.assertIn('web_search="disabled"', command)
                    self.assertEqual(kwargs['cwd'], state / 'review')
                    self.assertEqual(list(kwargs['cwd'].iterdir()), [])
                    self.assertIn('Authorized example diff.', kwargs['input'])
                    self.assertIn('# Codex Code Review', kwargs['input'])
                    output = Path(command[command.index('--output-last-message') + 1])
                    output.write_text('Review findings.')
                    reply = {'type': 'item.completed', 'item': {'type': item}}
                    return SimpleNamespace(returncode=0, stdout=json.dumps(reply))

                with patch.object(subprocess, 'run', side_effect=run):
                    success, body = review(state, 'codex')
                self.assertEqual(success, expected)
                self.assertIn('Review findings.' if expected else 'outside the review evidence', body)

    def test_review_sends_metadata_to_orca_and_keeps_the_evidence_in_its_private_packet(self):
        spec = self.root / 'review.md'
        spec.write_text('Evidence for the independent reviewer.')
        args = SimpleNamespace(action='review', spec_file=spec)
        start = runpy.run_path(str(LAUNCHER))['start']
        state = self.root / 'jobs'
        task_specs = []
        terminal_commands = {}
        runtime = {
            'run-create': {'runId': 'run'},
            'task-create': {'taskId': 'task'},
            'dispatch': {},
            'dispatch-show': {'dispatch': {'id': 'dispatch', 'assignee_handle': 'Read-only Codex review'}},
        }

        def orca(*command):
            self.assertNotIn('--from', command)
            if command[1] == 'task-create':
                task_specs.append(Path(command[command.index('--spec-file') + 1]).read_text())
            return runtime[command[1]]

        def terminal(cwd, title, command):
            terminal_commands[title] = command
            return {'handle': title, 'worktreeId': 'target', 'paneKey': 'pane'}

        with patch.dict(start.__globals__, {
            'STATE': state, 'git_path': lambda *_: self.cwd,
            'local_orca_worktree': lambda *_: {'id': 'target'},
            'installed_program': lambda name: '/test/' + name.lower(),
            'terminal': terminal, 'orca': orca, 'close': lambda *_: True,
        }):
            receipt = start(args)
        directory = Path(receipt['report']).parent
        scope = json.loads((directory / 'scope.json').read_text())
        self.assertEqual(scope['codex'], '/test/codex')
        self.assertEqual(scope['write_paths'], [])
        self.assertEqual(list(terminal_commands), ['Read-only Codex review'])
        self.assertIsNone(receipt['coordinator'])
        self.assertEqual((directory / 'spec.md').read_text(), spec.read_text())
        self.assertNotIn(spec.read_text(), task_specs[0])

    def test_review_notice_does_not_turn_reviewer_text_into_agent_mail(self):
        finish = runpy.run_path(str(LAUNCHER))['finish']
        launch = {'taskId': 'task', 'dispatchId': 'dispatch', 'coordinator': None}
        sent = []

        def orca(*args):
            sent.append(Path(args[args.index('--body-file') + 1]).read_text())

        with patch.dict(finish.__globals__, {'orca': orca}):
            finish(self.root, launch, True, 'Evidence-based finding.', notice='Review finished.')
        self.assertEqual(sent, ['Review finished.'])
        self.assertEqual((self.root / 'report.md').read_text(), 'Evidence-based finding.')
        self.assertTrue(json.loads((self.root / 'result.json').read_text())['reported_to_orca'])
