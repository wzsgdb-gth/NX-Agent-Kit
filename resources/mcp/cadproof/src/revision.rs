//! Revisions are ordinary files. No shared state between workspaces or users.
use crate::{design, step};
use serde_json::{json, Value};
use std::path::Path;
type R<T> = Result<T, String>;

fn merge(base: &mut Value, patch: Value) {
    if let (Some(b), Value::Object(p)) = (base.as_object_mut(), &patch) {
        for (k, v) in p {
            merge(b.entry(k).or_insert(Value::Null), v.clone())
        }
    } else {
        *base = patch
    }
}

fn differences(a: &Value, b: &Value, path: &str, out: &mut Vec<Value>) {
    if a == b {
        return;
    }
    if let (Some(left), Some(right)) = (a.as_object(), b.as_object()) {
        for k in left
            .keys()
            .chain(right.keys())
            .collect::<std::collections::BTreeSet<_>>()
        {
            let key = if path.is_empty() {
                k.clone()
            } else {
                format!("{path}.{k}")
            };
            differences(&a[k], &b[k], &key, out)
        }
    } else if let (Some(left), Some(right)) = (a.as_array(), b.as_array()) {
        for i in 0..left.len().max(right.len()) {
            differences(&a[i], &b[i], &format!("{path}[{i}]"), out)
        }
    } else {
        out.push(json!({"field":path,"before":a,"after":b}))
    }
}

// Read only a named blob from the repository in the current working directory.
fn source(path: &Path) -> R<String> {
    let arg = path.to_str().ok_or("non-UTF8 path")?;
    if !path.is_absolute() && !path.exists() {
        if let Some((rev, file)) = arg.split_once(':') {
            if rev.is_empty()
                || rev.starts_with('-')
                || !rev
                    .bytes()
                    .all(|x| x.is_ascii_alphanumeric() || b"._/-~^".contains(&x))
                || file.contains(':')
            {
                return Err("use REV:repository/relative/path".into());
            }
            let blob = std::process::Command::new("git")
                .args(["cat-file", "blob", arg])
                .output()
                .map_err(|e| e.to_string())?;
            if !blob.status.success() {
                return Err(format!("missing Git blob {arg}"));
            }
            return String::from_utf8(blob.stdout).map_err(|e| e.to_string());
        }
    }
    std::fs::read_to_string(path).map_err(|e| format!("{arg}: {e}"))
}

fn load(path: &Path) -> R<Value> {
    if path.is_dir() {
        return load(&path.join("design.toml"));
    }
    match path.extension().and_then(|s| s.to_str()) {
        Some("toml") => {
            let data: Value = toml::from_str(&source(path)?).map_err(|e| e.to_string())?;
            if data.get("kind").is_none()
                && data.get("project").is_none()
                && data.get("screw").is_none()
            {
                return Err("expected a Cadproof design or verification file".into());
            }
            Ok(data)
        }
        Some("kicad_pcb") => Ok(json!(crate::pcb::read(&source(path)?)?)),
        _ => Err("expected design.toml, device directory, .kicad_pcb or .step".into()),
    }
}
fn step_path(path: &str) -> bool {
    path.to_ascii_lowercase().ends_with(".step") || path.to_ascii_lowercase().ends_with(".stp")
}
pub fn diff(a: &str, b: &str) -> R<Value> {
    if step_path(a) && step_path(b) {
        let mut after = step::read(&source(Path::new(b))?)?;
        let mut removed = vec![];
        for f in step::read(&source(Path::new(a))?)? {
            if let Some(i) = after.iter().position(|g| {
                g.kind == f.kind
                    && g.axis == f.axis
                    && g.origin_mm == f.origin_mm
                    && g.diameter_mm == f.diameter_mm
            }) {
                after.remove(i);
            } else {
                removed.push(f)
            }
        }
        return Ok(
            json!({"removed":removed,"added":after,"basis":"Cylinder axis, nominal diameter and type only. Moved or resized features appear as removal plus addition. Planar geometry, lengths and depths unchecked."}),
        );
    }
    let mut changes = vec![];
    differences(&load(Path::new(a))?, &load(Path::new(b))?, "", &mut changes);
    Ok(
        json!({"changes":changes,"basis":"Resolved TOML fields or KiCad outline dimensions, mounting holes and footprint origins. Excludes copper and hidden geometry."}),
    )
}
pub fn revise(base: &str, patch: &str, out: &Path, fix: bool) -> R<Value> {
    let mut spec = load(Path::new(base))?;
    if spec["kind"] != "device" && spec["kind"] != "step_case" {
        return Err("use a saved device or STEP enclosure as the base".into());
    }
    let before = spec.clone();
    merge(&mut spec, toml::from_str(patch).map_err(|e| e.to_string())?);
    if spec["kind"] != before["kind"] {
        return Err("cannot change device kind in a revision".into());
    }
    if spec["kind"] == "step_case" && (spec["board"] != before["board"] || spec["requirements"] != before["requirements"]) {
        return Err("STEP model and requirements are locked across revisions. Start a new design to change them.".into());
    }
    let text = toml::to_string(&spec).map_err(|e| e.to_string())?;
    let root = Path::new(base);
    let dir = if root.is_dir() { root } else { root.parent().unwrap_or(Path::new(".")) };
    let mut report = design::run(&text, dir, out, fix)?;
    let mut changes = vec![];
    differences(&before, &load(out)?, "", &mut changes);
    report["changes"] = json!(changes);
    std::fs::write(
        out.join("verification.json"),
        serde_json::to_string_pretty(&report).unwrap(),
    )
    .map_err(|e| e.to_string())?;
    Ok(report)
}
