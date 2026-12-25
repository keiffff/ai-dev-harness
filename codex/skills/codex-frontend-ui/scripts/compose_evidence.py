#!/usr/bin/env python3
"""Compose PNG evidence from local captures and a bounded layout recipe."""

import argparse
import hashlib
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import unquote, urlsplit


GAP = 12
BACKGROUND = '#f3f6fa'
ACCENT = '#ab0755'


def magick(*arguments, data=None):
    return subprocess.run(['magick', *arguments], input=data, check=True, stdout=subprocess.PIPE).stdout


def positive(value, field):
    if type(value) is not int or value < 1:
        raise ValueError(f'{field} must be a positive integer')
    return value


def fields(value, required, optional=()):
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - set(optional):
        raise ValueError(f'Expected fields {sorted(required)} with optional {sorted(optional)}')


def coordinates(value, length, field):
    if not isinstance(value, list) or len(value) != length or any(type(n) is not int or n < 0 for n in value):
        raise ValueError(f'{field} must contain {length} nonnegative integers')
    return value


def source_image(path):
    data = path.read_bytes()
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        codec = 'png'
    elif data.startswith(b'\xff\xd8\xff'):
        codec = 'jpeg'
    else:
        raise ValueError(f'Capture must be PNG or JPEG: {path}')
    return f'{codec}:-[0]', data


def paint_marks(marks, width, height):
    if not isinstance(marks, list):
        raise ValueError('marks must be a list')
    shapes = []
    for mark in marks:
        fields(mark, {'kind', 'points'})
        kind = mark['kind']
        if kind not in ('click', 'arrow'):
            raise ValueError('A mark must be click or arrow')
        points = coordinates(mark['points'], 2 if kind == 'click' else 4, kind)
        if any(x >= width or y >= height for x, y in zip(points[::2], points[1::2])):
            raise ValueError(f'{kind} coordinates must be inside the crop')
        x, y = points[:2]
        if kind == 'click':
            shapes.append(f'circle {x},{y} {x + 8},{y}')
        else:
            end_x, end_y = points[2:]
            length = math.hypot(end_x - x, end_y - y)
            if not length:
                raise ValueError('An arrow needs two different points')
            ux, uy = (end_x - x) / length, (end_y - y) / length
            head = min(12, length / 2)
            wing = head / 2
            left = (round(end_x - ux * head - uy * wing), round(end_y - uy * head + ux * wing))
            right = (round(end_x - ux * head + uy * wing), round(end_y - uy * head - ux * wing))
            shapes.append(f'line {x},{y} {end_x},{end_y} polyline {left[0]},{left[1]} {end_x},{end_y} {right[0]},{right[1]}')
    if not shapes:
        return []
    drawing = ' '.join(shapes)
    return ['-fill', 'none', '-stroke', 'white', '-strokewidth', '6', '-draw', drawing,
            '-stroke', ACCENT, '-strokewidth', '3', '-draw', drawing]


def label_image(label, directory, name, size, color):
    if not isinstance(label, str) or not label.strip() or not label.isprintable():
        raise ValueError('A panel label must be a single nonempty line of printable text')
    if not shutil.which('fc-match'):
        raise ValueError('fc-match is required for panel labels')
    font = subprocess.check_output(['fc-match', '-f', '%{file}', ':lang=ja' if not label.isascii() else 'sans-serif'], text=True)
    if not Path(font).is_file():
        raise ValueError('No suitable font found for the panel label')
    # ImageMagick reads this temporary file literally, including leading @ and percent escapes.
    text = directory / f'{name}.txt'
    text.write_text(label)
    image = str(directory / f'{name}.png')
    magick('-background', BACKGROUND, '-fill', color, '-font', font, '-pointsize', str(size),
           f'label:@{text}', image)
    return image


def measurement_text(measurement):
    fields(measurement, {'before', 'after', 'unit'})
    before, after, unit = (measurement[key] for key in ('before', 'after', 'unit'))
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in (before, after)):
        raise ValueError('Measurement values must be numbers')
    if not isinstance(unit, str) or not unit.isprintable() or any(character.isspace() for character in unit):
        raise ValueError('Use a unit such as 秒, pt, px, or %')
    return f'{before:g} → {after:g} {unit}'


def render_panel(panel, recipe_dir, directory, number, mode, output):
    optional = {'crop', 'width'}
    if mode == 'steps':
        optional |= {'label', 'measurement', 'marks'}
    fields(panel, {'source'}, optional)
    source = (recipe_dir / panel['source']).resolve()
    if source == output:
        raise ValueError('Output cannot overwrite a capture')
    decoder, data = source_image(source)
    original = tuple(map(int, magick(decoder, '-format', '%w %h', 'info:', data=data).split()))
    width, height = original
    arguments = [decoder, '+repage']
    if 'crop' in panel:
        x, y, width, height = coordinates(panel['crop'], 4, 'crop')
        if not width or not height or x + width > original[0] or y + height > original[1]:
            raise ValueError('Crop must fit inside its source capture')
        arguments += ['-crop', f'{width}x{height}+{x}+{y}', '+repage']
    arguments += paint_marks(panel.get('marks', []), width, height)
    if 'width' in panel:
        arguments += ['-resize', f'{positive(panel["width"], "width")}x']
    image = directory / f'panel-{number}.png'
    magick(*arguments, '-strip', str(image), data=data)
    captions = []
    if 'label' in panel:
        captions.append(label_image(panel['label'], directory, f'label-{number}', 17, '#172b40'))
    if 'measurement' in panel:
        detail = measurement_text(panel['measurement'])
        captions.append(label_image(detail, directory, f'measurement-{number}', 14, '#40566c'))
    if captions:
        labelled = directory / f'labelled-{number}.png'
        magick(*captions, str(image), '-background', BACKGROUND, '-gravity', 'west',
               '-smush', '5', str(labelled))
        image = labelled
    receipt = {'source': str(source), 'sha256': hashlib.sha256(data).hexdigest()}
    receipt.update({key: value for key, value in panel.items() if key != 'source'})
    return str(image), receipt


