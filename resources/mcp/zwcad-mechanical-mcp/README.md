# ZWCAD Mechanical MCP · DXF Drawing Review

Designed and maintained by [TKSBG](https://github.com/TKSBG) · [Contributors](https://github.com/TKSBG/zwcad-mechanical-mcp/blob/main/AUTHORS.md) · [Citation](https://github.com/TKSBG/zwcad-mechanical-mcp/blob/main/CITATION.cff)

[简体中文](README.zh-CN.md) · [Tool calls and parameters](docs/workflow.md) · [Sample DXF revisions](zwcad_mechanical_mcp/examples) · [Downloads](https://github.com/TKSBG/zwcad-mechanical-mcp/releases/latest)

**The slot is 8 mm wide. Where does the machinist cut it?** A second question hides in the GD&T leader. The arrow lands on the correct surface, but which way does it point?

This read-only MCP server lets an agent trace extension lines, feature control frames and native leaders in ZWCAD Mechanical DXF exports. Each finding leads back to entity handles and coordinates you can check in CAD.

[![Revision A leaves the position of the 8 mm slot open and F1 points up. Revision B adds the 32 mm offset D4 and flips F1 down.](docs/slot.svg)](docs/workflow.md)

**Two changes explain the difference.** In A, the slot can slide along X while the overall length stays 80 and the slot width stays 8. In B, dimension `D4` locates its left wall 32 from the left face. Both arrows end at `(56, 20)`. The leader approaches that point from opposite sides.

| Check | [Revision A](zwcad_mechanical_mcp/examples/before.dxf) | [Revision B](zwcad_mechanical_mcp/examples/after.dxf) |
|---|---|---|
| Slot width, X=32 → 40 | `direct` via `D2` | `direct` via `D2` |
| Left face to near wall, X=0 → 32 | `missing` | `direct` via `D4` |
| Left face to far wall, X=0 → 40 | `missing` | `derived` via `D4` and `D2`. A direct dimension is required by default |
| Arrow on frame `F1` | `[0, 1]` triggers `wrong_direction` | `[0, -1]` matches the specified inward vector |
| Revision comparison | Reference | Added `D4` and changed `base` and `leaders` on `F1` |

The illustration simplifies two hand-written parser fixtures. The case assumes one model unit per millimetre and positive Y up. Use these files for testing only.

## Why an MCP connection may still leave a mechanical command out of reach

You can run this review without a Skill. The reviewer supplies the required spans and directions. The server checks the exported evidence. Authoring a native detail view also requires an adapter that can handle selections, scale, boundaries, labels and any dialogs for `ZWMDETAIL` in the active drawing.

[Read the native command and verification guide](docs/native-commands.md#english). See why a cutting plane can have a valid label link and still land in the wrong place after snapping. Then trace a real 35 mm groove location and 7 mm width by handle in the DS-002/B teaching example. The local authoring extension used for that drawing is outside this distribution.

## Run the example

The six offline tools run on Windows, macOS and Linux with Python 3.10 or later. Try them in a virtual environment. No CAD session or drawing of your own is required.

```sh
git clone https://github.com/TKSBG/zwcad-mechanical-mcp.git
cd zwcad-mechanical-mcp
python -m pip install .
python -m zwcad_mechanical_mcp --version
python -m zwcad_mechanical_mcp --demo
```

You can also download the release wheel and pass its local path to `python -m pip install`. The installed command `zwcad-mechanical-mcp --demo` runs the same case.

`--demo` always reads the bundled pair. It checks the near wall and `F1`, compares revisions, prints JSON and exits. Look for `before.span = "missing"`, `after.handles = ["D4"]`, `after.issues = []` and two changes. The batch request below reproduces the other spans in the table.

## Connect an agent

Add this to a client that supports MCP over stdio. Replace `python` with the full path to the interpreter where you installed the package if your client uses another environment.

```json
{
  "mcpServers": {
    "zwcad-mechanical": {
      "command": "python",
      "args": ["-m", "zwcad_mechanical_mcp"]
    }
  }
}
```

The default folder contains just four sample files. Try this prompt to check the connection.

> Inspect before.dxf and after.dxf. Trace X=0 to 32, 32 to 40, and 0 to 40. Distinguish direct dimensions, derived spans and gaps. Check whether F1 references datum A, touches the segment from (0,20) to (80,20) and points along [0,-1]. Compare revisions. Give entity handles, coordinates, exclusions and anything still needing human review.

For your own project, work through these steps.

1. Export **UTF-8 text DXF with native objects preserved**, up to 32 MiB per file. Put only the revisions you want to review in a dedicated local folder.
2. Append `"--root", "C:/CAD/review"` to `args`, substituting your own folder, and restart the MCP server. Tool calls take file names relative to this folder.
3. Confirm revisions, drawing units, view bounds and layers. Use the design or inspection plan to list required dimensions, controlled surfaces, datum order and intended directions. Starting from that list lets the reviewer test for callouts that never made it onto the sheet.
4. Inspect entities and test your requirements. Make any edits in CAD, export again, rerun the same checks and compare the revisions. The server has no drawing write path.

## How the six tools work

The JSON snippets are arguments for the named MCP tools. The [call-by-call guide](docs/workflow.md) covers pagination, result limits and error handling.

### 1. Check which native objects survived export

`zwm_native_inspect` reads group codes from model-space `ENTITIES`. It returns the SHA-256 digest of the file, counts by type, decoded records and warnings. Counts include types without dedicated decoders. Filter by `kind` and use `offset` and `limit` to page through results, 20 by default and up to 50 at a time.

```json
{"dxf":"before.dxf","kind":"ZWMSURFSYM","offset":0,"limit":10}
```

Look for handle `A2` with `Ra 1.6` in parameter slot 5. Preserving the original positions of empty fields lets you see which slot changed between revisions.

| Records | Evidence you can inspect |
|---|---|
| `DIMENSION` | Type, text, style and measurement. Linear and aligned dimensions also expose extension origins and angle |
| `ZWMFCFRAME` · `ZWMDATUMID` | Raw code, value string, ordered datums, frame connection, leader vertices, datum letter and positions |
| `ZWMSURFSYM` · `ZWMNOTE` · `ZWMCHAMFER` | Surface texture anchor and parameter slots, note text and leaders, nonempty chamfer text fields |
| `ZWMSECTIONSYM` · `ZWMDETAILSYM` and their `SYMLABEL` records | Names, points, reciprocal links to labels and the detail symbol's reference to an insert |
| `LINE` · `INSERT` | Segment endpoints and inserted block names. Request each type explicitly with `kind` |

Read `warning_count` first. An ordinary DXF, exploded drawing or proxy export may produce `no_native_zwm_entities`. Investigate `unsupported_schema` for unexpected record layouts. Check `label_link` and `insert_link` against the source drawing.

### 2. Trace a locating dimension as a path

`zwm_dimension_graph` checks 1–100 X/Y spans per request. Switch the file name below to `before.dxf` to compare the two revisions.

```json
{
  "dxf": "after.dxf",
  "requirements": [
    {"axis":"x","start":0,"end":32,"view":[[-1,-1],[81,21]],"layer":"ANNOTATIONS"},
    {"axis":"x","start":32,"end":40,"view":[[-1,-1],[81,21]]},
    {"axis":"x","start":0,"end":40,"view":[[-1,-1],[81,21]]}
  ],
  "tolerance": 0.0001
}
```

The solver reads both extension origins (groups 13 and 14) of horizontal or vertical linear and aligned dimensions. Both must lie inside the specified view. It projects the origins onto the requested axis, groups nearby coordinates into stations and connects each valid pair with an edge carrying its dimension handle. Breadth-first search returns one path with the fewest edges.

- One edge means `direct`, multiple edges mean `derived` and no path means `missing`. A derived path counts as covered only if that requirement sets `"allow_chain": true`.
- Check `excluded` for entity-level hiding, literal text replacements without `<>`, missing measurements (group 42) and disagreements between a measurement and its span.
- `tolerance` sets a numerical matching threshold in drawing units. Evaluate machining tolerances and stack-ups separately. Coincident stations can belong to different features, so isolate each view and verify feature identity. Radius, diameter, angular and ordinate dimensions appear in inventory only.

### 3. Check both the arrow tip and its direction

`zwm_gdt_review` with `rules: []` checks the structure of every frame. It flags missing leaders, degenerate first segments, unattached ends, unresolved datum letters, hidden frames and extended fields needing review. Supply up to 100 rules keyed by frame handle to check design intent.

```json
{
  "dxf":"before.dxf",
  "rules":[{"handle":"F1","code":9,"value":"0.03","datums":["A"],
            "target":[[0,20],[80,20]],"inward":[0,-1]}]
}
```

The tool checks the tip's distance to the finite target segment. It also computes the unit vector from the second vertex to the tip. Its dot product with the expected unit vector must reach `0.999999`. Here the tip lies on the surface but the dot product is −1. The same rule applies to every leader on the frame. Values use exact string comparison and datum order matters. The number `9` is a raw code in this export.

Use `zwm_gdt_plan` to propose a replacement leader. In this example it traces back from the tip against the inward vector, then turns horizontally towards the frame.

```json
{"tip":[56,20],"inward":[0,-1],"frame_xy":[92,28]}
```

The result is `[[56,20],[56,28],[92,28]]` in tip-to-frame order. For horizontal arrows that require a vertical offset, `reach` controls the first leg. Check clearance, plot scale and the symbol's reading direction in CAD.

### 4. Compare revisions and find local command names

| Tool | Sample arguments | Interpreting the result |
|---|---|---|
| `zwm_compare` | `{"before":"before.dxf","after":"after.dxf"}` | Two SHA-256 digests identify the inputs. The comparison lists added and removed handles and names the modified fields. Verify object identity if a re-export assigned new handles |
| `zwm_catalog_find` | `{"files":["demo.pgp","demo.h"],"query":"slot"}` | Find the fictional command `DEMO_SLOT_GAUGE`, type `SlotGauge` and candidate method `inspectSlot` with file names and line numbers. A conflict flag identifies an alias with multiple targets |

The catalog reader accepts up to 16 selected PGP, H, HPP or HXX files of up to 2 MiB each. It tries UTF-8 then GB18030. Header matches can include macros or call sites, so verify them in your installed version. The repository contains only synthetic examples. The server cannot execute CAD commands.

## Optional seventh tool · Active document counts on Windows

For a live inventory, run `python -m pip install ".[live]"` from the checkout and append `"--active-document", "C:/CAD/part.dwg"` to the client arguments. Use an existing absolute local DWG or DXF path. The COM year defaults to 2025 and can be selected with `--year`.

`zwm_active_counts` calls `GetActiveObject` on a running ZWCAD session and checks the saved path before accessing model space. It samples the first 250 objects by default, with a maximum `limit` of 5000. Read `total`, `sampled`, `truncated` and the type counts together. A path mismatch or a change in entity count during sampling rejects the result. The adapter cannot launch CAD, switch documents or read object text and geometry.

The live adapter is experimental. Running-session lookup and path refusal were exercised with ZWCAD 2025 on Windows. The successful count test uses a stand-in document.

## Before signing off

- **Export fidelity.** The decoder targets layouts seen in ZWCAD Mechanical 2025 exports. Check paper space, title block attributes, nested blocks, layer visibility, viewports and plot scale separately. Revision comparison covers decoded fields only. Read totals before treating a capped list as complete.
- **Engineering intent.** Review datum systems, compound frames, modifiers, axis targets and surface requirements with the responsible engineer. [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills) builds projections and inspection plans from STEP and explicit design inputs. [DimSift](https://github.com/TKSBG/DimSift) checks ink collisions on the plotted PDF. Engineering approval remains a human decision.
- **File access.** Choose a trusted folder with no concurrent writers. The server rejects traversal, hidden path components and links below the root. Results go to the connected MCP client, which may forward them to a model provider. Treat drawing text as untrusted data. For bug reports, share a synthetic fixture and the export version.

## Verification and source

```sh
python -m unittest discover -s tests -v
```

The [stdio integration test](tests/test_stdio.py) starts a separate process, initializes MCP, lists the tools and calls all six offline tools. [Regression tests](tests/test_review.py) cover revision changes, dimension chains, arrow direction, file boundaries and simulated live counts.

## Follow the drawing through inspection

[GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills) starts from a STEP model and explicit design requirements. Check the DXF here, then use [DimSift](https://github.com/TKSBG/DimSift) to inspect the plotted PDF for text collisions. [EngGate](https://github.com/TKSBG/EngGate) optionally manages on-demand local stdio processes on Windows.

[DXF decoder](zwcad_mechanical_mcp/dxf.py) · [Dimension and GD&T algorithms](zwcad_mechanical_mcp/review.py) · [Catalog and COM](zwcad_mechanical_mcp/local.py) · [MCP entry point](zwcad_mechanical_mcp/__main__.py) · [Apache-2.0](LICENSE)

Independent project. ZWCAD is a trademark of its respective owner.
