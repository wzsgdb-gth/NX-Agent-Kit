# DimSift · CAD PDF Inspection & Tolerance Analysis

[TKSBG](https://github.com/TKSBG/DimSift) and DimSift contributors · [Project and license](AUTHORS.md) · [Cite DimSift](CITATION.cff)

**Does that leader actually cross a digit, or does it pass through the gap?** DimSift checks every page of a vector PDF on your machine. Click a finding to zoom straight to the dimension, deviation or note on the plotted sheet.

[**Layout and section walkthrough**](docs/view-planning.md#layout-and-section-review) · [**Find four clashes on a flange**](https://tksbg.github.io/DimSift/?lang=en#flange/before) · [**Try the clearance calculator**](https://tksbg.github.io/DimSift/tolerance.html?lang=en#fit) · [**Download for Windows, source & skills**](https://github.com/TKSBG/DimSift/releases/latest) · [简体中文](README.zh-CN.md)

[![Explore four ZWCAD Mechanical drawings, inspect the original marks and compare the revised sheets](docs/assets/dimsift.gif)](https://tksbg.github.io/DimSift/?lang=en#flange/before)

**Why do two views clash when their outlines are 44 mm apart?** Their annotation boxes overlap by 8 mm. [Compare two layouts](docs/view-planning.md#layout-and-section-review), then use the link STEP file to recover two counterbore edges missed by a plane intersection alone.

| What would you like to do? | Start here |
|---|---|
| Check your own PDF and keep an evidence trail | [Local installation and CLI](#check-your-own-drawing) |
| Read an A3 section, rotate the solid and compare the shop cards | [Four worked drawings](#what-can-you-read-from-the-print) |
| Find a combination that jams an assembly and compare fixes | [Eight tolerance tools](#from-nominal-clearance-to-interference) |
| Review a layout, section, datum setup or machining allowance | [Five agent skills](#five-independent-review-skills) |
| Generate drawings from STEP and trace dimensions to first article records | [Mechanical Engineering Drawing skill](https://github.com/TKSBG/GB-Mechanical-Skills) |

## What can you read from the print?

Open the [interactive example](https://tksbg.github.io/DimSift/?lang=en#flange/before). Hide **Marks** and try to spot the problem first. Select an entry to zoom in, then switch to **Plot B** and check that the original requirement is still legible. Switching parts keeps the current view.

| Part and 3D preview | Reading challenge | Plot A → B hits | Files |
|---|---|---:|---|
| [DS-001 · Flange sleeve](https://tksbg.github.io/DimSift/?lang=en#flange/model) | What does the bolt circle tell you about hole position relative to A? | [4](examples/flange/before.pdf) → [0](examples/flange/after.pdf) | [STEP](examples/flange/flange.step) · [Cards](examples/flange/workshop.pdf) |
| [DS-002 · Hollow spindle](https://tksbg.github.io/DimSift/?lang=en#spindle/model) | Which groove wall is 35 mm from the end? How long is the adjacent land? | [4](examples/spindle/before.pdf) → [0](examples/spindle/after.pdf) | [STEP](examples/spindle/spindle.step) · [Cards](examples/spindle/workshop.pdf) |
| [DS-003 · Fixture plate](https://tksbg.github.io/DimSift/?lang=en#plate/model) | How can a slot marked 30 be 46 mm long? | [3](examples/plate/before.pdf) → [0](examples/plate/after.pdf) | [STEP](examples/plate/plate.step) · [Cards](examples/plate/workshop.pdf) |
| [DS-004 · Twin-bore link](https://tksbg.github.io/DimSift/?lang=en#link/model) | Which bore gets the larger counterbore? Which face sets both depths? | [4](examples/link/before.pdf) → [0](examples/link/after.pdf) | [STEP](examples/link/link.step) · [Cards](examples/link/workshop.pdf) |

The four deliberately flawed A sheets produce **15 overlapping object pairs**. A single line can hit both a diameter and a separate tolerance object. All four revised B sheets have zero detected line/text and text/text collisions.

<details>
<summary>Reveal the four flange clashes and the question left open after redrafting</summary>

The [A report](examples/flange/before.json) shows strokes across 22±0.05, Ø146±0.05 and Ø52H7. The through-hole and counterbore notes overlap each other. For the first hit, a 0.25 mm horizontal stroke at paper Y = 261.3 mm shares 313 dark pixels with the 22±0.05 label in the supplied 480 dpi run.

The [B report](examples/flange/after.json) clears all four. An [independent reading of B](docs/blind-review.md) still leaves an acceptance question open. The Ø146±0.05 callout controls the bolt-circle diameter. The print gives no positional tolerance frame for the eight holes relative to A. Assembly needs, datum choices and inspection methods must be established separately.

[Reading notes on the other three parts](docs/case-review.md) cover groove walls, arc centres, counterbore directions and derived lengths. Each training part comes with blank process and first article forms.

</details>

For an offline tour, extract the source ZIP and open [demo.html](demo.html) and [tolerance.html](tolerance.html). No Python installation is needed for the tour. Only the model view needs WebGL 2. The plots are in Chinese, with English and Chinese viewer controls. The website presents prepared examples. Use the local checker for your own drawings.

## Check your own drawing

**Windows offline ZIP.** Install CPython 3.12 x64, extract the whole bundle into a writable folder and run `install.cmd`. Drag one trusted PDF onto `review.cmd`, or double-click it for the flange A example. Each run creates a new directory under `reports` and opens the viewer in Chinese with an English switch. See the [Windows guide](packaging/windows/START.txt) for unattended use and removal.

**From source.** Use a Python 3.10+ virtual environment in the repository root. Run each check separately. The first inspection deliberately exits `1`. The second exits `0`.

```sh
python -m pip install .
dimsift inspect examples/flange/before.pdf --html review.html --json review.json
dimsift inspect examples/flange/after.pdf --html revised.html --json revised.json
```

Open `review.html` to change pages, toggle marks, switch languages and zoom. Substitute your project PDF and quote paths containing spaces. Both output flags are optional. Existing reports are protected unless you pass `--force`. Use `--lang zh` to open in Chinese, or `python -m dimsift inspect` when the console script is unavailable.

| Exit | What to do |
|---:|---|
| 0 | No confirmed ink overlap in the inspected content. Continue with the engineering review. |
| 1 | Examine the marked object pairs and decide which interfere with reading. |
| 2 | Correct an input, invocation or output error and rerun. |
| 3 | Coverage is incomplete. Check page warnings even when hits exist. |

## How DimSift distinguishes a hit from a near miss

1. **Read the objects.** The [detector](dimsift/engine.py) extracts text objects, individual character boxes and stroked paths with PDFium. It composes transforms for nested forms, samples curves as segments and accounts for changes to stroke width under scale and shear.
2. **Find plausible intersections.** Test each stroke against text bounds, then clip against character boxes expanded by half the stroke width. For two text objects, check pairs of character boxes before rendering.
3. **Check the actual strokes.** Isolate each candidate object in a private, unsaved document and render both crops on the same pixel grid. Count a shared pixel only where both grayscale values are below 196. The default is 480 dpi, adjustable with `--dpi` from 180 to 1600. Resolution, fonts and plotting settings can change the result.
4. **Keep the evidence.** The [HTML report](dimsift/report.py) embeds sheet previews. JSON records the input SHA-256, pages, text bounds, path coordinates, direction, shared pixels and estimated ink area. Inspect `near_glyph` and `in_text_gap` separately. For text/text hits count only `cross_text_pairs` entries with `ink_pixels > 0`.

Reported positions use **paper millimetres from the lower-left corner**. Markers point to the text box centre. Read the callout itself for the part dimension.

<details>
<summary>Extract character boxes, vector segments and warnings in Python</summary>

```python
from dimsift.engine import inspect_pdf

report = inspect_pdf("examples/flange/before.pdf", full=True)
for page, result in enumerate(report["pages"], 1):
    print(page, len(result["text"]), len(result["vectors"]), result["warnings"])
```

The HTML generator budgets 48 MB for embedded previews. Split larger files or export JSON alone.

</details>

**Coverage.** Export searchable text and vector strokes. Scans, outlined text, fill-only shapes, annotations and form fields may escape detection. Rotated pages skip the ink comparison. Object isolation can produce a different result from the final composite with white masks, transparency, clipping or unusual paint order. Check the original sheet. Local inspection needs no CAD licence, cloud service or AI model. Protect reports like the source drawings.

## From nominal clearance to interference

In the [assembly calculator](https://tksbg.github.io/DimSift/tolerance.html?lang=en#fit), a 30 mm housing, 22 mm insert and 7.90 mm shim leave a nominal 0.10 mm gap. Put the housing at its lower limit and the other two parts at their upper limits and the result is **29.95 − 22.02 − 7.95 = −0.02 mm**. The target is 0.02–0.18 mm.

| Three questions about the same assembly | Range in mm | Key assumption |
|---|---:|---|
| [Can any allowed combination jam?](examples/tolerance/stack.json) | −0.02 to 0.22 | Independent size intervals |
| [How could we share the tolerance budget?](examples/tolerance/allocate.json) | 0.02 to 0.18 | Housing ±0.04, shim ±0.02. Both margins are zero. |
| [What if we match existing parts?](examples/tolerance/witness.json) | 0.03 to 0.17 | Enforce 7.98 ≤ housing − insert ≤ 8.02 in actual pairing. |

Now try the [spindle stack](https://tksbg.github.io/DimSift/tolerance.html?lang=en#spindle). The right face locates the near groove wall. The land between the flange and the far groove wall is 206 − 86 − 24 − 7 − 35 = **54 mm**. Independent limits give **53.70–54.30 mm**. Changing only the overall tolerance to ±0.05 narrows that range to 53.75–54.25 mm. The drawing supplies no assembly limit for this derived length.

The browser calculates all four parts and the assembly exercise locally. Export `stack.json` to rerun a case in Python. The calculation module uses the standard library and rational arithmetic for linear comparisons. Supply an explicit numerical model for each calculation.

```sh
python -m dimsift.tolerance --list
python -m dimsift.tolerance examples/tolerance/stack.json --pretty
python -m dimsift.tolerance examples/tolerance/allocate.json --pretty
python -m dimsift.tolerance examples/tolerance/witness.json --pretty
```

[Eight algorithms and ten worked inputs](docs/tolerance.md) include the five additional checks below. A completed calculation exits `0` even if it finds a failed limit. Inspect the returned fields for feasibility, uncertainty and margins. Invalid input exits `2`. Results retain `release: false`.

| Tool | Principle |
|---|---|
| [fit](examples/tolerance/fit.json) | Subtract shaft limits from hole limits. Halve the minimum diametral clearance and positional diameter before budgeting other radial errors. |
| [measurement](examples/tolerance/measurement.json) | Compare a reading ± expanded uncertainty against closed specification limits. Partial overlap remains undecided. |
| [capability](examples/tolerance/capability.json) | Compute Pp/Ppk from overall sample variation. Cp/Cpk require within-process sigma and explicit statistical assumptions. |
| [datum](examples/tolerance/datum.json) | Build a constraint matrix from contact normals and moment arms. The example removes 3, 2 and 1 degrees of freedom in order. |
| [gdt](examples/tolerance/gdt.json) | Check datum order, diameter notation and sampled axis errors. Also try [common-zone parallelism](examples/tolerance/parallelism.json) and [sampled flatness](examples/tolerance/flatness.json). |

**MCP.** Install `python -m pip install ".[mcp]"`. Point a stdio client to that Python interpreter with arguments `["-m", "dimsift.tolerance.mcp"]`. Prefix each tool name with `tolerance_`, for example `tolerance_stack`. The example below shows the arguments for `tolerance_stack`. All eight tools take inline input. Use the CLI or Python API for PDF inspection.

```json
{"data":{"variables":{"depth":[12.1,12.2],"height":[12,12.05]},"terms":{"depth":1,"height":-1}}}
```

## Five independent review skills

Copy a complete subfolder from [skills](skills) into your agent's skill directory, such as `~/.codex/skills/`. Keep its assets and scripts together, check for an existing copy and start a fresh session. For PDF checks ensure the agent can run `dimsift`. Verify your agent host's data policy before sharing a drawing.

| Skill | A practical assignment |
|---|---|
| [drawing-review](skills/drawing-review/SKILL.md) | Compare revisions. For each vanished hit, check whether the original deviation also disappeared. |
| [blind-drawing-review](skills/blind-drawing-review/SKILL.md) | Give an independent reader only the visible sheets and [blank form](skills/blind-drawing-review/assets/blind-read.en.md). Lock their reading before revealing the model and recording [discrepancies](skills/blind-drawing-review/assets/discrepancies.en.md). |
| [view-planning](skills/view-planning/SKILL.md) | Check first- or third-angle alignment, detail references, reserved space and coverage of a supplied dimension list. Extract a single-solid STEP section and retained-body projection. |
| [tolerance-review](skills/tolerance-review/SKILL.md) | Reconstruct the worst case and record the assumptions behind allocation, locating contacts and sampled GD&T. |
| [machining-review](skills/machining-review/SKILL.md) | Use the [process worksheet](skills/machining-review/assets/worksheet.md) to check stock, coordinate changes and inspection coverage. |

<details>
<summary>Run layout, stock, setup and STEP checks</summary>

```sh
python skills/view-planning/scripts/plan_views.py skills/view-planning/assets/proposals.json
python skills/machining-review/scripts/allowance.py skills/machining-review/assets/allowance-fail.csv
python skills/machining-review/scripts/setup.py skills/machining-review/assets/setup.json
```

The first command identifies a missing hole diameter in the crowded layout and recommends `aligned`. The second deliberately returns 1. The B1 external diameter has (32.60 − 32.00) ÷ 2 − 0.05 = **0.25 mm** available per side, 0.05 mm short. The third checks a rigid transform and handedness against five corresponding points.

```sh
python -m pip install ".[geometry]"
python skills/view-planning/scripts/section_hlr.py examples/spindle/spindle.step --origin 0 0 0 --normal 0 -1 0 --right 1 0 0 --out section.json
python -m tools.verify_flange
python -m tools.verify_cases --self-test
```

Open CASCADE separates plane intersections from visible and hidden edges of the retained body. This helps find missing shoulders and hole bottoms behind the cut. The [flange verifier](docs/geometry.md) compares 21 circles and 27 B-B spans per sheet. The [other three cases](docs/case-geometry.md) include 16 deliberate changes in memory, shifting holes, deleting lines and flipping semicircles. Both verifiers rely on the supplied view locations, line weights and scales. Define your own comparison rules for other drawings.

</details>

## Related projects

[GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills) connects STEP projections, DXF drawings, process plans and first article records. [ZWCAD Mechanical MCP](https://github.com/TKSBG/zwcad-mechanical-mcp) reads supported native DXF annotations. [EngGate](https://github.com/TKSBG/EngGate) manages on-demand stdio servers on Windows. DimSift runs independently.

**Training examples only.** Legibility, sampled calculations and model comparisons cannot establish drawing completeness, standards compliance or approval for manufacture.

[Contributing & tests](CONTRIBUTING.md) · [Apache-2.0](LICENSE) · Independent project, unaffiliated with ZWSOFT.
