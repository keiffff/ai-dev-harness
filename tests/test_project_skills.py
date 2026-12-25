import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HOOK_DIR = ROOT / 'hooks/codex'
spec = importlib.util.spec_from_file_location('project_skills', HOOK_DIR / 'project_skills.py')
skills = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skills)


class ProjectSkillsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.registry = self.root / 'private/registry.json'
        self.a = self.make_skill('project-a', 'verify-a')
        self.b = self.make_skill('project-b', 'verify-b')
        self.registry.parent.mkdir()
        self.registry.write_text(json.dumps({'/git/a': [str(self.a)], '/git/b': [str(self.b)]}))

    def make_skill(self, project, name):
        file = self.root / project / name / 'SKILL.md'
        file.parent.mkdir(parents=True)
        file.write_text(f'---\nname: {name}\ndescription: Verify the current project.\n---\nPRIVATE BODY {project}\n')
        return file

    def test_terminology_is_resolved_from_checkout_or_unambiguous_pr(self):
        term_files = []
        for skill, name in ((self.a, 'Project A'), (self.b, 'Project B')):
            original = skill.read_text()
            skill.write_text(original.replace('---\nPRIVATE BODY', 'metadata:\n  writing_terminology: terms.md\n---\nPRIVATE BODY'))
            glossary = skill.with_name('terms.md')
            glossary.write_text(name)
            term_files.append(glossary.resolve())
        with patch.dict(os.environ, {'CODEX_PROJECT_SKILLS_REGISTRY': str(self.registry)}):
            with patch.object(skills, 'common_directory', return_value='/git/a'):
                self.assertEqual(skills.terminology_paths(self.root), term_files[:1])
                glossary, runtime = skills.render_context(str(self.root))
                self.assertIn(str(term_files[0]), glossary)
                self.assertNotIn(str(term_files[1]), glossary)
                self.assertIn('Project A', glossary)
                self.assertIn('Project A', runtime)
                self.assertNotIn('Project B', runtime)
            with (patch.object(skills, 'common_directory', return_value=None),
                  patch.object(skills, 'origin_repository', side_effect=['example/a', 'example/b'])):
                self.assertEqual(skills.terminology_paths(self.root, 'https://github.com/Example/B/pull/7'), term_files[1:])
                mixed = 'https://github.com/example/a/pull/1 https://github.com/example/b/pull/2'
                self.assertEqual(skills.terminology_paths(self.root, mixed), [])
            with patch.dict(os.environ, CODEX_PROJECT_TERMINOLOGY_SNAPSHOT=json.dumps([str(term_files[1])])):
                self.assertEqual(skills.terminology_paths(self.root), term_files[1:])

    def test_worktrees_share_only_the_registered_project(self):
        with patch.object(skills, 'common_directory', return_value='/git/a'):
            first = skills.skill_index(self.root / 'checkout', self.registry)
            second = skills.skill_index(self.root / 'another-worktree', self.registry)
        self.assertEqual(first, second)
        self.assertEqual([entry['id'] for entry in first['skills']], ['verify-a'])
        self.assertNotIn('PRIVATE BODY', json.dumps(first))
        self.assertNotIn('verify-b', json.dumps(first))

    def test_other_project_is_not_read_or_used_as_fallback(self):
        self.a.write_bytes(b'\xff')
        with patch.object(skills, 'common_directory', return_value='/git/b'):
            index = skills.skill_index(self.root, self.registry)
            body = skills.read_skill(self.root, 'verify-b', self.registry)
            with self.assertRaises(ValueError):
                skills.read_skill(self.root, 'verify-a', self.registry)
            with self.assertRaises(ValueError):
                skills.read_skill(self.root, '../../project-a/verify-a', self.registry)
        self.assertEqual([entry['id'] for entry in index['skills']], ['verify-b'])
        self.assertIn('PRIVATE BODY project-b', body)

    def test_unregistered_repository_returns_no_skills(self):
        with patch.object(skills, 'common_directory', return_value='/git/unregistered'):
            index = skills.skill_index(self.root, self.registry)
            with self.assertRaises(ValueError):
                skills.read_skill(self.root, 'verify-a', self.registry)
        self.assertEqual(index['skills'], [])

    def test_missing_registry_has_no_writes_or_git_probe(self):
        absent = self.root / 'absent/registry.json'
        with patch.object(skills, 'common_directory', side_effect=AssertionError('unneeded Git probe')):
            self.assertEqual(skills.skill_index(self.root, absent)['skills'], [])
        self.assertFalse(absent.parent.exists())

    def test_non_repository_has_no_skills_or_registration(self):
        self.assertEqual(skills.skill_index(self.root, self.registry)['skills'], [])
        with self.assertRaises(ValueError):
            skills.register(self.root, [self.a], self.registry)

    def test_registration_preserves_other_projects(self):
        replacement = self.make_skill('project-a', 'another-a')
        with patch.object(skills, 'common_directory', return_value='/git/a'):
            skills.register(self.root, [replacement], self.registry)
        data = json.loads(self.registry.read_text())
        self.assertEqual(data['/git/a'], [str(replacement.resolve())])
        self.assertEqual(data['/git/b'], [str(self.b)])
        self.assertEqual(self.registry.stat().st_mode & 0o777, 0o600)

    def test_context_replaces_prior_index_after_checkout_switch(self):
        with patch.dict(os.environ, {'CODEX_PROJECT_SKILLS_REGISTRY': str(self.registry)}):
            with patch.object(skills, 'common_directory', return_value='/git/a'):
                _, first = skills.render_context(str(self.root))
            with patch.object(skills, 'common_directory', return_value='/git/unregistered'):
                glossary, second = skills.render_context(str(self.root))
        self.assertEqual(glossary, '')
        self.assertIn('verify-a', first)
        self.assertIn('try the registered sign-in procedure', first)
        self.assertIn('"skills": []', second)
        self.assertNotIn('verify-a', second)
        self.assertNotIn('try the registered sign-in procedure', second)

    def test_unavailable_index_does_not_reuse_other_project(self):
        self.registry.write_text('not-json')
        with patch.dict(os.environ, {'CODEX_PROJECT_SKILLS_REGISTRY': str(self.registry)}):
            glossary, context = skills.render_context(str(self.root))
        self.assertEqual(glossary, '')
        self.assertIn('unavailable', context)
        self.assertNotIn('verify-a', context)
        self.assertNotIn('verify-b', context)

    def test_browser_hook_supplies_login_procedure_when_each_turn_uses_iab(self):
        common = skills.common_directory(ROOT)
        self.a.write_text(self.a.read_text().replace(
            '---\nPRIVATE BODY', 'metadata:\n  browser_login_procedure: login.md\n---\nPRIVATE BODY'))
        login = self.a.with_name('login.md')
        login.write_text('Use the existing project sign-in procedure.')
        self.registry.write_text(json.dumps({common: [str(self.a)], '/git/b': [str(self.b)]}))
        transcript = self.root / 'browser.jsonl'
        select_iab = 'let tab = await cua.createBrowserTab("iab", "https://test.example");'
        transcript.write_text('')
        env = dict(os.environ, CODEX_PROJECT_SKILLS_REGISTRY=str(self.registry))

        def run(code, cwd=ROOT):
            payload = {'hook_event_name': 'PreToolUse', 'cwd': str(cwd),
                       'transcript_path': str(transcript), 'tool_name': 'mcp__cua_repl__js',
                       'tool_input': {'code': code}}
            return subprocess.run(['python3', str(HOOK_DIR / 'browser-policy.py')],
                                  input=json.dumps(payload), text=True, capture_output=True, env=env, check=True)

        def check_guidance(result):
            hook_output = json.loads(result.stdout)['hookSpecificOutput']
            self.assertEqual(hook_output['hookEventName'], 'PreToolUse')
            self.assertIn(str(login.resolve()), hook_output['additionalContext'])
            self.assertNotIn('permissionDecision', hook_output)

        check_guidance(run(select_iab))
        self.assertEqual(run(select_iab, self.root).stdout, '')
        completed = {'type': 'event_msg', 'payload': {'type': 'item_completed', 'item': {
            'type': 'McpToolCall', 'server': 'cua_repl', 'tool': 'js', 'arguments': {'code': select_iab}}}}
        transcript.write_text(json.dumps(completed) + '\n')
        self.assertEqual(run('await tab.getAXState();').stdout, '')
        with transcript.open('a') as stream:
            stream.write(json.dumps({'type': 'event_msg', 'payload': {'type': 'task_started'}}) + '\n')
        check_guidance(run('await tab.getAXState();'))

    def test_real_runtime_hook_delivers_index_and_restores_it_after_compaction(self):
        common = skills.common_directory(ROOT)
        self.a.write_text(self.a.read_text().replace(
            '---\nPRIVATE BODY', 'metadata:\n  writing_terminology: terms.md\n---\nPRIVATE BODY'))
        self.a.with_name('terms.md').write_text('Use the configured product term.')
        self.registry.write_text(json.dumps({common: [str(self.a)]}))
        contract = self.root / 'contract.md'
        contract.write_text('test contract')
        env = dict(os.environ, CODEX_RUNTIME_CONTRACT=str(contract),
                   CODEX_RUNTIME_CONTRACT_STATE_DIR=str(self.root / 'state'),
                   CODEX_SOURCE_LEDGER_DIR=str(self.root / 'ledger'),
                   CODEX_PROJECT_SKILLS_REGISTRY=str(self.registry))
        env.pop(skills.TERMINOLOGY_SNAPSHOT, None)
        def run(event, **extra):
            payload = {'hook_event_name': event, 'session_id': 'project-skill-test', 'cwd': str(ROOT), **extra}
            return subprocess.run(['python3', str(HOOK_DIR / 'runtime-contract-context.py')],
                                  input=json.dumps(payload), text=True, capture_output=True, env=env, check=True)
        first = run('UserPromptSubmit', prompt='Investigate the existing project behavior')
        repeated = run('UserPromptSubmit', prompt='Continue')
        compact = run('SessionStart', source='compact')
        for result in [first, compact]:
            context = json.loads(result.stdout)['hookSpecificOutput']['additionalContext']
            glossary, _, rest = context.partition('\n\n')
            self.assertNotIn('review-terminology', context)
            self.assertIn('read these files before drafting', glossary)
            self.assertIn(str(self.a.with_name('terms.md').resolve()), glossary)
            self.assertIn('Current runtime contract', rest)
            self.assertIn('verify-a', context)
            self.assertIn('Use the configured product term.', context)
            self.assertNotIn('PRIVATE BODY', context)
            self.assertNotIn('verify-b', context)
        self.assertEqual(repeated.stdout, '')

    def test_create_wrapper_checks_the_current_project_before_running_git(self):
        project = self.root / 'project'
        project.mkdir()
        self.a.write_text(self.a.read_text().replace(
            '---\nPRIVATE BODY', 'metadata:\n  git_branch_name_policy: branch.json\n---\nPRIVATE BODY'))
        self.a.with_name('branch.json').write_text(json.dumps({'max_length': 8, 'ignored_characters': '-/.'}))
        tools = self.root / 'bin'
        tools.mkdir()
        git = tools / 'git'
        git.write_text('#!/bin/sh\nif [ "$1" = "-C" ]; then\n  printf "%s\\n" /git/a\nelse\n  printf "%s\\n" "$@"\nfi\n')
        git.chmod(0o700)
        destination = self.root / '.codex/hooks/project_skills.py'
        destination.parent.mkdir(parents=True)
        destination.symlink_to(HOOK_DIR / 'project_skills.py')
        env = dict(os.environ, HOME=str(self.root), PATH=str(tools) + os.pathsep + os.environ['PATH'],
                   CODEX_PROJECT_SKILLS_REGISTRY=str(self.registry))
        wrapper = ROOT / 'wrappers/bin/git-user-approved.example'

        def run(*args):
            return subprocess.run(['/bin/zsh', str(wrapper), 'switch', '--confirm-user-requested', *args],
                                  cwd=project, env=env, text=True, capture_output=True)

        valid = run('--create', 'fix/s.h-ort', 'origin/trunk')
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(valid.stdout.splitlines(), ['switch', '--create', 'fix/s.h-ort', 'origin/trunk'])
        invalid = run('-c', 'fix/s.h-orts')
        self.assertEqual(invalid.returncode, 1)
        self.assertIn('The project limit is 8', invalid.stderr)
        self.assertEqual(invalid.stdout, '')
        existing = run('fix/s.h-orts')
        self.assertEqual(existing.stdout.splitlines(), ['switch', 'fix/s.h-orts'])
        self.registry.write_text('{}')
        unregistered = run('-c', 'fix/s.h-orts')
        self.assertEqual(unregistered.stdout.splitlines(), ['switch', '-c', 'fix/s.h-orts'])


if __name__ == '__main__':
    unittest.main()
