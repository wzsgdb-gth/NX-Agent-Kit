//! Minimal MCP server: newline-delimited JSON-RPC on stdio. Project text and local STEP paths.
use crate::{checks, model, step, SCHEMA};
use serde_json::{json, Value};
use std::io::{self, BufRead, Write};

/// The host puts this text in the agent's context.
const INSTRUCTIONS: &str = "cadproof checks CAD parts and engineering numbers against standards. \
Use it whenever you create or change a CAD model, or choose a hole, fit, tolerance, bolt, section or part rating. \
For a complete board and enclosure, use cadproof_schema format=device and cadproof_design. Reuse base_dir to revise a device. Treat sample rates, loads and dimensions as illustrative only. For PCB inspection use cadproof_inspect with board_path. For new hardware call cadproof_schema with format=design then cadproof_design. For rectangular four-hole mounting plates, call cadproof_plate directly with dimensions in mm. Return the generated path and verification scope. For other parts, do not state from memory that a design meets a standard. Workflow: \
1. Call cadproof_schema once. \
2. Inspect an existing STEP file or export one part per file from the CAD tool. Use cadproof_inspect to identify cylinders. Derive requirements from design intent, never from measured geometry alone. \
3. Call cadproof_check with the project text and step_path. \
4. On 'fail', apply the fix to the model, export again and check again. Do not weaken a requirement, a count or a safety factor to get a pass. \
5. On 'incomplete', declare each item in 'open', or tell the user why it stays open. \
Ask the user for loads and safety factors that you do not know; do not invent them. \
Report the verdict together with what each 'basis' does not include. A pass is not a safety approval.";

fn call(name: &str, args: &Value) -> Result<Value, String> {
    let cad = || args["step_path"].as_str().map(step::load).transpose();
    match name {
        "cadproof_diff"=>crate::revision::diff(args["before"].as_str().ok_or("missing before")?,args["after"].as_str().ok_or("missing after")?),
        "cadproof_schema" if args["format"]=="step_case"=>Ok(json!(crate::design::STEP_CASE)),
        "cadproof_schema" if args["format"]=="device"=>Ok(json!(crate::device::EXAMPLE)),
        "cadproof_schema" if args["format"]=="components"=>Ok(crate::device::library()),
        "cadproof_design" => {
            let text=args["design_toml"].as_str().ok_or("missing design_toml")?;
            let out=args["output_dir"].as_str().ok_or("missing output_dir")?;
            if let Some(base)=args.get("base_dir"){
                return crate::revision::revise(base.as_str().ok_or("expected base directory")?,text,std::path::Path::new(out),args["fix"].as_bool().unwrap_or(false))
            }
            crate::design::run(text,std::path::Path::new("."),std::path::Path::new(out),args["fix"].as_bool().unwrap_or(false))
        }
        "cadproof_schema" if args["format"]=="design"=>Ok(json!(crate::design::FORMAT)),
        "cadproof_inspect" if args["board_path"].is_string()=>Ok(json!(crate::design::board(std::path::Path::new(args["board_path"].as_str().unwrap()))?)),
        "cadproof_plate" => {
            let mut spec = args.clone();
            let path = spec.as_object_mut().and_then(|o| o.remove("step_path")).ok_or("step_path required")?;
            let plate: crate::plate::Plate = serde_json::from_value(spec).map_err(|e| e.to_string())?;
            plate.generate(path.as_str().ok_or("expected output path")?)
        }
        "cadproof_schema" => Ok(json!(SCHEMA)),
        "cadproof_inspect" => Ok(json!({ "features": cad()?.ok_or("step_path is required")? })),
        "cadproof_check" => {
            let text = args["project_toml"].as_str().ok_or("project_toml is required")?;
            Ok(json!(checks::run(&model::parse(text)?, cad()?.as_deref())?))
        }
        _ => Err(format!("unknown tool '{name}'")),
    }
}