class GalleryCaptures(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []

    def handle_starttag(self, tag, attributes):
        if tag == 'img':
            source = dict(attributes).get('src')
            if source:
                self.sources.append(source)


def gallery_panels(recipe, directory):
    gallery = (directory / recipe['gallery']).resolve()
    replacements = recipe.get('replacements', {})
    if not isinstance(replacements, dict) or any(not isinstance(path, str) for path in replacements.values()):
        raise ValueError('replacements must map gallery image references to local captures')
    parser = GalleryCaptures()
    parser.feed(gallery.read_text())
    parser.close()
    if replacements.keys() - set(parser.sources):
        raise ValueError('Each replacement must match a capture reference in the gallery')
    panels = []
    for source in parser.sources:
        if source in replacements:
            path = directory / replacements[source]
        else:
            reference = urlsplit(source)
            if reference.scheme or reference.netloc or not reference.path:
                raise ValueError('Use a local replacement for each non-local gallery image')
            path = gallery.parent / unquote(reference.path)
        panels.append({'source': str(path)})
    return panels


def compose(recipe_path, output):
    recipe = json.loads(recipe_path.read_text())
    if isinstance(recipe, dict) and 'gallery' in recipe:
        fields(recipe, {'mode', 'gallery'}, {'columns', 'replacements'})
        if recipe['mode'] != 'captures':
            raise ValueError('Gallery input is available in captures mode')
        panels = gallery_panels(recipe, recipe_path.parent)
    else:
        fields(recipe, {'mode', 'panels'}, {'columns'})
        panels = recipe['panels']
    mode = recipe['mode']
    if mode not in ('captures', 'steps'):
        raise ValueError('mode must be captures or steps')
    if not isinstance(panels, list) or not panels:
        raise ValueError('Provide at least one capture')
    columns = positive(recipe.get('columns', 1), 'columns')
    if output.suffix.lower() != '.png' or output == recipe_path:
        raise ValueError('Output must be a separate PNG file')
    with tempfile.TemporaryDirectory(prefix='.evidence-', dir=output.parent) as work:
        directory = Path(work)
        sources = [render_panel(panel, recipe_path.parent, directory, number, mode, output)
                   for number, panel in enumerate(panels)]
        rows = []
        for offset in range(0, len(sources), columns):
            row = str(directory / f'row-{offset}.png')
            inputs = [image for image, _ in sources[offset:offset + columns]]
            magick(*inputs, '-background', BACKGROUND, '-gravity', 'north', '+smush', str(GAP), row)
            rows.append(row)
        result = directory / 'result.png'
        magick(*rows, '-background', BACKGROUND, '-gravity', 'west', '-smush', str(GAP),
               '-bordercolor', BACKGROUND, '-border', str(GAP), '-strip', str(result))
        digest = hashlib.sha256(result.read_bytes()).hexdigest()
        result.replace(output)
    link_target = f'<{output}>' if any(character.isspace() for character in str(output)) else str(output)
    return {'kind': 'capture-composition', 'mode': mode, 'columns': columns,
            'panels': [receipt for _, receipt in sources], 'output': str(output), 'sha256': digest,
            'attachment': f'[実画面の証跡]({link_target})'}


def receipt_file(output):
    root = Path(tempfile.gettempdir()) / f'codex-screenshot-evidence-{os.getuid()}'
    key = hashlib.sha256(os.fsencode(output)).hexdigest()
    return root / f'{key}.json'


def save_receipt(output, receipt):
    target = receipt_file(output)
    target.parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, mode='w', delete=False) as staged:
        path = Path(staged.name)
        try:
            json.dump(receipt, staged, ensure_ascii=False)
            staged.close()
            path.replace(target)
        finally:
            path.unlink(missing_ok=True)


def deliver(outputs):
    receipts = []
    for output in outputs:
        target = receipt_file(output)
        if not target.is_file():
            raise ValueError(f'Compose the complete final PNG first: {output}')
        receipt = json.loads(target.read_text())
        actual = hashlib.sha256(output.read_bytes()).hexdigest()
        if receipt.get('output') != str(output) or receipt.get('sha256') != actual:
            raise ValueError(f'This PNG differs from the composed output. Rebuild the final panels: {output}')
        receipts.append(receipt)
    return '\n'.join(receipt['attachment'] for receipt in receipts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deliver', action='store_true', help='verify finished PNGs and print their attachment links')
    parser.add_argument('paths', type=Path, nargs='+', help='recipe and output PNG, or finished PNGs with --deliver')
    args = parser.parse_args()
    try:
        paths = [path.resolve() for path in args.paths]
        if args.deliver:
            print(deliver(paths))
        else:
            if len(paths) != 2:
                parser.error('provide a recipe and an output PNG')
            recipe, output = paths
            receipt = compose(recipe, output)
            save_receipt(output, receipt)
            print(json.dumps(receipt, ensure_ascii=False))
    except (OSError, ValueError, TypeError, OverflowError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Cannot prepare evidence: {error}\n')


if __name__ == '__main__':
    main()
