# From engineering drawings to Siemens NX parts

[English home](../README.en.md) · [简体中文](../README.md) · [Install on Windows](../README.en.md#install-with-your-agent)

A plate with a misplaced hole can have exactly the right volume. The first example shows how a section check catches the error. The second shows what to inspect when one drawing combines stepped slots, undercuts and threaded holes.

## 01 · Finding a misplaced bore

![Six-step replay of a dimensioned plate, extrusion, bore, offset diagnosis, corrected PRT and verification](showcase/nx-drawing-to-prt.gif)

*Illustrated replay of a controlled test with a deliberately misplaced bore. The drawing is a dimensioned reconstruction. The measurements come from reopened NX parts. Timing is illustrative.*

### Try it with your agent

Use the standard MCP profile and the [modeling Skill](../v2/skills/nxak-modeling/SKILL.md). For this example, the lower-left corner of the top view is the origin. X runs right and Y runs up. All dimensions are in millimeters.

```text
Create a new Siemens NX part in the background. Use a 61 × 43 mm
rectangle extruded 17 mm along +Z. Cut one Ø16 through hole parallel
to Z at X34, Y21. Keep the lower-left corner of the base at (0,0,0).

Show me the dimensions and the planned operations first. Wait for
approval. Submit once, retain the job ID and reopen the saved PRT.
Check the hole center and diameter independently of the total volume.
Report measured values, any checks you could not perform and the PRT path.
If the result differs, keep the original and ask before rebuilding.
```

This prompt requests the correct geometry directly. To reproduce the negative test, change only the **first build** to X35, Y20.5 and keep the reference at X34, Y21. Keep the expected dimensions separate from the proposed model.

### Why a volume check misses the error

The hole stays inside the plate at either location. Removing the same cylinder therefore gives the same volume in both parts.

- **Volume** = 61 × 43 × 17 − π × 8² × 17 ≈ **41,172.947 mm³**
- **Center error** = √((35 − 34)² + (20.5 − 21)²) ≈ **1.118 mm**

At Z = 8 mm, inspect the remaining material along X and Y. For example, a line along X at Y = 17 crosses the intended bore at X ≈ 27.072 and 40.928 mm. These are calculated reference values. Matching volume alone tells you nothing about those intersections.

| Reopened PRT check | NX 1872.1500 | Designcenter 2612.1700 |
|---|---:|---:|
| Original volume (mm³) | 41,172.947 | 41,172.947 |
| Original section checks | 2 mismatches | 2 mismatches |
| Corrected volume (mm³) | 41,172.947 | 41,172.947 |
| Corrected section checks | 2 / 2 passed | 2 / 2 passed |
| Sampled projection edges | 16 / 16 passed | 16 / 16 passed |
| Original and corrected file digests | Matched | Matched |

The agent reviewed the proposed relocation against the reference and submitted a **separate job** for the corrected part. Each file matched its own recorded digest. The checks cover selected sections and edges only. They do not certify every surface, drawing annotation or tolerance.

## 02 · Three-slot disc with stepped undercuts

| Model preview | NX feature history |
| :---: | :---: |
| ![Three-slot disc with three radial grooves](showcase/three-slot-disc.png) | ![NX feature tree and the opened disc](showcase/nx-three-slot-disc.png) |

This NX 1872 background example used a dedicated NXOpen modeling script. The feature tree on the left of the NX screenshot shows the cylinders, extrusions and Boolean operations. Reproducing the full part requires the original section and hole details.

| Drawing feature | What to check after reopening |
|---|---|
| Blank | Ø80 mm × 20 mm overall, Ø18 mm center bore |
| Three radial slots | 0°, 120° and 240°. Inspect each slot at three heights. |
| Slot section | 12 mm lower width, 18 mm undercut, 16 mm neck |
| Thread callouts | Three each of M5 × 0.8, M6 × 1 and M8 × 1.25 |
| Reopened model | 60,019.224 mm³, 69 faces and 179 edges |

The 18 mm undercut is wider than the 16 mm opening. A top view alone can hide the wider cut. Use a section through each groove before accepting the model. All nine threads in this example are **symbolic NX threads**. The model does not contain helical thread geometry.

### Prompt for a similar drawing

```text
Read the attached drawing and cross-sections. List the blank dimensions,
slot widths by depth, bolt circles, thread pitches and hole depths.
Mark every missing dimension. Do not infer hidden cuts from the top view.

Show a plan for one slot, then its two 120-degree repetitions. Identify
which operations the installed NX tools support and stop at unsupported
features. After approval, work on a new part. Reopen it, section all
three grooves and distinguish symbolic threads from modeled threads.
```

[Drawing workflow](../v2/DRAWING771.md) · [Compound operations](../v2/COMPOUND.md) · [Tested configurations](../README.en.md#tested-configurations)
