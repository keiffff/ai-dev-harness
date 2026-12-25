# Screenshot evidence

Write a JSON recipe and use the script relative to the directory containing `SKILL.md`. It uses Python 3 and ImageMagick 7. Panel labels additionally use fontconfig to choose an installed font.

```sh
python3 <skill-directory>/scripts/compose_evidence.py recipe.json evidence.png
```

For arranging captures, select the individual screenshots in the requested order. Use native-resolution captures when available. A larger `width` changes presentation size and cannot recover details from a low-resolution image.

```json
{
  "mode": "captures",
  "columns": 2,
  "panels": [
    {"source": "captures/first.png"},
    {"source": "captures/second.jpg", "crop": [40, 60, 520, 320], "width": 520}
  ]
}
```

When reflowing an HTML gallery, use `gallery` instead of `panels`. The compositor reads the gallery's image references in order. It carries over the captures themselves. If a higher-resolution capture is available, map the existing reference to the local replacement. Paths in the recipe are relative to the recipe file. Unreplaced local gallery references resolve relative to the gallery file.

```json
{
  "mode": "captures",
  "columns": 2,
  "gallery": "evidence/previous.html",
  "replacements": {"first-small.jpg": "evidence/first-full.jpg"}
}
```

In `steps` mode, each panel also accepts a single-line `label`, a numeric `measurement`, and a `marks` list. Use a brief label to name the action or observed state. Use `measurement` for a numeric before-and-after value that belongs next to that capture. Use a `click` mark with `[x, y]` or an `arrow` with `[startX, startY, endX, endY]`. Measure points on the selected crop before scaling. The start of an arrow is where the user grabs the control, and its end is in the direction they drag.

```json
{
  "mode": "steps",
  "panels": [
    {
      "source": "captures/edit.png",
      "label": "Select the handle",
      "marks": [{"kind": "click", "points": [80, 42]}]
    },
    {
      "source": "captures/resize.png",
      "label": "Drag the right edge",
      "measurement": {"before": 240, "after": 280, "unit": "px"},
      "marks": [{"kind": "arrow", "points": [140, 52, 192, 52]}]
    }
  ]
}
```

Include all panels for each final attachment in the recipe, in display order. The receipt records the file, input and output digests, layout, and annotations. Inspect the final PNGs against the request and source captures. Verify the same files immediately before attaching them and use the links printed by that check.

```sh
python3 <skill-directory>/scripts/compose_evidence.py --deliver evidence.png
```

Pass multiple PNGs to `--deliver` when the deliverable has multiple images. The check requires a matching receipt for each file. The original request determines which material and annotations belong in the images.
