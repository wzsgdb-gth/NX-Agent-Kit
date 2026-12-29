use cadproof::{checks, mcp, model, step, SCHEMA};
use std::{path::Path, process::ExitCode};

const USAGE: &str = "cadproof: STEP inspection, ISO fits and engineering calculations

  cadproof compile <device.toml> <new-dir>  build a PCB, enclosure, BOM and checks
  cadproof revise <dir> <patch.toml> <new-dir> [--fix]  revise a saved device or STEP enclosure
  cadproof diff <old> <new>                 compare revisions, STEP files or boards
  cadproof components                       display component dimensions
  cadproof design|fix <spec.toml> <new-dir> generate hardware or repair screw clearances
  cadproof schema step_case                 print the STEP enclosure format
  cadproof schema design                    print the design format
  cadproof inspect <file.kicad_pcb>         extract outline, mounting holes and footprints
  cadproof drc|erc <board or schematic>      invoke kicad-cli
  cadproof plate <spec.toml> <out.step>     generate a four-hole mounting plate
  cadproof mcp                              serve the tools on stdio
  cadproof schema                           print the project format
  cadproof inspect <part.step>              list holes and shafts as JSON
  cadproof check <file.toml> [part.step]    print the JSON report
                                         exit 0 pass, 1 fail, 2 error, 3 incomplete";

fn design_result(report: serde_json::Value) -> u8 {
    let code = match report["verdict"].as_str() {
        Some("fail") => 1,
        Some("incomplete") => 3,
        Some("pass") => 0,
        _ => 2,
    };
    println!("{report:#}");
    code
}

fn run(args: &[&str]) -> Result<u8, String> {
    let print = |v: serde_json::Value| println!("{v:#}");
    match args {
        ["schema", "design"] => print!("{}", cadproof::design::FORMAT),
        ["components"] => print(cadproof::device::library()),
        ["diff", a, b] => print(cadproof::revision::diff(a, b)?),
        ["schema", "step_case"] => print!("{}", cadproof::design::STEP_CASE),
        ["schema", "device"] => print!("{}", cadproof::device::EXAMPLE),
        ["revise", base, patch, out, opts @ ..] if opts.is_empty() || opts == ["--fix"] => {
            let text = std::fs::read_to_string(patch).map_err(|e| e.to_string())?;
            let report = cadproof::revision::revise(base, &text, Path::new(out), !opts.is_empty())?;
            return Ok(design_result(report));
        }
        [cmd @ ("design" | "fix" | "compile"), spec, out] => {
            let text = std::fs::read_to_string(spec).map_err(|e| e.to_string())?;
            let result = cadproof::design::run(
                &text,
                Path::new(spec).parent().unwrap_or(Path::new(".")),
                Path::new(out),
                *cmd == "fix",
            )?;
            return Ok(design_result(result));
        }
        ["inspect", path] if path.ends_with(".kicad_pcb") => {
            print(serde_json::json!(cadproof::design::board(Path::new(path))?))
        }
        [cmd @ ("drc" | "erc"), path] => {
            let group = if *cmd == "drc" { "pcb" } else { "sch" };
            let input = std::fs::canonicalize(path).map_err(|e| e.to_string())?;
            let report =
                std::env::temp_dir().join(format!("cadproof-{}-{}", std::process::id(), cmd));
            std::fs::create_dir(&report).map_err(|e| e.to_string())?;
            let file = report.join("report.json");
            let result = std::process::Command::new("kicad-cli")
                .args([
                    group,
                    cmd,
                    "--exit-code-violations",
                    "--format",
                    "json",
                    "--output",
                ])
                .arg(&file)
                .arg(input)
                .status();
            let data = std::fs::read_to_string(&file);
            let _ = std::fs::remove_file(&file);
            let _ = std::fs::remove_dir(report);
            let code = result.map_err(|e| format!("kicad-cli: {e}"))?.code();
            println!("{}", data.map_err(|e| format!("KiCad report: {e}"))?);
            return Ok(match code {
                Some(0) => 0,
                Some(5) => 1,
                _ => 2,
            });
        }
        ["plate", spec, path] => {
            let text = std::fs::read_to_string(spec).map_err(|e| format!("{spec}: {e}"))?;
            let plate: cadproof::plate::Plate = toml::from_str(&text).map_err(|e| e.to_string())?;
            print(plate.generate(path)?);
        }
        ["mcp"] => mcp::serve().map_err(|e| e.to_string())?,
        ["schema"] => print!("{SCHEMA}"),
        ["inspect", path] => print(serde_json::json!(step::load(path)?)),
        ["check", path, cad @ ..] if cad.len() < 2 => {
            let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
            let cad = cad.first().map(|c| step::load(c)).transpose()?;
            let r = checks::run(&model::parse(&text)?, cad.as_deref())?;
            print(serde_json::json!(r));
            return Ok(match r.verdict {
                checks::Verdict::Pass => 0,
                checks::Verdict::Fail => 1,
                checks::Verdict::Incomplete => 3,
            });
        }
        _ => return Err(USAGE.into()),
    }
    Ok(0)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args.iter().map(String::as_str).collect::<Vec<_>>()) {
        Ok(code) => ExitCode::from(code),
        Err(e) => {
            eprintln!("{e}");
            ExitCode::from(2)
        }
    }
}
