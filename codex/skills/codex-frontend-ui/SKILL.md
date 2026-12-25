---
name: codex-frontend-ui
description: Build or review UI, verify its behavior, and capture or arrange real UI screenshots and recordings as evidence.
---

# Codex Frontend UI

For existing product UI, start from the running product or the production components. Use a mock of an existing screen or interaction only when the user explicitly asks for a mock. When a standalone HTML report depends on cross-section narrative, coordinated comparisons, annotated assets or dense information architecture, use `claude-html-report` for whole-artifact composition and keep factual verification here.

## UI Change Authority

Implement only UI changes the user explicitly specified or approved. This includes additions, replacements, removals and changes to copy, visual treatment, placement, visibility, interactions and on-screen behavior, even when the effect comes from server or shared logic. Restore documented behavior when that restoration is the specific UI change requested. Preserve other UI outcomes. A general implementation or repair request leaves UI decisions with the user.

When fulfilling a request requires an unapproved UI change, gather read-only evidence of the existing behavior and why the change is necessary. Get Claude's advice through `claude-strategic-review` using the original request, existing behavior and relevant evidence. Bring the concrete change and reason to the user for a decision. Begin the UI edit after explicit approval. If Claude's advice is unavailable, report the blocker and keep that UI change pending. Continue authorized work that can proceed independently.

## Screenshot Evidence Delivery

Use [the capture compositor](references/screenshot-evidence.md) when the requested deliverable is a screenshot arrangement, an image-only preview, or a guide that shows an operation through real captures. When rearranging an existing HTML gallery or improving its resolution, give the compositor that HTML as `gallery` and map the original image references to the full-resolution captures. The gallery importer derives only the individual captures and their order. Use the resulting PNG as the deliverable. A title or caption written by an earlier assistant needs separate user approval to appear in a new image. Use explanatory prose in the conversation as source material for choosing the captures, marks, and short labels.

Give the compositor all the panels for each final PNG in one recipe. Use `captures` for a layout or resolution change. Use `steps` to turn an explanation of a recorded screen operation into an image, or to add requested click and drag annotations. Use each panel's short `label` for the observed state or action and `measurement` for a numeric before-and-after value. Put full reasons and procedural prose in the accompanying message. Reserve a separately authored illustration for requests that specify a schematic, a report layout, or explanatory paragraphs inside the image. After inspecting the PNGs, run the compositor's `--deliver` check on exactly the files you intend to attach and use its verified links. If it rejects a PNG, rebuild the complete PNG with the compositor and verify it again.

## Design And Review Criteria

Use these criteria to assess proposals and verify approved UI. Preserve information hierarchy, readable density, responsive wrapping and relevant loading/empty/error/focus states. Use existing design examples and component previews to establish conventions.

Treat visual alignment as a comparison claim. Do not create a headline KPI row, equally weighted statistic cards or a shared chart scale for numbers that differ in metric definition, unit or denominator, population, time window or aggregation unless the source explicitly defines a meaningful comparison. Keep unrelated numbers beside the specific claims they support; a first viewport does not need a metric strip.

Do not turn evidence hygiene into visible UI. Warning cards, caveat badges, unresolved-item blocks, scope disclaimers and repeated footnotes earn space only when they prevent a materially false reading or change the user's decision. Otherwise omit the unsupported claim or irrelevant material instead of displaying an explanation that it was excluded. Keep a necessary qualification adjacent to its claim and state it once.

When proposing a visual direction, favor restrained typography and color, useful visual assets and direct access to the task. Avoid nested cards, oversized tool headings, decorative gradient blobs, padding that hides weak structure and copy explaining how the UI was designed. For human-facing media/component verification pages, choose representative footage from existing suitable assets before generating a sample. Do not default to color bars, FFmpeg test patterns or saturated noise: use natural footage with recognizable subjects and motion so people can judge the actual interaction. If a sample must be generated, keep its appearance natural or visually restrained and make the relevant motion or temporal change recognizable. Retain a diagnostic pattern when its colors, timing or encoding are themselves necessary to reproduce the case; do not replace a required technical fixture merely for appearance.

