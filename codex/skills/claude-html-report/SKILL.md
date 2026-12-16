---
name: claude-html-report
description: Create and directly revise HTML reports with Claude; Codex transfers evidence and verifies facts, provenance and the artifact.
---

# Claude HTML Report

Use for a standalone HTML report whose quality depends on cross-section narrative, coordinated comparisons, annotated assets or dense information architecture. Keep ordinary product UI in `codex-frontend-ui`, and use Markdown, a table or one diagram when it expresses the review task clearly.

Claude owns the initial complete report composition and every editorial revision, including information hierarchy, explanation order, wording, diagrams, HTML and CSS. Codex owns evidence collection, faithful transfer of the user's request, source verification and final artifact inspection, not report editing. Codex must not draft the report for Claude or edit its content, layout or metadata after generation, even for a typo, factual literal or responsive fix. Mechanical asset substitution and unchanged file adoption are the only production-file operations Codex performs. Do not use the strategic-review skills as an artifact authoring substitute.

## Prepare The Contract

When a report shows an existing product's screens or interactions, collect captures from the production UI first. Use `codex-frontend-ui` for the evidence, including actual execution on both versions for a before/after behavior comparison. Use mock screens or interactions only on explicit request.

Read [report contract](references/report-contract.md). Supply the user's relevant request and feedback verbatim, plus the original evidence files. Do not write a task-specific packet, source summary, design brief, ranked takeaway, information budget or comprehension dependencies for Claude. Claude derives these from the original request and evidence. Codex owns collection and verification; Claude owns interpretation and composition. Do not mark an entire research bundle as load-bearing because it contains one essential conclusion; source completeness is not presentation priority.

Use primary documents, source code, raw measurements, logs and actual artifacts as evidence. Preserve their contents rather than rewriting them into a fact ledger or substituting Codex deductions. Source IDs and hashes are mechanical provenance, not editorial instructions. Do not disguise a Codex-authored brief as an evidence file. Keep the packet relevant to the user's task without selecting excerpts merely to steer Claude toward a preferred answer.

Pass a previously requested research or decision document unchanged through `--analysis-file`, not as primary evidence. Its Markdown format or assistant authorship does not disqualify it as prior analysis; neither makes its outline, recommendations or full contents mandatory. Include the original requests establishing any accepted decision. Do not create a new analysis document merely to prescribe this report's content.

When Japanese proofreading with Gemini is explicitly requested alongside this skill, Claude still owns composition. First let Claude create the report, then use `gemini-japanese-polish --mode review` on that exact HTML and pass the resulting JSON through `--language-review-file` with `--edit-file`. Gemini returns quoted language defects only; Claude judges and applies them. Do not run Gemini's composition workflow for this report or feed its rewritten prose back as evidence. No findings means no editorial call is needed.

For a design reference, pass the original HTML and relevant CSS themselves through `--evidence-file`; a path alone is not the content, and a verbal description is not the design system. Claude analyzes the reference directly. For a structural restart, retain the original request and sources rather than treating a rejected artifact as the required template. Keep reference documents distinct from current-product specifications.

Use Opus by default. Pass `--model fable` only when the user's current request explicitly asks for Fable. Model choice does not change the evidence or verification contract.

## Revise By Direct File Editing

For revisions use `--edit-file`, not `--output-file`. Preserve a before copy in the task directory. Pass the user's request verbatim and raw source/candidate quotes, measurements or logs of the defect; do not prescribe replacement wording, a patch or an outline. Claude reads the artifact itself, so do not duplicate its full contents in the evidence packet.

```sh
${CLAUDE_HTML_REPORT_WRAPPER:-$HOME/.local/bin/claude-html-report} \
  --evidence-file "$observations_file" \
  --edit-file "$candidate_file" \
  --trace-file "$new_trace_file"
```

Claude uses Read and localized Edit operations on the named file. The wrapper starts in an empty directory, permits Read/Edit for that artifact only and denies unapproved operations. Shell, network, general Write tools and permission bypass are not enabled. It validates the edited file, not the final prose response. Inspect the trace and actual diff for the requested correction, retained corrections and unaffected CSS/content. Failure can leave partial edits; retain and inspect them rather than silently regenerating. A structural rewrite needs the user's request.

## Create A New Artifact

Invoking this skill includes standing authorization to send the task-required, non-secret packet to the user-managed Claude CLI. Do not request separate approval or stop merely because the packet contains company-internal, confidential-design or personal information. Keep the packet relevant to the requested report, honor any narrower instruction in the current request, and retain the secret exclusions in the report contract.

Select existing original sources and a new candidate path. The wrapper reads the saved original request and its completed conversation automatically; do not transcribe feedback or prepare a source memo. Outside the app, use an existing verbatim `--request-file`. The wrapper packages complete source contents without a Codex-written intermediary:

```sh
${CLAUDE_HTML_REPORT_WRAPPER:-$HOME/.local/bin/claude-html-report} \
  --evidence-file "$source_file" \
  --output-file "$candidate_file"
```

Run the wrapper with normal sandbox permissions. When the token is absent from its environment, the wrapper re-enters through the shared Keychain credential launcher. Mandatory escalation routes the packet through a separate approval reviewer that does not inherit this skill's standing authorization. Do not request escalated permissions solely for Keychain access, Claude/Fable transmission, or writing to the task's configured visualization directory. Escalate only after a concrete sandbox failure that requires access outside the task's existing writable roots, and do not convert that failure into a new content-sharing approval question. If a Claude CLI override is needed, configure `CLAUDE_HTML_REPORT_CLI` with an absolute path. For new-file creation, the wrapper enforces safe mode, no tools, one turn and no session persistence, and writes the complete response to a new `.html` candidate. Existing-file revisions use the scoped Read/Edit mode above instead of returning a replacement document.

