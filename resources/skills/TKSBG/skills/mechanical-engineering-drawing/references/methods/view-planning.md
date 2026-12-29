# Plan a sheet around what the reader must recover

1. Freeze the drawing revision and record projection, units, inner frame,
   title block, notes and the usable annotation space. Inventory independent
   dimensions and visible evidence for each feature. Derive this list from
   the design intent and solid before looking at the proposed annotation list.
2. Compare at least two plausible arrangements. Give each view its outline,
   the larger envelope including leaders, a unique ID and the dimensions it
   owns. Keep the main view easy to read. Enlarge a detail only enough to
   separate its geometry and labels. Preserve projection alignment.
3. Run [plan_views.py](../../scripts/plan_views.py) from this skill with Python 3.10+.

```sh
python scripts/plan_views.py assets/preflight/proposals.json
```

The [example](../../assets/preflight/proposals.json) omits `hole-dia` in one proposal, shifts
an end view and overlaps two reserved areas. The other proposal fits. All
coordinates are millimetres on paper from the **inner frame's lower left**.
`size` is model width and height. `at` is projected centre. `box` is
[xmin, ymin, xmax, ymax] including notes. `projection` is 1 or 3. `left`
means a view **from** the left. Give a `detail` a source reference and
`label_scale`. A `section` or `auxiliary` needs a trace and label under
this conservative check. The optional spacing threshold is a project choice.
The script prefers fewer views, less frame area and then fewer hints.
It only checks the supplied inventory. Diagnostics are in Chinese.

## Optional section witness

Install `cadquery-ocp>=7.9,<7.10` in an isolated environment. With a trusted
single-solid STEP file run [section_hlr.py](../../scripts/section_hlr.py).
Use a fresh output path and set the cutting plane to cross the solid.

```sh
python scripts/section_hlr.py spindle.step --origin 0 0 0 --normal 0 -1 0 --right 1 0 0 --out section.json
```

The normal points towards the observer. Up is normal cross right.
The output separates plane intersections from visible and hidden edges
of the retained body. Check shoulders, hole bottoms and edges behind
the plane against the plotted view. Sampling approximates curves. Inspect
tangent edges and seams manually. Section lining, conventionally uncut
features, offsets and local breaks require an explicit drafting decision.

交付时列出每个视图的独有信息、每项尺寸的归属、缺失或重复项及需回看原图的位置。
剖切交线与保留侧投影分开核对。输入的包络不能证明实际图面无碰撞，切线不能直接
当作可见棱边。最后用原比例输出复读尺寸、剖切索引、局部边界、中心线与粗糙度标注。
