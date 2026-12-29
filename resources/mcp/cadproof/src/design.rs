use crate::{pcb, plate::Plate, standards};
use serde_json::{json, Value};
use std::{
    fs,
    io::Write,
    path::Path,
    process::{Command, Stdio},
};
pub const FORMAT: &str = include_str!("design.toml");
pub const STEP_CASE: &str = include_str!("../examples/pico.toml");
pub fn board(path: &Path) -> Result<pcb::Board, String> {
    if path.extension().and_then(|s| s.to_str()) != Some("kicad_pcb") {
        return Err("expected .kicad_pcb".into());
    }
    pcb::read(&fs::read_to_string(path).map_err(|e| e.to_string())?)
}
fn diameter(s: &Value) -> Result<f64, String> {
    Ok(standards::clearance_hole(s.as_str().ok_or("expected screw size")?)?.1)
}
pub fn run(text: &str, base: &Path, out: &Path, fix: bool) -> Result<Value, String> {
    let parsed: toml::Value = toml::from_str(text).map_err(|e| e.to_string())?;
    let mut spec = serde_json::to_value(parsed).map_err(|e| e.to_string())?;
    let kind = spec["kind"].as_str().ok_or("missing kind")?.to_string();
    if kind == "device" {
        return crate::device::compile(spec, out, fix);
    }
    let mut fixes = vec![];
    if let Some(features) = spec.get_mut("features").and_then(Value::as_array_mut) {
        for (i, f) in features.iter_mut().enumerate() {
            if f["op"] == "hole" && f.get("screw").is_some() {
                let d = diameter(&f["screw"])?;
                if f.get("diameter").is_some() && f["diameter"].as_f64() != Some(d) {
                    fixes.push(
                        json!({"feature":i,"rule":"ISO 273 medium","from":f["diameter"],"to":d}),
                    );
                }
                f["diameter"] = json!(d);
            }
        }
    }
    if !fix && !fixes.is_empty() {
        return Err(format!(
            "conflicting screw diameters, use fix to generate corrected copy: {}",
            json!(fixes)
        ));
    }
    let normalized = toml::to_string_pretty(&spec).map_err(|e| e.to_string())?;
    let load = || board(&base.join(spec["board"].as_str().ok_or("missing board")?));
    let pcb = if matches!(kind.as_str(), "enclosure" | "backplate") {
        Some(load()?)
    } else {
        None
    };
    let path = out.to_str().ok_or("expected UTF-8 output path")?;
    fs::create_dir(out).map_err(|e| format!("need new output directory {path}: {e}"))?;
    let result = (|| -> Result<Value, String> {
        let mut report = match kind.as_str() {
            "pcb" => {
                spec.as_object_mut().unwrap().remove("kind");
                let data = pcb::blank(serde_json::from_value(spec).map_err(|e| e.to_string())?)?;
                let b = pcb::read(&data)?;
                fs::write(out.join("routing.svg"), pcb::overlay(&data, &b)?)
                    .map_err(|e| e.to_string())?;
                fs::write(out.join("board.kicad_pcb"), data).map_err(|e| e.to_string())?;
                json!({"board":b,"verdict":"incomplete","open":["Connectivity, manufacturing rules and DRC unchecked."]})
            }
            "backplate" => {
                if spec
                    .as_object()
                    .unwrap()
                    .keys()
                    .any(|k| !matches!(k.as_str(), "kind" | "board" | "thickness" | "screw"))
                {
                    return Err("unknown backplate option".into());
                }
                Plate::board_plate(
                    pcb.as_ref().unwrap(),
                    spec["thickness"].as_f64().ok_or("missing thickness")?,
                    spec["screw"].as_str().ok_or("missing screw")?.into(),
                    out.join("backplate.step").to_str().unwrap(),
                )?
            }
            _ => {
                let screw = spec.get("screw").map(diameter).transpose()?;
                let request = json!({"spec":spec,"out":path,"base":base,"pcb":pcb,"clearance_diameter":screw,"min_clearance":spec.get("screw").and_then(Value::as_str).map(standards::clearance_hole).transpose()?.map(|v|v.0)});
                let mut cmd = Command::new(
                    std::env::var_os("CADPROOF_PYTHON").unwrap_or_else(|| "python3".into()),
                );
                let mut child = cmd
                    .args(["-I", "-c", include_str!("hardware.py")])
                    .stdin(Stdio::piped())
                    .stdout(Stdio::piped())
                    .stderr(Stdio::piped())
                    .spawn()
                    .map_err(|e| format!("set CADPROOF_PYTHON: {e}"))?;
                child
                    .stdin
                    .take()
                    .unwrap()
                    .write_all(request.to_string().as_bytes())
                    .map_err(|e| e.to_string())?;
                let output = child.wait_with_output().map_err(|e| e.to_string())?;
                if !output.status.success() {
                    return Err(String::from_utf8_lossy(&output.stderr).trim().to_string());
                }
                serde_json::from_slice(&output.stdout).map_err(|e| format!("CAD backend: {e}"))?
            }
        };
        report["fixes"] = json!(fixes);
        report["output"] = json!(path);
        let mut saved = toml::from_str::<toml::Table>(&normalized).map_err(|e| e.to_string())?;
        let abs = |v: &mut toml::Value| -> Result<(), String> {
            if let Some(s) = v.as_str() {
                *v = toml::Value::String(
                    base.join(s)
                        .canonicalize()
                        .map_err(|e| e.to_string())?
                        .to_string_lossy()
                        .into_owned(),
                )
            }
            Ok(())
        };
        if let Some(b) = saved.get_mut("board") {
            abs(b)?
        }
        if let Some(parts) = saved.get_mut("parts").and_then(toml::Value::as_array_mut) {
            for p in parts {
                if let Some(f) = p.get_mut("file") {
                    abs(f)?
                }
            }
        }
        fs::write(
            out.join("design.toml"),
            toml::to_string_pretty(&saved).map_err(|e| e.to_string())?,
        )
        .map_err(|e| e.to_string())?;
        fs::write(
            out.join("verification.json"),
            serde_json::to_string_pretty(&report).unwrap(),
        )
        .map_err(|e| e.to_string())?;
        Ok(report)
    })();
    if result.is_err() {
        let _ = fs::remove_dir(out);
    }
    result
}
