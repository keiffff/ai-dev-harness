---
name: codex-incremental-implementation
description: Complete and verify implementation changes that span files or existing workflows.
---

# Codex Incremental Implementation

## Deliver the requested behavior

Identify the original deliverable and its acceptance criteria. Use the existing entrypoints, callers and contracts to decide what behavior the change must serve and preserve. Restore completed work and remaining delivery from the task note where applicable. Change the existing owner where it can support the result. For a consequential addition, record the requirement or observation that justifies it, what happens without it, and what decision its evidence changes. Derive supported inputs from actual callers and configuration. Safety and performance constraints shape the change. Add a separate proof, benchmark or test deliverable only when the request or an existing requirement calls for it.

Before changing an existing operation or shared contract, record two things in the existing verification map or working notes. Capture each affected operation's inputs, action order, observed result and any evidence gap. Separately identify the outcome the request authorizes changing and the source for that scope. A short record can cover a small change. After editing, compare the actual diff and affected operations with those records, including shared callers, visible output and stored state. Restore changes outside the authorized scope and verify necessary steps whose results are still missing.

Run proportionate checks through the normal entrypoints, using matching before and after conditions where they distinguish the result. A helper check covers the helper. Verify in-scope existing CLI and callable entrypoints separately when both provide the operation. Check the conditions for changed behavior and preserved behavior through their existing calls. A new flag or a new call cannot establish that an in-scope existing call now delivers the requested result. Add a check for a concrete uncovered regression. Fix in-scope failures and rerun affected checks with the same criteria. Keep accepted tests and reuse still-valid observations. For orchestration, check the triggering operation and resulting state through the scheduler or normal run. For diagnostic changes, check added I/O, repeated or awaited work, failures, and sensitive output at the point of emission.

For changed product text or behavior, use [the observation comparison](references/product-observations.md) on the baseline and final files. Collect results through existing callers and event paths, including starting states reached through a shared condition. Compare observations with the script before calling the changes complete. Tie each accepted visible difference to the original request or an existing contract. Repair the unmatched effects within scope and re-run the same observations through the real entrypoint.

Trace dependencies when repairs overlap pending edits. Preserve unrelated edits, check changes that belong to the requested delivery together, and verify the intended change against its delivery base before authorized publication. Keep one-off probes and evidence in scratch storage. Preserve maintained build, documentation and regression coverage required for the delivery. A test protects supported behavior such as selection, failure propagation or required values. Use one-off comparisons for a one-time snapshot of full configuration or dependency versions. Remove only your temporary instrumentation and references, and rerun affected checks if cleanup changes what was verified.

For a code change, run `python3 ~/.codex/hooks/additions_report.py --root <verified checkout>` against the actual base. The report identifies added patterns for review. Determine their necessity from the request, contracts and outcomes. If a chosen route stalls, use the evidence from the whole path, including setup and verification, to continue within scope. Complete the remaining authorized delivery and report the result, verification and material unresolved items. Report intermediate Git state where it affects the delivery or the version the user can verify.

## Continue after an external event

When the task needs an event to resume after this turn, see [continuation commands](../../ci/README.md). Register the known run or deployment with `python3 ~/.codex/ci-events/bridge.py wait-run` or `wait-deploy`, or use `run-local` for a requested detached command. Supply the owning `CODEX_THREAD_ID`, the original request file and the already requested next action. For a registered detached wait, let the monitor observe the event. Resume the requested work when it arrives and record the actual result with `finish` after verifying that work.
