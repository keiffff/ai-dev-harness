import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = (Path(__file__).resolve().parents[1] / 'codex' / 'skills'
          / 'codex-incremental-implementation' / 'scripts' / 'compare_observations.py')


class ProductObservationTests(unittest.TestCase):
    def run_comparison(self, before, after, accepted=None, source='Rename the heading to Summary.', required=()):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            files = {name: directory / (name + '.json') for name in ('before', 'after', 'accepted', 'source')}
            for name, value in [('before', before), ('after', after), ('accepted', accepted or [])]:
                files[name].write_text(json.dumps(value))
            files['source'].write_text(source)
            requirements = [argument for operation in required for argument in ('--require-operation', operation)]
            return subprocess.run([sys.executable, str(SCRIPT), str(files['before']), str(files['after']),
                                   '--accepted', str(files['accepted']), '--source', str(files['source']), *requirements],
                                  capture_output=True, text=True)

    def test_only_accepts_the_exact_effect_and_source(self):
        before = {'open': {'heading': 'Details', 'button': 'Close'}}
        accepted = [{'operation': 'open', 'field': 'heading', 'before': 'Details', 'after': 'Summary',
                     'source': 'Rename the heading to Summary.'}]
        changed = {'open': {'heading': 'Summary', 'button': 'Dismiss'}}
        result = self.run_comparison(before, changed, accepted)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual([row['field'] for row in json.loads(result.stdout)['unmatched']], ['button'])
        result = self.run_comparison(before, {'open': {'heading': 'Summary', 'button': 'Close'}}, accepted)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['passed'])
        result = self.run_comparison(before, changed, accepted, source='Make the heading easier to read.')
        self.assertEqual(result.returncode, 2)
        self.assertIn('lacks its source excerpt', result.stderr)

    def test_missing_operation_and_field_do_not_disappear_from_review(self):
        result = self.run_comparison({'start': {'state': 'idle', 'position': 0}, 'stop': {'state': 'paused'}},
                                     {'start': {'state': 'idle'}})
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)['coverage_gaps'], [
            {'operation': 'start', 'field': 'position', 'absent_from': 'after'},
            {'operation': 'stop', 'absent_from': 'after'},
        ])

    def test_required_change_does_not_pass_if_never_observed(self):
        before = {'open': {'heading': 'Details'}}
        accepted = [{'operation': 'open', 'field': 'heading', 'before': 'Details', 'after': 'Summary',
                     'source': 'Rename the heading to Summary.'}]
        result = self.run_comparison(before, before, accepted)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)['unobserved_accepted_changes'], [{'operation': 'open', 'field': 'heading'}])

    def test_a_required_preservation_case_cannot_be_missing_from_both_runs(self):
        observations = {'open': {'state': 'idle'}}
        result = self.run_comparison(observations, observations, required=['open', 'open after recovery'])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)['coverage_gaps'],
                         [{'operation': 'open after recovery', 'absent_from': 'both'}])


if __name__ == '__main__':
    unittest.main()