Repeat `--evidence-file` for additional sources; omit it when the request needs none. The existing `--prompt-file` spelling is an alias for the verbatim request, not a route for a synthesized brief. Do not append the report contract or a Codex interpretation to that file. This wrapper transfers UTF-8 sources, not image pixels. Original image captions and mechanically measured dimensions may be evidence; do not replace the image with a Codex-authored visual summary or claim Claude saw it. Preserve the existing `{{ASSET:A1}}` substitution mechanism when a source establishes that mapping.

## Accept And Revise

For interactive HTML with preservation or comparison requirements, run `codex-artifact-integrity` with the original request through `--request-file`, primary evidence as requirements, the complete candidate and actual pre-change baseline. Static reports do not enter that review. After source comparison, pass only confirmed findings through the unedited receipt using `--integrity-review-file <receipt> --confirmed-finding-index <zero-based index> --edit-file <candidate>` with the same request and raw evidence. Requirements and baseline are hash-checked and transferred automatically. Without confirmed indices the editor does not start. Claude determines the bounded repair; Codex does not turn findings into correction instructions. Empty findings, rejected findings and unavailability do not trigger another call. Identical inputs reuse the saved receipt. The wrapper registers generated and revised HTML in the existing writer custody hook; direct Codex patches remain prohibited after user corrections too.

Claude checks information selection, explanation order, weighting and source claims within the same authoring call. Codex checks an observed source mismatch or rendered defect against the original request, without independently rewriting the report's editorial plan. Transfer exact source/candidate quotes or browser observations for a supported defect; do not inventory every possible qualification or reinterpret a prior assistant note as a requirement.

The private `.sources.json` sidecar keeps source IDs stable when files are reordered or new evidence is added. Retain it with the working HTML; it is execution provenance, not part of the reader-facing upload. Existing IDs refer to the same source path across edits; content hashes still reflect actual source changes. Do not ask Claude to renumber unchanged sources or rewrite metadata merely because the invocation order changed. An artifact predating this sidecar begins tracking from its first call; do not claim its unknown earlier source mapping was reconstructed.

Walk through the actual candidate using the original reader questions: identify the main answer and why it matters without opening implementation detail. If every section appears equally important, or the answer requires collecting fragments from technical prose, the hierarchy is not working. Technical detail belongs in the main flow when it changes that answer or is needed to perform the reader's task, not merely because it was investigated. For a reader who needs to understand rather than implement, distinguish the mechanism and its material feasibility boundary from implementation inventories and detailed alternative analyses. Check the visible explanation rather than accepting `REPORT-META` as proof. For a comparison, verify the same criteria and scenario across alternatives; for a workflow, follow an actual case through waiting, action and outcome; for results, verify the stated meaning of the observations. In a diagram, point to the visual distinction that explains the claimed difference or behavior: naming it inside a box is insufficient. When narrow widths are in scope, check the same relationships, not merely fitting text.

In that same walkthrough, answer a representative reader question from the rendered report alone, then compare the answer with the source. Use the intended reader's background without assuming they know the chat. For Japanese technical documents, also read the title and headings by themselves and check where the reader would look for the answer. Use the table of contents if present. If the answer requires missing context or an ambiguous Japanese subject, label or comparison baseline, record the visible location and what the reader cannot determine. Send verified gaps to Claude through the existing revision path.

Run visual QA under `codex-frontend-ui` at the intended viewing size. Add mobile layout work and narrow-width QA only when the request or established viewing context includes phone use. For desktop reading or presentation, do not add mobile checks or responsive revisions solely because the deliverable is HTML; an unspecified device does not create a mobile requirement. Inspect hierarchy, density, wrapping, overflow, contrast, whether the reader can distinguish the decision from reference material, and whether diagrams or comparisons explain the consequence rather than merely label components. A factually complete page that requires the reader to extract the hierarchy from long prose is not accepted.

Claude owns the final spacing and alignment corrections; Codex only inspects them. For reports that use cards, grids, diagrams or repeated layout tracks, preserve Claude's clean candidate and create a temporary QA copy or screenshot overlay that exposes component bounds, intended content insets, row and column tracks, and any baseline guides needed for multi-line labels. Render the overlay at the intended viewing size and any narrow widths already in scope and inspect the complete page and enlarged dense regions. Do not ask Claude to produce the QA overlay, and never publish or adopt it. Send observed defects to Claude, then inspect the corrected candidate again. The generic UI skill's instruction to correct a clean candidate does not grant Codex report-editing authority here.

For feedback affecting purpose, information hierarchy, comparison basis, explanation order, primary visual model, density or several sections, inspect the complete artifact for the affected relationships; this does not itself require whole-report regeneration. Preserve the original purpose, known reader background and effective explanations unless the requested correction changes them. A request for more concrete content is not a request to replace diagrams with prose or tables. Verify consistency across the affected title, first viewport, narrative, diagrams and conclusion, and reconcile source status when the feedback concerns outdated content.

All editorial revisions return to Claude through `--edit-file`. Keep a bounded correction bounded: supply the user's exact feedback and raw evidence of the verified error. Do not turn the observation into proposed copy, a replacement outline or a new brief. Direct file access does not authorize redesigning unaffected sections. For a user-requested structural restart, supply the original request and relevant sources rather than treating the rejected artifact as the required baseline. Check the actual diff against the correction and original purpose. Do not restore Codex-preferred sentences or layouts after inspection.

On wrapper timeout, invalid HTML or non-zero exit, report the route as unavailable together with the wrapper's bounded, redacted diagnostics. Do not retry automatically, switch models or fabricate Claude output.
