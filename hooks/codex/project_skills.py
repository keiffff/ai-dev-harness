#!/usr/bin/env python3
"""Read a repository's private skill index without adding files to its checkout."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


DEFAULT_REGISTRY = Path.home() / '.local/share/agent-work-memory/knowledge/project-skills/registry.json'
TERMINOLOGY_SNAPSHOT = 'CODEX_PROJECT_TERMINOLOGY_SNAPSHOT'
REQUEST_REPOSITORY = re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/[0-9]+', re.I)
ORIGIN_REPOSITORY = re.compile(r'(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+/[\w.-]+?)(?:\.git)?/?', re.I)


def registry_path() -> Path:
    return Path(os.environ.get('CODEX_PROJECT_SKILLS_REGISTRY', str(DEFAULT_REGISTRY))).expanduser()


def common_directory(cwd: Path) -> str | None:
    result = subprocess.run(
        ['git', '-C', str(cwd), 'rev-parse', '--path-format=absolute', '--git-common-dir'],
        check=False, capture_output=True, text=True,
    )
    if result.returncode == 128 and 'not a git repository' in result.stderr.lower():
        return None
    result.check_returncode()
    path = Path(result.stdout.strip())
    if not path.is_absolute():
        raise ValueError('Git did not return an absolute common directory')
    return str(path.resolve())


def load_registry(path: Path) -> dict[str, list[str]]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or any(
        not isinstance(key, str) or not isinstance(files, list)
        or any(not isinstance(file, str) or not Path(file).is_absolute() for file in files)
        for key, files in data.items()
    ):
        raise ValueError('Registry must map common Git directories to absolute SKILL.md paths')
    return data


def skill_entry(path: str) -> dict[str, str]:
    file = Path(path)
    if file.name != 'SKILL.md':
        raise ValueError('Registered skills must name a SKILL.md file')
    with file.open(encoding='utf-8') as stream:
        header = []
        if stream.readline().strip() == '---':
            for line in stream:
                if line.strip() == '---':
                    break
                header.append(line.rstrip('\n'))
    return {'id': file.parent.name, 'path': str(file), 'metadata': '\n'.join(header)}


def skill_index(cwd: Path, registry: Path | None = None) -> dict:
    data = load_registry(registry if registry is not None else registry_path())
    if not data:
        return {'repository': None, 'skills': []}
    repository = common_directory(cwd)
    if repository is None:
        return {'repository': None, 'skills': []}
    entries = [skill_entry(path) for path in data.get(repository, [])]
    if len({entry['id'] for entry in entries}) != len(entries):
        raise ValueError('Registered skill folder names must be distinct within a project')
    return {'repository': repository, 'skills': entries}


def read_skill(cwd: Path, skill_id: str, registry: Path | None = None) -> str:
    for entry in skill_index(cwd, registry)['skills']:
        if entry['id'] == skill_id:
            return Path(entry['path']).read_text(encoding='utf-8')
    raise ValueError('That skill is not registered for the current repository')


def register(cwd: Path, files: list[Path], registry: Path | None = None) -> dict:
    target = registry if registry is not None else registry_path()
    data = load_registry(target)
    repository = common_directory(cwd)
    if repository is None:
        raise ValueError('Registration requires a Git checkout')
    paths = [str(file.expanduser().resolve(strict=True)) for file in files]
    entries = [skill_entry(path) for path in paths]
    if len({entry['id'] for entry in entries}) != len(entries):
        raise ValueError('Registered skill folder names must be distinct within a project')
    data[repository] = paths
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
            stream.flush()
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
    return {'repository': repository, 'skills': entries}


def origin_repository(git_directory: str) -> str | None:
    result = subprocess.run(['git', '--git-dir', git_directory, 'config', '--local', '--get', 'remote.origin.url'],
                            capture_output=True, text=True, check=False)
    match = ORIGIN_REPOSITORY.fullmatch(result.stdout.strip()) if result.returncode == 0 else None
    return match[1].casefold() if match else None


def terminology_paths(cwd: Path, request: str = '', registry: Path | None = None) -> list[Path]:
    snapshot = os.environ.get(TERMINOLOGY_SNAPSHOT)
    if snapshot is not None:
        return [Path(path) for path in json.loads(snapshot)]
    data = load_registry(registry if registry is not None else registry_path())
    if not data:
        return []
    checkout = common_directory(cwd)
    targets = {repo.casefold() for repo in REQUEST_REPOSITORY.findall(request)}
    if len(targets) > 1:
        return []
    if targets:
        matches = [directory for directory in data if origin_repository(directory) in targets]
        checkout = matches[0] if len(matches) == 1 else None
    return registered_references([skill_entry(name) for name in data.get(checkout, [])], 'writing_terminology')


def registered_references(entries: list[dict[str, str]], field: str) -> list[Path]:
    paths = []
    for entry in entries:
        for line in entry['metadata'].splitlines():
            key, _, value = line.strip().partition(':')
            if key == field:
                root = Path(entry['path']).parent.resolve()
                path = (root/value.strip()).resolve()
                if not path.is_relative_to(root) or not path.is_file():
                    raise ValueError(f'Registered {field} must be an existing file inside its skill')
                if path not in paths:
                    paths.append(path)
    return paths


def terminology_context(paths: list[Path]) -> str:
    if not paths:
        return ''
    return ('Project terminology for reader-facing text. Use these terms in prose, tables and diagrams. '
            'Check the wording before delivery. Preserve source quotations and code identifiers.\n\n' +
            '\n\n'.join(path.read_text(encoding='utf-8').strip() for path in paths))


def check_branch_name(cwd: Path, branch: str, registry: Path | None = None) -> None:
    policies = registered_references(skill_index(cwd, registry)['skills'], 'git_branch_name_policy')
    for path in policies:
        policy = json.loads(path.read_text(encoding='utf-8'))
        if (not isinstance(policy, dict) or policy.keys() != {'max_length', 'ignored_characters'}
                or type(policy['max_length']) is not int or policy['max_length'] < 1
                or not isinstance(policy['ignored_characters'], str)):
            raise ValueError(f'Invalid Git branch name policy: {path}')
        length = len(branch.translate(str.maketrans('', '', policy['ignored_characters'])))
        if length > policy['max_length']:
            raise ValueError(
                f'Branch {branch!r} has {length} characters after excluding '
                f'{policy["ignored_characters"]!r}. The project limit is {policy["max_length"]}. '
                f'Choose a shorter name. Policy: {path}'
            )


def render_context(cwd: str | None, request: str = '') -> tuple[str, str]:
    """Return the glossary reference and the detailed project context."""
    if not cwd:
        return '', ''
    try:
        index = skill_index(Path(cwd))
        paths = []
        if TERMINOLOGY_SNAPSHOT not in os.environ:
            paths = (terminology_paths(Path(cwd), request) if REQUEST_REPOSITORY.search(request)
                     else registered_references(index['skills'], 'writing_terminology'))
        terminology = terminology_context(paths)
        intros = []
        for path in paths:
            blocks = path.read_text(encoding='utf-8').strip().split('\n\n')
            first = next((block for block in blocks if block.strip() and not block.startswith('#')), '')
            if first and len(first) <= 500 and not first.startswith(('|', '<!--')):
                intros.append(first)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'External project skill index unavailable: {error}', file=sys.stderr)
        return '', 'External project skills for this checkout are unavailable; earlier checkout indexes do not apply.'
    glossary_reference = ''
    if paths:
        glossary_reference = (
            'Use the registered project glossary when writing product terms in chat answers, reports and shared text. '
            'This guidance supersedes earlier glossary-specific delivery procedures. '
            'If the relevant entries are missing from the visible context, read these files before drafting:\n'
            + '\n'.join(f'- {path}' for path in paths)
        )
        if intros:
            glossary_reference += '\n' + '\n'.join(intros)
    guidance = ''
    if index['skills']:
        guidance = (
            '\n\nUse the relevant listed skill and its linked procedures for this project. '
            'For project environments, try the registered sign-in procedure when it is available and authorized '
            'before asking the user to sign in or handing over the browser for authentication. '
            'If a step needs the user, explain the specific step and why.'
        )
    return glossary_reference, (
        'External project skills for the current checkout (replaces any earlier checkout index). '
        'Other projects are not included:\n'
        + json.dumps(index, ensure_ascii=False) + guidance + ('\n\n' + terminology if terminology else '')
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['list', 'read', 'register', 'check-branch'])
    parser.add_argument('--cwd', type=Path, default=Path.cwd())
    parser.add_argument('--registry', type=Path)
    parser.add_argument('--skill')
    parser.add_argument('--skill-file', type=Path, action='append')
    parser.add_argument('--branch')
    args = parser.parse_args()
    try:
        if args.action == 'check-branch':
            if not args.branch:
                parser.error('check-branch requires --branch')
            check_branch_name(args.cwd, args.branch, args.registry)
        elif args.action == 'read':
            if not args.skill:
                parser.error('read requires --skill')
            print(read_skill(args.cwd, args.skill, args.registry), end='')
        else:
            if args.action == 'register' and not args.skill_file:
                parser.error('register requires --skill-file (repeat for multiple skills)')
            result = register(args.cwd, args.skill_file, args.registry) if args.action == 'register' else skill_index(args.cwd, args.registry)
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
