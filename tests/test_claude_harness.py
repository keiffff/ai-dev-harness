import argparse
import importlib.util
import io
import json
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('claude_harness_setup', ROOT / 'claude/setup.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class ClaudeHarnessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.profile = self.root / 'profile'
        self.path = self.profile / 'settings.json'
        self.profile.mkdir()

    def test_apply_restore_preserves_unrelated_settings_and_previous_skill_link(self):
        prior = self.root / 'old'
        (prior / 'skills/writing').mkdir(parents=True)
        (self.profile / 'skills').mkdir()
        writing = self.profile / 'skills/writing'
        writing.symlink_to(prior / 'skills/writing')
        previous = {'permissions': {'defaultMode': 'acceptEdits'},
                    'hooks': {'PermissionRequest': [{'hooks': [{'command': 'existing-reviewer'}]}]}}
        setup.atomic_json(self.path, previous)
        self.assertRaises(ValueError, setup.plan, self.profile, None, [])
        changes = setup.plan(self.profile, prior, [])
        setup.update(self.profile, changes)
        effective = setup.read_settings(self.path)
        self.assertTrue(effective['sandbox']['failIfUnavailable'])
        self.assertEqual(effective['hooks']['PermissionRequest'], previous['hooks']['PermissionRequest'])
        self.assertEqual(writing.resolve(), ROOT / 'claude/skills/writing')
        self.assertEqual(setup.plan(self.profile, prior, [])['settings'], [])
        self.assertEqual(setup.plan(self.profile, prior, [])['links'], [])
        effective['unrelated'] = True
        setup.atomic_json(self.path, effective)
        setup.update(self.profile, changes, restoring=True)
        self.assertEqual(setup.read_settings(self.path), dict(previous, unrelated=True))
        self.assertEqual(writing.resolve(), (prior / 'skills/writing').resolve())
        self.assertFalse((self.profile / 'agents/harness-reader.md').exists())

    def test_recovery_handles_partial_install_and_conflicting_new_changes(self):
        changes = setup.plan(self.profile, None, [])
        setup.update(self.profile, {**changes, 'links': []})
        content = setup.read_settings(self.path)
        content['sandbox']['failIfUnavailable'] = False
        setup.atomic_json(self.path, content)
        with self.assertRaisesRegex(ValueError, 'failIfUnavailable'):
            setup.update(self.profile, changes, restoring=True, recover=True)
        content['sandbox']['failIfUnavailable'] = True
        setup.atomic_json(self.path, content)
        setup.update(self.profile, changes, restoring=True, recover=True)
        self.assertFalse(self.path.exists())

    def call_policy(self, name='Bash', command='', **extra):
        return subprocess.run([sys.executable, '-B', str(ROOT / 'hooks/claude/tool-policy.py')],
                              input=json.dumps({'tool_name': name, 'tool_input': {'command': command}, **extra}),
                              capture_output=True, text=True).returncode

    def test_parent_reads_and_child_publication_limits_use_actual_hook_payload(self):
        self.assertEqual(self.call_policy(command='git status --short'), 0)
        self.assertEqual(self.call_policy(command='git add local.txt'), 2)
        self.assertEqual(self.call_policy(command='gh pr view 12'), 2)
        approved = str(Path.home() / '.local/bin/gh-user-approved')
        self.assertEqual(self.call_policy(command=f'{approved} --confirm-user-requested pr edit 12'), 0)
        self.assertEqual(self.call_policy(command=f'{approved} --confirm-user-requested pr edit 12',
                                          agent_id='native-child'), 2)
        self.assertEqual(self.call_policy(name='mcp__test__upload', agent_id='native-child'), 2)
        self.assertEqual(self.call_policy(name='mcp__test__list'), 0)
        self.assertEqual(self.call_policy(command='orca agent show session'), 0)
        self.assertEqual(self.call_policy(command='orca agent send session message'), 2)
        self.assertEqual(self.call_policy(command='orca orchestration worker-start --agent claude'), 2)
        self.assertEqual(self.call_policy(name='Edit', agent_id='native-child'), 2)
        self.assertEqual(self.call_policy(name='Read', agent_id='native-child'), 0)

    def test_missing_shared_policy_blocks_the_tool_instead_of_falling_through(self):
        hook = self.root / 'hooks/claude/tool-policy.py'
        hook.parent.mkdir(parents=True)
        hook.write_bytes((ROOT / 'hooks/claude/tool-policy.py').read_bytes())
        response = subprocess.run([sys.executable, '-B', str(hook)], text=True, capture_output=True,
                                  input=json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'git status'}}))
        self.assertEqual(response.returncode, 2)
        self.assertIn('harness tool policy failed', response.stderr)

    def test_reader_definition_only_exposes_file_reading(self):
        definition = (ROOT / 'claude/agents/harness-reader.md').read_text()
        self.assertIn('\ntools: Read, Glob, Grep\n', definition.split('---')[1])

    def test_codex_review_uses_the_launcher_prefix_printed_at_session_start(self):
        with patch.object(setup.shutil, 'which', side_effect=lambda name: f'/usr/local/bin/{name}'):
            changes = setup.settings_plan({}, self.profile, [])
        fields = {tuple(item['keys']): item['after']['value'] for item in changes}
        commands = fields[('sandbox', 'excludedCommands')]
        review = next(command for command in commands if command.endswith(' review *'))
        context = runpy.run_path(str(ROOT / 'hooks/claude/harness-context.py'))
        self.assertIn(review[:-2] + ' --spec-file <temporary-markdown>', context['authority_context']())
        self.assertIn(f'Bash({review})', fields[('permissions', 'allow')])

    def test_devtools_requires_current_user_grant_and_ignores_tool_results(self):
        policy = runpy.run_path(str(ROOT / 'hooks/claude/tool-policy.py'))
        path = self.root / '.claude/projects/example/record.jsonl'
        path.parent.mkdir(parents=True)
        request = {'transcript_path': str(path), 'session_id': 'record'}
        permission = 'Use isolated Chrome DevTools.\nbrowser-control: allow'

        def user(content, **flags):
            return {'type': 'user', 'message': {'role': 'user', 'content': content}, **flags}

        def allowed(*entries):
            path.write_text(''.join(json.dumps(entry) + '\n' for entry in entries))
            with patch.object(Path, 'home', return_value=self.root):
                return policy['devtools_requested'](request)

        result = user([{'type': 'tool_result', 'content': permission}])
        self.assertFalse(allowed(user('Inspect this in Orca.'), result, user(permission, isMeta=True)))
        self.assertTrue(allowed(user(permission), result))
        self.assertFalse(allowed(user(permission), user('Continue without using Chrome.')))
        self.assertFalse(allowed(user('Example: browser-control: allow')))
        self.assertEqual(self.call_policy(name='mcp__chrome-devtools__emulate'), 2)

    def test_orca_login_checks_page_before_reading_and_sends_fields_over_stdin(self):
        spec = importlib.util.spec_from_file_location('orca_login', ROOT / 'claude/orca_login.py')
        login = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(login)
        url = 'https://example.test/login'
        config = {'profile': 'isolated-profile', 'login_path': '/login',
                  'controls': {'login_id': 'User', 'password': 'Password', 'submit': 'Sign in'}}
        tab = {'browserPageId': 'page', 'profileId': 'other-profile', 'url': url,
               'worktreeId': 'repo::' + str(self.root)}
        snapshot = {'url': url, 'refs': {
            'e1': {'role': 'textbox', 'name': 'User'}, 'e2': {'role': 'textbox', 'name': 'Password'},
            'e3': {'role': 'button', 'name': 'Sign in'},
        }}
        with patch.object(login, 'orca', side_effect=[{'tab': tab}]), patch.object(login, 'credential') as read:
            with self.assertRaises(login.LoginError):
                login.login(self.root, config, 'page', 'test', url)
            read.assert_not_called()
        tab['profileId'] = config['profile']
        with (patch.object(login, 'orca', side_effect=[{'tab': tab}, snapshot, {}, {}, {}]) as orca,
              patch.object(login, 'credential', return_value={'loginId': 'synthetic', 'password': 'sample'})):
            login.login(self.root, config, 'page', 'test', url)
            actions = orca.call_args_list[2:]
            self.assertEqual([call.kwargs.get('value') for call in actions], ['synthetic', 'sample', None])
            for call in actions:
                self.assertEqual(call.args[-2:], ('--expect-url', url))
                self.assertNotIn('sample', call.args)
                self.assertNotIn('synthetic', call.args)

    def test_handoff_initial_turn_disallows_edit_and_allows_direct_followup(self):
        policy = runpy.run_path(str(ROOT / 'hooks/claude/tool-policy.py'))
        project = self.root / '.claude/projects/example'
        project.mkdir(parents=True)
        path = project / 'handoff.jsonl'
        packet = self.root / 'orca-handoff-test/handoff.md'
        incoming = {'type': 'user', 'message': {'role': 'user', 'content': [
            {'type': 'text', 'text': f"{policy['HANDOFF_HEADER']}\nPacket: {packet}\nVerify the local packet."},
        ]}}
        result = {'type': 'user', 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'content': 'x' * 20000},
        ]}}
        launch = {'session_id': 'handoff', 'transcript_path': str(path), 'tool_input': {}}
        with patch.object(Path, 'home', return_value=self.root), patch.object(
            sys, 'stdin', io.StringIO(json.dumps(dict(launch, tool_name='Edit')))
        ):
            path.write_text('\n'.join(map(json.dumps, (incoming, result))))
            with self.assertRaises(SystemExit) as stopped:
                policy['main']()
            self.assertEqual(stopped.exception.code, 2)
        expected = shlex.join(['/usr/bin/python3', '-I', '-B', str(ROOT / 'claude/orca_handoff.py'),
                               'verify', '--packet', str(packet)])
        for command, allowed in ((expected, True), (expected + ' && git status', False)):
            event = dict(launch, tool_name='Bash', tool_input={'command': command})
            with patch.object(Path, 'home', return_value=self.root), patch.object(
                sys, 'stdin', io.StringIO(json.dumps(event))
            ):
                if allowed:
                    policy['main']()
                else:
                    with self.assertRaises(SystemExit):
                        policy['main']()
        followup = {'type': 'user', 'message': {'role': 'user', 'content': 'Continue this local task.'}}
        with path.open('a') as stream:
            stream.write('\n' + json.dumps(followup))
        with patch.object(Path, 'home', return_value=self.root):
            self.assertEqual(policy['latest_user_prompt'](launch), 'Continue this local task.')

    def test_handoff_preserves_messages_verifies_artifacts_and_launches_once(self):
        spec = importlib.util.spec_from_file_location('orca_handoff', ROOT / 'claude/orca_handoff.py')
        handoff = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(handoff)
        source = self.root.resolve() / 'source'
        target = self.root.resolve() / 'target'
        directory = self.root.resolve() / 'orca-handoff-test'
        for path in (source, target, directory):
            path.mkdir(mode=0o700)
        (source / 'required.md').write_text('original')
        (target / 'required.md').write_text('different')
        transcript = self.root / 'source.jsonl'
        transcript.write_text('\n'.join(map(json.dumps, (
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                                                 'content': [{'type': 'input_text', 'text': 'Original request'}]}},
            {'type': 'response_item', 'payload': {'type': 'function_call_output', 'output': 'tool output'}},
        ))))
        continuation = self.root / 'continuation.md'
        continuation.write_text('A pending task')
        args = argparse.Namespace(engine='codex', transcript=transcript, continuation=continuation,
                                  source_checkout=source, target=target, artifact=['required.md'])
        def git(cwd, *cmd):
            return str(cwd) if cmd[-1] == '--show-toplevel' else cmd[-1]

        with patch.object(handoff, 'git', side_effect=git):
            with self.assertRaisesRegex(ValueError, 'required handoff artifact'):
                handoff.prepare(args)
            (target / 'required.md').write_text('original')
            with patch.object(handoff.tempfile, 'mkdtemp', return_value=str(directory)):
                prepared = handoff.prepare(args)
            packet = Path(prepared['packet'])
            self.assertIn('Original request', packet.read_text())
            self.assertNotIn('tool output', packet.read_text())
            workspace = {'worktree': {'path': str(target), 'hostId': 'local', 'id': 'workspace'}}
            launched = {'worktreeId': 'workspace', 'outcome': {'sessionId': 'sample', 'kind': 'structured'}}
            with patch.object(handoff, 'orca', side_effect=[workspace, launched]) as runtime:
                report = handoff.launch(argparse.Namespace(packet=packet))
                self.assertEqual(report['session_id'], 'orca_session_id:sample')
                self.assertNotIn('Original request', runtime.call_args.args[-1])
                with self.assertRaises(FileExistsError):
                    handoff.launch(argparse.Namespace(packet=packet))
                self.assertEqual(runtime.call_count, 2)
                with patch.object(Path, 'cwd', return_value=target):
                    verified = handoff.verify_destination(argparse.Namespace(packet=packet))
                    self.assertEqual(verified['artifacts_verified'], 1)
                    packet.write_text('changed afterwards')
                    with self.assertRaisesRegex(ValueError, 'after it was reviewed'):
                        handoff.verify_destination(argparse.Namespace(packet=packet))

    def test_time_audit_uses_only_final_text_for_completed_turns(self):
        spec = importlib.util.spec_from_file_location('thread_time_audit', ROOT / 'claude/thread_time_audit.py')
        audit = importlib.util.module_from_spec(spec)
        with patch.object(sys, 'path', [str(ROOT / 'claude'), *sys.path]):
            spec.loader.exec_module(audit)

        def entry(role, second, kind='text', stop=None):
            stamp = f'2026-01-01T00:00:{second:02}Z'
            return {'type': role, 'timestamp': stamp, 'cwd': '/projects/sample', 'message': {
                'role': role, 'content': [{'type': kind, 'text': 'text'}], 'stop_reason': stop,
            }}

        rows = list(audit.turns([
            entry('user', 1), entry('assistant', 3, 'tool_use', 'tool_use'), entry('user', 5, 'tool_result'),
            entry('assistant', 6, 'thinking', 'end_turn'), entry('assistant', 7, stop='end_turn'),
            entry('user', 12), entry('assistant', 13, 'thinking', 'end_turn'),
        ], 'selected'))
        self.assertEqual(rows[0]['completedAt'], '2026-01-01T00:00:07Z')
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[1]['completedAt'])
        self.assertEqual(rows[1]['completionStatus'], '未確認')