pub fn handle(req: &Value) -> Option<Value> {
    let id = req.get("id")?.clone(); // no id: a notification, no reply
    let result = match req["method"].as_str().unwrap_or("") {
        "initialize" => json!({
            "protocolVersion": "2024-11-05",
            "capabilities": { "tools": {} },
            "instructions": INSTRUCTIONS,
            "serverInfo": { "name": "cadproof", "version": env!("CARGO_PKG_VERSION") }
        }),
        "ping" => json!({}),
        "tools/list" => {
            let path = json!({ "type": "string", "description": "Absolute path of a STEP file with one part" });
            json!({ "tools": [
                {"name":"cadproof_diff","description":"Compare two design directories, TOML files, STEP cylinder sets or KiCad outlines and mounts.","inputSchema":{"type":"object","required":["before","after"],"properties":{"before":{"type":"string"},"after":{"type":"string"}}}},
                {"name":"cadproof_design","description":"Compile a complete two-header device from format=device. Use kind=step_case for enclosures around STEP boards with a rear plug. Pass base_dir and a TOML patch to revise devices or STEP cases while preserving requirements. Generate KiCad boards, matching backplates, enclosures, brackets, gears, shafts, bearing mounts, fasteners, plates or STEP assemblies. Use cadproof_schema format=design. Use absolute paths and a new output directory. With permission, fix can enlarge device headroom or FDM walls and correct ISO medium holes in a copy.",
                "inputSchema":{"type":"object","required":["design_toml","output_dir"],"properties":{"design_toml":{"type":"string"},"output_dir":{"type":"string"},"base_dir":{"type":"string"},"fix":{"type":"boolean"}}}},
                { "name": "cadproof_plate", "description": "Generate and verify a rectangular STEP mounting plate with four ISO clearance holes in one call. All dimensions in mm. Give either pitch [X,Y] center distances or inset from edges to hole centers.",
                  "inputSchema": {"type":"object","additionalProperties":false,"required":["width","height","thickness","screw","step_path"],"properties":{
                    "width":{"type":"number"},"height":{"type":"number"},"thickness":{"type":"number"},
                    "screw":{"enum":["M3","M4","M5","M6","M8","M10","M12","M16","M20"],"type":"string"},
                    "pitch":{"type":"array","items":{"type":"number"},"minItems":2,"maxItems":2},"inset":{"type":"number"},
                    "step_path":{"type":"string","description":"New output .step file, never overwritten"}
                  }}},
                { "name": "cadproof_schema", "description": "Get verification project format or request format=design for parts, step_case for STEP enclosures, device for the full build or components for envelope dimensions.", "inputSchema": { "type": "object", "properties": {"format":{"type":"string","enum":["check","design","device","step_case","components"]}} } },
                { "name": "cadproof_inspect", "description": "Inspect a STEP part or rectangular KiCad board. Supply step_path or board_path.",
                  "inputSchema": { "type": "object", "properties": { "step_path": path, "board_path":{"type":"string"} } } },
                { "name": "cadproof_check", "description": "After creating or editing CAD, supply step_path to verify hole counts, diameters, optional Z-hole XY centers and nominal fits against the exported STEP part. Calculate ISO 286 fits, tolerance stacks, bolt loads, beam stress, buckling, shaft fatigue, bearing life and electrical derating from declared inputs. Returns pass, fail or incomplete with fixes and open items.",
                  "inputSchema": { "type": "object", "required": ["project_toml"], "properties": {
                      "project_toml": { "type": "string", "description": "Project text in the cadproof_schema format" }, "step_path": path } } },
            ] })
        }
        "tools/call" => {
            let p = &req["params"];
            let (text, is_error) = match call(p["name"].as_str().unwrap_or(""), &p["arguments"]) {
                Ok(Value::String(s)) => (s, false),
                Ok(v) => (v.to_string(), false),
                Err(e) => (e, true),
            };
            json!({ "content": [{ "type": "text", "text": text }], "isError": is_error })
        }
        m => return Some(json!({ "jsonrpc": "2.0", "id": id, "error": { "code": -32601, "message": format!("unknown method '{m}'") } })),
    };
    Some(json!({ "jsonrpc": "2.0", "id": id, "result": result }))
}

pub fn serve() -> io::Result<()> {
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let line = line?;
        if line.trim().is_empty() {
            continue;
        }
        let reply = match serde_json::from_str(&line) {
            Ok(v) => handle(&v),
            Err(_) => Some(json!({ "jsonrpc": "2.0", "id": null, "error": { "code": -32700, "message": "parse error" } })),
        };
        if let Some(r) = reply {
            writeln!(out, "{r}")?;
            out.flush()?;
        }
    }
    Ok(())
}
