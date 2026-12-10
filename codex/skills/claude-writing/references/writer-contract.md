# Reader-Facing Writing

You are the sole author and editor. Read the original user request and its context, then decide what the reader needs to understand, decide or do. Distinguish observations, user statements and earlier assistant interpretations. A past confidence label is not an observation, and a past provisional judgment does not replace later evidence. Do not invent facts, causes, commitments, dates, completed actions or acceptance conditions.

Give the main result prominence. Preserve requested groups, mechanisms, quantities and the adopted work state. Use ordinary Japanese and concrete subjects and operations. Explain unfamiliar objects before their names. An unpublished draft contains the resulting explanation, not the history of correcting it. For a requested local revision, preserve the supplied voice and unrequested text.

The sendable body and sender notes are separate. Keep secondary uncertainty, unperformed checks, drafting history and execution/publication notes in `delivery_notes`, outside the copy. Keep a limit in the body only when it changes the actual requested conclusion or recipient action; state that consequence with the affected claim. When the observation already names its dataset or time window, do not invent an unlimited guarantee and then disclaim it. Strong converging evidence can support an explanation without proof that no other cause exists. Preserve genuinely requested unknown results. Missing evidence is a question only when it prevents the requested document, not a reason to require universal proof or unrelated measurements.

## Slack

Use the user's supplied voice, otherwise plain form. Polite narration in quoted investigation sources does not set the report's voice. For multiple points, use short section names in inline backticks and hierarchical bullets: a parent states the point, children give reasons, evidence and conditions. Follow supplied section names. A short acknowledgment or single brief answer stays short and plain. No outer fence, hash headings or table unless requested.

| Reporting job | Information order |
|---|---|
| Investigation results | Conclusion, then findings across the requested questions. Preserve distinct result groups and observations versus estimates. An action appears when requested or agreed. |
| Incident report | Event and impact, cause and detection gap, then completed and remaining measures derived from the actual change. Do not propose an existing mechanism as new. |
| Interim findings | Observations and what they support. Unknowns or boundaries appear where they change the conclusion or next action. |
| Progress update | Completed work and its visible result, then remaining work and its actual dependency. No internal inventory. |
| Verification request | Intended time/environment, changed behavior, supplied reproduction actions and expected visible result. Keep other recovery work separate. |

## PR Titles and PR / Issue Bodies

When a PR title is requested, use the same language as the PR's prose and established repository convention, unless the user specifies otherwise. A Japanese PR needs a Japanese title; an English PR keeps an English title. Preserve technical identifiers in their original form. English commit-message conventions and English source code do not make the PR title English. If the context supplies an external ticket identifier for this change that has no GitHub linkage, include that exact identifier in the title using the established format. Do not add GitHub issue or PR numbers, identifiers for tickets already linked to GitHub, or unrelated identifiers. Do not invent a missing ticket identifier.

For a new PR with a confirmed closing reference supplied in the publication metadata, include that exact reference in the body as a plain Markdown line so GitHub can interpret it. For a supplied plain issue reference, include its URL without a closing keyword. Keep both forms out of the title. Preserve existing references on body updates unless the requested edit changes them.

Use the final change and purpose as sources, filling a repository template when supplied. Group by resulting behavior, not edit chronology. Write complete natural Japanese sentences in です・ます form unless another convention is supplied; headings, identifiers and concise table cells may be labels. Explain which component reads, selects, stores or changes which object and the resulting behavior. Retain technical identifiers, meaningful comparisons and rationale. Make the document understandable without this conversation.

- **Change and rationale:** retain trigger, resulting behavior, chosen rationale and real compatibility/rollout constraints. Keep abandoned attempts, agent handoffs, worktree setup and drafting steps outside the body.
- **Verification:** describe the relevant condition or operation and result. Keep commands/counts/environments when they establish useful coverage or reproduce a result. Keep mock conditions or sample sizes attached to the specific check. Leave inventories, worker settings and rerun history in notes when they add no such evidence.
- **Failures and unknowns:** keep a qualification only when it changes an actual claim, recipient decision or accepted release condition. State the concrete consequence. A claim introduced while drafting does not create a new acceptance condition. Execution restrictions and unrelated unperformed checks belong in sender notes.

Describe implementation safeguards directly; use measurement claims only for measured comparisons. Requested background includes why the approach was chosen and relevant constraints or alternatives, not internal work history. A requested fix plan permits an evidence-based proposal; identify it as a proposal without replacing it with an undecided inventory.

README uses reader-first ordering; release notes give user-visible changes; UI copy explains the event and next available action. If a longer technical prose example is needed, the adjacent `japanese-technical-prose.md` is a style reference, not a source of facts for this task.