For a visual representation of a plan/spec/schema, read [review visualization](references/review-visualization.md). Check source fidelity before visual polish; retain exact contracts and open decisions in the source document.

## Verification Boundary

Before preparing a view or comparison of an existing product, identify the production entry point for its rendering and input handling. Keep its styles and surrounding controls. A fixture may provide data, providers or setup controls while leaving the observed UI and input handling to the product. Redrawn controls are mocks even if they call product handlers. If the real route is blocked, report the blocker.

For a change to user-visible behavior, run the same user operation through the production UI in both versions with equivalent starting data and conditions. Observe the actual outcome on each side. Verify the old failure or behavior, the expected result after the change and the affected follow-up actions needed for the claim, such as Undo. For a visual demonstration, capture those runs. If showing the operation in motion, record continuously through input and result.

Before delivering an existing UI edit, trace the final diff from changed display or interaction conditions back to their callers and event sources. Include reachable cases outside the request that share the changed condition or component. Name each case by the user's starting state and action. Use the production UI to observe requested and neighboring cases before and after, and require those cases in [the product observation comparison](../codex-incremental-implementation/references/product-observations.md). If an unapproved outcome changed, restore that case, preserve the requested result and rerun the same observations on the final files. For an inseparable change, follow UI Change Authority.

For interactive HTML with explicit behavior-preservation or comparison requirements, run `codex-artifact-integrity` before adoption. Supply the original user request separately from producer notes, the complete candidate and the actual pre-change baseline. Static reports, SVGs and diagrams use the rendered checks below without a semantic-review gate. Keep semantic checking separate from rendered comparison; a test of invented mock controls does not establish preservation of existing product behavior. Inspection does not grant editing authority over Claude-owned reports; return supported observations to their producer.

For changed interactions, execute the implementation skill's affected operation rows through the actual UI/component events; distinct close, cancel and submit entrypoints are not interchangeable. Use a browser when the claim concerns layout, motion or browser behavior. Start with isolated component, static artifact or screenshot checks when sufficient. Inspect overflow, long labels, labels, contrast and interaction states relevant to the target use. Choose viewports from the request, established viewing context or existing product support; add mobile layout and narrow-width checks only when phone use is in scope. HTML output alone does not imply mobile support. Check keyboard focus where interaction is in scope.

After changing an SVG, diagram or report layout, render the final artifact and inspect both the changed region and the complete canvas. Check text against icons and shapes, every arrow along its full path, nearby whitespace, clipping and density. Source validity, successful generation or non-overlapping bounding boxes alone do not establish visual completion.

For SVGs, diagrams and card- or grid-based static artifacts, a clean render alone is insufficient. Preserve the clean candidate, then create a temporary QA copy with visible component bounds, intended content insets and the main row or column guides overlaid. Render that QA copy and inspect the complete canvas plus enlarged crops of each dense region. Text, icons and arrowheads must stay inside the intended inset unless the composition explicitly places them outside it; multi-line labels must retain visible line spacing; repeated cards must align to the declared tracks. Correct the clean candidate, regenerate the overlay and inspect again. Never ship or adopt the QA overlay itself, and do not claim completion from source coordinates without inspecting the rendered overlay and the final clean render.

Use the in-app browser with an explicit `iab` selector for Browser/CUA verification; no approval line is needed. Do not select the user's browser or enumerate their tabs. External browser exceptions follow AGENTS.md. Local rendering without Browser/CUA is a separate verification path. Heavy verification requiring a full app server, login, external services or deep navigation needs the user's authorization for that setup; use existing authorization without asking again. Report the specific blocked visual check when unavailable.

Use `codex-code-review` for behavioral defects and `codex-interface-review` for changed public contracts as needed. Report the user-visible result, visual evidence and material gaps; no mandatory mode labels or file-by-file report.
