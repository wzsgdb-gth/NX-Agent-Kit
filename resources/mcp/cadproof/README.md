# Cadproof

**A Rust CLI and MCP server for parametric CAD, KiCad layouts and STEP verification. AI agents can generate parts, revise dimensions and check the exported geometry.**

[![CI](https://github.com/aishasalim/cadproof/actions/workflows/ci.yml/badge.svg)](https://github.com/aishasalim/cadproof/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/aishasalim/cadproof)](https://github.com/aishasalim/cadproof/releases/latest)
[![MIT](https://img.shields.io/badge/license-MIT-26796b)](LICENSE)

[![Raspberry Pi Pico enclosure generated around the manufacturer’s STEP model](docs/pico.png)](docs/pico.md)

[Quick start](#quick-start) · [Examples](#examples) · [Benchmarks](#benchmarks) · [Verification](#verification) · [Documentation](#documentation)

## Quick start

With Node.js and Claude Code 2.1.275 or newer, run this in Claude Code.

```text
/plugin install cadproof-lite --marketplace aishasalim/cadproof
```

Approve the plugin, restart Claude Code in a trusted project and try these two prompts.

> Make a 90 × 60 × 3 mm mounting plate with four M3 holes inset 5 mm. Save it as STEP.

> Widen it to 110 mm. Keep the bolt pattern centered so it still fits the same mount. Save a second file and check both.

The holes should stay **80 × 50 mm apart**. The distances from the hole centers to the left and right edges grow from 5 to 15 mm. Cadproof reads the exported plates back to check hole count, centers and diameters.

Lite bundles the released engine for plates and STEP checks. The Pico enclosure uses the [full source build with CadQuery](docs/pico.md#build-it). [Other installation options](docs/install.md)

## Examples

### Will the USB cable still fit?

Cadproof imported Raspberry Pi’s Pico R3 STEP model and rebuilt the case through **15 scripted edits**. It preserved the mounting pattern and rejected seven deliberately broken variants, including a [blocked plug path](docs/pico-collision.png). Physical fit remains untested.

[Build and revise the case](docs/pico.md) · [Tray STL](examples/pico/enclosure.stl) · [Lid STL](examples/pico/lid.stl)

### More designs

![Six generated parts including a mounting plate, ribbed bracket, spur gear, stepped shaft, header board and enclosure](docs/parts.png)

[Plate](examples/backplate.toml) · [Bracket](examples/bracket.toml) · [Gear](examples/gear.toml) · [Shaft](examples/shaft.toml) · [Board](examples/device.toml) · [Enclosure](examples/case.toml)

### From board to enclosure

The [four-wire adapter](examples/device.toml) defines the PCB, mounting holes, header positions and case dimensions in one file. The compiler routes the board, builds the tray and lid, and exports assembly instructions, a bill of materials and a verification report.

When you lower the lid too far, Cadproof [marks the conflict](examples/dimensions.svg). You can revise a saved build and compare the result with the original. [Run the example](docs/design.md#compile-a-device) · [Watch the enclosure walkthrough](examples/walkthrough.gif)

## Benchmarks

### With and without Cadproof

Haiku, Sonnet and Opus each reviewed 12 engineering cases twice per condition. All three got every pass/fail decision right. Haiku missed one bearing-life calculation without tools. With Cadproof MCP, all 72 answers included the correct numbers within 0.1% of the references.

[Results by model and task](bench/checks/RESULTS.md) · [Prompts, usage and methodology](bench/checks/README.md)

### STEP generation

Three Claude models generated three plates and three stepped shafts using CadQuery expressions or Cadproof parameters. Each approach passed 54 of 54 attempts. Cadproof used **31–43% fewer output tokens** on these six designs.

![Haiku STEP exports and output token comparison across three runs](bench/geometry/comparison.svg)

| Claude 5.5 | CadQuery tokens | Cadproof tokens | Reduction |
|---|---:|---:|---:|
| Haiku | 8,780 | 4,985 | 43% |
| Sonnet | 2,523 | 1,697 | 33% |
| Opus | 2,177 | 1,502 | 31% |

Each export had to contain one valid solid with at least 99.9999% volume overlap against a reference (IoU). This measures digital geometry. The comparison covers model output only. Cadproof uses CadQuery for shafts.

[Method and raw replies](bench/geometry/README.md) · [Pass@1 and Pass@3](bench/geometry/RESULTS.md) · [Routing and revision tests](bench/paired/README.md)

## Verification

A shifted bolt pattern can have the right hole sizes and count. The source build can also [verify hole centers](docs/checks.md#check-a-bolt-pattern) against a drawing. In [14 STEP tests](bench/checks/RESULTS.md#step-defect-detection), specifying the target positions caught six additional defects and accepted all four valid plates.

Cadproof reads nominal hole and shaft diameters from STEP files. Supply tolerance classes to calculate ISO 286 fits. For example, the [sample part](tests/plate.step) has a 10 mm bore. An H7/g6 fit gives **5–29 µm of calculated clearance** if both parts meet their specified limits.

Actual clearance requires measurements of the manufactured parts. Review open checks before fabrication, including connector reach and KiCad design rules. [Checks and limitations](docs/checks.md)

## Documentation

[Installation](docs/install.md) · [Design guide](docs/design.md) · [Device compiler](COMPILER.md) · [Engineering checks](docs/checks.md) · [Local playground](docs/design.md#local-playground-and-tests) · [Contributing](AGENTS.md)

MCP Registry identifier — `mcp-name: io.github.aishasalim/cadproof`
