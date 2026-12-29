# Review a tolerance model

## Establish the evidence

Keep the source drawing and measurement records intact. Identify the revision,
feature, units, functional limits and the direction that increases the output.
Separate callouts actually read on the drawing from assumptions and proposed
changes. Treat a missing limit, an unreadable symbol and an unknown alignment
as open questions. Never silently set an absent error allowance to zero.

## Run a local calculation

See `assets/tolerance` for working examples.
Write one UTF-8 JSON request per case in a working directory. This synthetic
example models a pocket depth minus two parts, in mm.

```json
{
  "tool": "stack",
  "data": {
    "variables": {"pocket": [9.9, 10.1], "plate": [7.9, 8.1], "pad": [1.8, 1.9]},
    "terms": {"pocket": 1, "plate": -1, "pad": -1},
    "limits": [0.05, 0.25]
  }
}
```

Run `python scripts/draw.py calc case.json`. If the tool is not
available, label any independent arithmetic as a manual check. The CLI exits
zero for a completed analysis even when a model exceeds its limits.

## Choose the model

- **stack** — use one variable per physical dimension. Combine repeated terms
  algebraically. Record both extreme combinations and re-evaluate their signs.
  Omit `limits` if no target is documented and report only the range and
  its contributors. Use **witness** only for documented linear relations. For an inconsistent
  constraint set, report infeasibility before discussing margins.
- **allocate** — hold the unweighted dimensions fixed. State which widths
  the proposal changes. Recalculate with achievable rounded manufacturing
  limits and check inspection resolution before recommending a revision.
- **fit** — enter hole and shaft diameter limits. Record whether eccentricity
  came from a diameter zone or a radial error. Deduct each effect once.
- **datum** — use nominal contact points and plane normals in locating order.
  Check redundant rows and remaining motions. Verify clamping separately.
- **gdt** — compare the printed datum order against an independently supplied
  functional frame. For position, use signed offsets in that frame and verify
  the diameter symbol. For parallelism distinguish separate from common zones.
  For flatness omit datums. Report symbol issues even if the samples fit.
- **measurement** — record the expanded uncertainty and decision rule. Preserve
  overlapping intervals as undecided. **capability** uses overall sample spread
  for Pp/Ppk. Request a documented within-process sigma and supporting evidence
  before interpreting Cp/Cpk.

## Report the decision path

Give each finding a feature identifier, a source, an equation or witness,
a margin and a next check. Distinguish unsupported assumptions from measured
deviations. Keep `release: false` visible. These checks cannot certify a
drawing, a manufacturing process or the unsampled portions of a surface.
