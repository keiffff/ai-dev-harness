# Compare actual product observations

Use this path for a change that affects an existing product's visible text, controls, state transitions, or persisted data. Start from the changed entrypoint and read its existing callers and event sources. Include the same operation when it starts from other reachable states, including states whose results the request leaves alone. Reuse the product's normal component and operation probes. Run the same probe against the baseline and against the current files before delivery. Capture what the user or caller can observe.

An observation file maps operation names to stable result fields. For example:

```json
{"Open an existing item": {"visible title": "Details", "is playing": false}}
```

Use stable operation names and compare matching starting conditions. Keep measured values that matter to the contract and normalize incidental values such as wall-clock timestamps before comparing. A missing operation or field will be reported as a coverage gap.

Run the comparer with the two observations:

```sh
python3 <skill-directory>/scripts/compare_observations.py before.json current.json
```

Use one `--require-operation` per named case in the verification plan, including cases where the result must stay the same. This reports a coverage gap even if both runs omit the same case. Verify that the result fields capture the behavior the plan names.

To check the final result, use `--accepted accepted.json` and one or more `--source` files containing the original request, accepted decision or existing contract. Each accepted difference names one operation and one result field, includes its exact old and new values, and cites an exact source excerpt. For example:

```json
[{"operation":"Open an existing item","field":"visible title","before":"Details","after":"Overview","source":"Rename Details to Overview"}]
```

Keep accepted changes as narrow as the request. An exact excerpt is a link to the evidence, and still needs to support the specific effect. Inspect `unmatched` and `coverage_gaps`, repair any dependency or behavior outside scope, and re-run the actual probe on the repaired files. Use the final result rather than an earlier passing run. A successful comparison covers the operations and fields the probes executed.
