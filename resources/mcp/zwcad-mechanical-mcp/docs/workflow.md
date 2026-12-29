# Review a two-revision DXF case

[English overview](../README.md) · [中文说明](../README.zh-CN.md)

The server defaults to [four hand-written files](../zwcad_mechanical_mcp/examples). Each example below is a tool name followed by the JSON arguments to send via MCP. Coordinates use the model's XY system, Y up. The demo assumes one drawing unit per millimetre.

## 1. Find the native objects

Run `zwm_native_inspect`.

```json
{"dxf":"before.dxf","kind":"ZWMFCFRAME","offset":0,"limit":10}
```

Look for `F1`. Read its raw `code`, `value`, ordered `datums`, `base` and `leaders`. Empty leader groups are ignored. Each path begins at the arrow tip. Slot numbers in `ZWMSURFSYM` start at one and retain the positions of empty fields. Handle `A2` stores `Ra 1.6` in slot five.

Omit `kind` to page through all decoded annotations. Filter explicitly by `LINE` or `INSERT` for these records. The `counts` object also includes types for which no field decoder is available. The inspector reads the model-space `ENTITIES` section, excluding paper space, block definitions, title block attributes and nested insert geometry. It does not resolve layer visibility, viewports, scales or plotted text. A warning about missing native objects may mean a standard DXF, a proxy export or an exploded drawing.

## 2. Check the locating dimension

Call `zwm_dimension_graph` on each revision.

```json
{
  "dxf":"before.dxf",
  "requirements":[
    {"axis":"x","start":0,"end":32,"view":[[-1,-1],[81,21]],"layer":"ANNOTATIONS"},
    {"axis":"x","start":32,"end":40,"view":[[-1,-1],[81,21]]},
    {"axis":"x","start":0,"end":40,"view":[[-1,-1],[81,21]],"allow_chain":true}
  ],
  "tolerance":0.0001
}
```

| Span | A | B |
|---|---|---|
| 0 → 32 | missing | direct via D4 |
| 32 → 40 | direct via D2 | direct via D2 |
| 0 → 40 | missing | derived via D4 and D2 |

Only horizontal or vertical linear/aligned dimensions with XY extension origins (groups 13 and 14) are considered. Both origins must lie within the optional view rectangle. Each endpoint is projected onto the requested axis. Nearby stations are clustered within a numerical epsilon. Breadth-first search returns one shortest chain of handles. Verify the actual features in CAD when stations coincide.

`tolerance` controls coordinate and measurement comparison in drawing units. It has no relationship to permissible machining variation. A derived span only counts as covered with `allow_chain: true`. Hidden entities, literal text replacements without `<>`, missing group 42 and conflicting measurements are excluded. Check excluded records manually, especially scaled views, display overrides, basic dimensions and reference dimensions. Diameter, radius and ordinate records can appear in inventory but are outside the chain solver.

## 3. Verify the surface leader

Call `zwm_gdt_review`. Supply design intent independently of the drawing.

```json
{
  "dxf":"before.dxf",
  "rules":[{"handle":"F1","code":9,"value":"0.03","datums":["A"],
            "target":[[0,20],[80,20]],"inward":[0,-1]}]
}
```

The first arrow points up. Its tip is on the stipulated top surface, so the issue is `wrong_direction`. The direction is the unit vector from the second vertex to the tip. The dot product with the expected unit vector must be at least 0.999999. All leaders of the specified frame are checked against the same rule. Use `rules: []` for structural checks alone. Values use exact string comparisons, and numeric codes are native export fields. Confirm their meaning with the drawing author. Compound frames, datum systems, axis targets and modifiers require separate review.

For a proposed connection, call `zwm_gdt_plan`.

```json
{"tip":[56,20],"inward":[0,-1],"frame_xy":[92,28]}
```

The resulting vertices are `[[56,20],[56,28],[92,28]]`. Check clearance and orientation visually, then make any edits in CAD. The planner never changes a file.

## 4. Re-export and compare

Call `zwm_compare`.

```json
{"before":"before.dxf","after":"after.dxf"}
```

Look for added handle `D4` and changes to `base` and `leaders` on `F1`. Repeat the two checks using `after.dxf`. The comparison is meaningful only if handles remain stable. The two SHA-256 values identify the source bytes. Unsupported fields, manual drafting and printed visibility need separate inspection.

## 5. Discover local aliases

Call `zwm_catalog_find`.

```json
{"files":["demo.pgp","demo.h"],"query":"slot","limit":10}
```

The three fictional hits are `DEMO_SLOT_GAUGE`, `SlotGauge` and `inspectSlot`. For your own search, select up to 16 PGP or H/HPP/HXX text files of up to 2 MiB each inside the input folder. The parser tries UTF-8 then GB18030. It returns names and line numbers, including a conflict flag when one alias maps to several commands. Header matching is heuristic and can match macros or calls. No vendor catalog, source bodies or install paths ship in this repository.

## Limits and failure handling

- Choose a trusted, stable local folder. Never use an entire home directory or a shared folder with untrusted writers. The server restricts file extensions, rejects relative traversal, hidden path components and links below the root. Host permissions still apply.
- Export as UTF-8 text DXF. Binary data, invalid records, missing entity handles on decoded types and files without a complete `ENTITIES` section or `EOF` are rejected.
- The inventory returns up to 50 records per page, with up to 30 warning details. Each span returns the first 20 excluded records. Frame review and revision comparison return up to 100 details per list. Check totals before assuming a list is complete.
- The optional live count samples at most 250 entities by default. Increase `limit` to at most 5000. A partial sample sets `truncated` to true. An unsaved document or path mismatch refuses access.
- Audit exact string comparisons, layer status, native symbol layout, tolerances and printed readability before release. No tool here certifies a drawing against a standard.
