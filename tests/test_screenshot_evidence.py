import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = (Path(__file__).resolve().parents[1] / 'codex' / 'skills' / 'codex-frontend-ui'
          / 'scripts' / 'compose_evidence.py')


@unittest.skipUnless(shutil.which('magick'), 'requires ImageMagick 7')
class ScreenshotEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.recipe = self.root / 'recipe.json'
        self.output = self.root / 'evidence.png'
        for filename, color in (('first.png', 'red'), ('second.jpg', 'blue')):
            subprocess.run(['magick', '-size', '64x48', f'xc:{color}', str(self.root / filename)], check=True)

    def compose(self, mode, panels, **options):
        self.recipe.write_text(json.dumps({'mode': mode, 'panels': panels, **options}))
        return subprocess.run([sys.executable, str(SCRIPT), str(self.recipe), str(self.output)],
                              capture_output=True, text=True)

    def test_grid_wraps_and_binds_output_to_original_captures(self):
        result = self.compose('captures', [{'source': 'first.png', 'crop': [4, 4, 56, 40]},
                                           {'source': 'second.jpg'}, {'source': 'first.png'}], columns=2)
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt['sha256'], hashlib.sha256(self.output.read_bytes()).hexdigest())
        self.assertEqual(receipt['attachment'], f'[実画面の証跡]({self.output.resolve()})')
        self.assertEqual([Path(panel['source']).name for panel in receipt['panels']],
                         ['first.png', 'second.jpg', 'first.png'])
        for panel in receipt['panels']:
            self.assertEqual(panel['sha256'], hashlib.sha256(Path(panel['source']).read_bytes()).hexdigest())
        dimensions = subprocess.check_output(['magick', 'identify', '-format', '%wx%h', str(self.output)], text=True)
        self.assertEqual(dimensions, '156x132')

    def test_capture_mode_rejects_annotations_and_preserves_previous_output(self):
        self.output.write_bytes(b'previous evidence')
        result = self.compose('captures', [{'source': 'first.png', 'label': 'Unrequested label'}])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.output.read_bytes(), b'previous evidence')

    @unittest.skipUnless(shutil.which('fc-match'), 'requires fontconfig for labels')
    def test_steps_render_the_requested_label_and_marks(self):
        panel = {'source': 'first.png', 'label': 'Drag',
                 'measurement': {'before': 48, 'after': 64, 'unit': 'px'},
                 'marks': [{'kind': 'click', 'points': [16, 20]}, {'kind': 'arrow', 'points': [20, 20, 53, 20]}]}
        result = self.compose('steps', [panel])
        self.assertEqual(result.returncode, 0, result.stderr)
        annotated = self.output.read_bytes()
        self.assertEqual(json.loads(result.stdout)['panels'][0]['marks'], panel['marks'])
        self.assertEqual(json.loads(result.stdout)['panels'][0]['measurement'], panel['measurement'])
        result = self.compose('captures', [{'source': 'first.png'}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.output.read_bytes(), annotated)

    def test_marks_outside_the_crop_are_rejected(self):
        result = self.compose('steps', [{'source': 'first.png', 'crop': [4, 4, 20, 20],
                                         'marks': [{'kind': 'click', 'points': [20, 8]}]}])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('inside the crop', result.stderr)
        self.assertFalse(self.output.exists())

    def test_delivery_rejects_a_png_modified_after_composition(self):
        result = self.compose('captures', [{'source': 'first.png'}])
        self.assertEqual(result.returncode, 0, result.stderr)
        command = [sys.executable, str(SCRIPT), '--deliver', str(self.output)]
        delivery = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(delivery.returncode, 0, delivery.stderr)
        self.assertIn(str(self.output.resolve()), delivery.stdout)
        self.output.write_bytes((self.root / 'second.jpg').read_bytes())
        modified = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(modified.returncode, 0)
        self.assertIn('differs from the composed output', modified.stderr)

    def test_gallery_reflow_uses_only_the_captures_and_their_order(self):
        gallery = self.root / 'gallery.html'
        gallery.write_text('<h1>Previous description</h1><img src="small.png">'
                           '<figcaption>Previous caption</figcaption><img src="first.png">')
        self.recipe.write_text(json.dumps({'mode': 'captures', 'columns': 2, 'gallery': 'gallery.html',
                                           'replacements': {'small.png': 'second.jpg'}}))
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.recipe), str(self.output)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        from_gallery = self.output.read_bytes()
        self.assertEqual([Path(panel['source']).name for panel in json.loads(result.stdout)['panels']],
                         ['second.jpg', 'first.png'])
        result = self.compose('captures', [{'source': 'second.jpg'}, {'source': 'first.png'}], columns=2)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_bytes(), from_gallery)


if __name__ == '__main__':
    unittest.main()
