#!/usr/bin/env python3
"""Compare the same product operations before and after a change."""

import argparse
import hashlib
import json
from pathlib import Path


def read(path):
    data = path.read_bytes()
    return json.loads(data), hashlib.sha256(data).hexdigest()


def observation_map(value):
    if not isinstance(value, dict) or not value or any(
        not name or not isinstance(fields, dict) or not fields for name, fields in value.items()
    ):
        raise ValueError('Observations must map operation names to nonempty result objects')
    return value


def signature(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def approvals(records, sources):
    if not isinstance(records, list):
        raise ValueError('Accepted changes must be a list')
    indexed = {}
    for record in records:
        if not isinstance(record, dict) or record.keys() != {'operation', 'field', 'before', 'after', 'source'}:
            raise ValueError('Each accepted change needs operation, field, before, after and source')
        operation, field, quote = (record[key] for key in ('operation', 'field', 'source'))
        if not all(isinstance(value, str) and value.strip() for value in (operation, field, quote)):
            raise ValueError('Operation, field and source must be nonempty strings')
        if not any(quote in text for text in sources):
            raise ValueError(f'Accepted change lacks its source excerpt: {operation} / {field}')
        key = (operation, field)
        if key in indexed:
            raise ValueError(f'Duplicate accepted change: {operation} / {field}')
        indexed[key] = record
    return indexed


def compare(before, after, accepted, required=()):
    before, after = observation_map(before), observation_map(after)
    coverage = [{'operation': operation, 'absent_from': 'both'}
                for operation in sorted(set(required) - before.keys() - after.keys())]
    changes = []
    used = set()
    for operation in sorted(before.keys() | after.keys()):
        if operation not in before or operation not in after:
            coverage.append({'operation': operation, 'absent_from': 'before' if operation not in before else 'after'})
            continue
        old, new = before[operation], after[operation]
        for field in sorted(old.keys() | new.keys()):
            if field not in old or field not in new:
                coverage.append({'operation': operation, 'field': field,
                                 'absent_from': 'before' if field not in old else 'after'})
                continue
            if signature(old[field]) == signature(new[field]):
                continue
            change = {'operation': operation, 'field': field, 'before': old[field], 'after': new[field]}
            key = (operation, field)
            record = accepted.get(key)
            match = record is not None and all(signature(record[side]) == signature(change[side])
                                               for side in ('before', 'after'))
            if match:
                change['source'] = record['source']
                used.add(key)
            changes.append(change)
    unmatched = [change for change in changes if 'source' not in change]
    unused = [{'operation': operation, 'field': field} for operation, field in sorted(accepted.keys() - used)]
    return {'operations': len(before.keys() & after.keys()), 'coverage_gaps': coverage, 'changes': changes,
            'unmatched': unmatched, 'unobserved_accepted_changes': unused,
            'passed': not (coverage or unmatched or unused)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--accepted', type=Path)
    parser.add_argument('--source', type=Path, action='append', default=[])
    parser.add_argument('--require-operation', action='append', default=[])
    args = parser.parse_args()
    try:
        before, before_digest = read(args.before)
        after, after_digest = read(args.after)
        accepted, _ = read(args.accepted) if args.accepted else ([], None)
        report = compare(before, after, approvals(accepted, [path.read_text() for path in args.source]),
                         args.require_operation)
        report['inputs'] = {'before': before_digest, 'after': after_digest}
    except (OSError, ValueError) as error:
        parser.exit(2, f'Cannot compare product observations: {error}\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
