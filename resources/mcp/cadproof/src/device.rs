pub const EXAMPLE: &str = include_str!("../examples/device.toml");
use crate::{checks, design, model};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{collections::BTreeMap, fs, path::Path};
type R<T> = Result<T, String>;
pub fn library() -> Value {
    serde_json::from_str(include_str!("components.json")).unwrap()
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Device {
    name: String,
    pcb: Value,
    case: Case,
    cost: Option<Cost>,
    #[serde(default)]
    repair: Limits,
    fdm: Option<Fdm>,
    #[serde(default)]
    analysis: serde_json::Map<String, Value>,
    #[serde(default)]
    modules: Vec<Module>,
}
#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields)]
struct Limits {
    max_headroom: Option<f64>,
    max_wall: Option<f64>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Case {
    wall: f64,
    clearance: f64,
    standoff: f64,
    headroom: f64,
    screw: String,
    lid: String,
    header_height: f64,
    #[serde(default)]
    ports: BTreeMap<String, String>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Module {
    part: String,
    at: [f64; 2],
    height: f64,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Fdm {
    line_width: f64,
    perimeters: u32,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Cost {
    units: u32,
    setup: f64,
    pcb_each: f64,
    hardware_each: f64,
    materials: Vec<Material>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Material {
    name: String,
    density_g_cm3: f64,
    price_kg: f64,
}
impl Cost {
    fn estimate(&self, volume: f64) -> R<Value> {
        if self.units == 0
            || self.materials.is_empty()
            || [self.setup, self.pcb_each, self.hardware_each]
                .iter()
                .any(|v| *v < 0.)
        {
            return Err("need nonnegative prices, materials and positive units".into());
        }
        let mut quotes = vec![];
        for stock in &self.materials {
            if stock.density_g_cm3 <= 0. || stock.price_kg < 0. {
                return Err("invalid material density or price".into());
            }
            let mass = volume / 1000. * stock.density_g_cm3;
            let each = self.setup / self.units as f64
                + self.pcb_each
                + self.hardware_each
                + mass / 1000. * stock.price_kg;
            if !(each * self.units as f64).is_finite() {
                return Err("cost overflow".into());
            }
            quotes.push(json!({"material":stock.name,"grams":mass,"each":each,"batch":each*self.units as f64}))
        }
        let original = quotes[0]["batch"].as_f64().unwrap();
        quotes.sort_by(|a, b| {
            a["each"]
                .as_f64()
                .unwrap()
                .total_cmp(&b["each"].as_f64().unwrap())
        });
        Ok(
            json!({"saving_vs_first":original-quotes[0]["batch"].as_f64().unwrap(),"lowest_cost":quotes[0]["material"],"options":quotes,"basis":"Solid tray and lid volume at declared density, setup, board and hardware prices in a common currency. Excludes waste, infill, labor, tool time, freight, tax and material suitability."}),
        )
    }
}
fn write(out: &Path, name: &str, text: String) -> R<()> {
    fs::write(out.join(name), text).map_err(|e| e.to_string())
}
fn toml_text(v: &Value) -> R<String> {
    toml::to_string_pretty(v).map_err(|e| e.to_string())
}
pub fn compile(mut spec: Value, out: &Path, fix: bool) -> R<Value> {
    let original = spec.clone();
    spec.as_object_mut()
        .ok_or("expected device table")?
        .remove("kind");
    let d: Device = serde_json::from_value(spec).map_err(|e| e.to_string())?;
    if !d.pcb["autoroute"].is_object() || d.pcb.get("kind").is_some() {
        return Err("expected [pcb] with autoroute settings and no nested kind".into());
    }
    if d.modules.len() > 32 {
        return Err("at most 32 mechanical modules".into());
    }
    let c = &d.case;
    for v in [c.header_height, c.headroom, c.wall, c.standoff, c.clearance] {
        if !(0.001..=10000.).contains(&v) {
            return Err("positive case dimensions required".into());
        }
    }
    let lib = library();
    let mut components = vec![];
    let mut labels = vec![];
    let mut ports = c.ports.clone();
    let mut needs = c.header_height + c.clearance;
    for h in d.pcb["headers"].as_array().ok_or("expected pcb.headers")? {
        let reference = h["reference"].as_str().ok_or("need header reference")?;
        let pitch = h["pitch"].as_f64().ok_or("need pitch")?;
        let count = h["nets"].as_array().ok_or("need pin nets")?.len();
        if count == 0 || pitch != 2.54 {
            return Err("device uses 2.54 mm pitch headers with at least one pin".into());
        }
        let offset = pitch * (count - 1) as f64 / 2.;
        let mut part = json!({"reference":reference,"size":[pitch*count as f64,pitch,c.header_height],"offset":[offset,0.]});
        if let Some(side) = ports.remove(reference) {
            part["port"] = json!(side);
            // Leave a positive web above the port in the side wall.
            needs = needs.max(c.header_height + c.clearance + 0.1)
        }
        labels.push(format!("{reference} - {count} pin header (2.54 mm)"));
        components.push(part)
    }
    if !ports.is_empty() {
        return Err("port reference missing from headers".into());
    }
    let mut modules = vec![];
    for m in &d.modules {
        let xy = lib[&m.part]["xy"]
            .as_array()
            .ok_or("unknown module, try pico, nano or wroom32e")?;
        if m.height <= 0. {
            return Err("positive installed height required".into());
        }
        let (a, b) = (xy[0].as_f64().unwrap(), xy[1].as_f64().unwrap());
        if m.at[0] < a / 2.
            || m.at[1] < b / 2.
            || m.at[0] + a / 2. > d.pcb["width"].as_f64().ok_or("width")?
            || m.at[1] + b / 2. > d.pcb["height"].as_f64().ok_or("height")?
        {
            return Err("module envelope exceeds PCB".into());
        }
        modules.push(json!({"part":m.part,"at":m.at,"size":[a,b,m.height]}));
        labels.push(format!("{} - envelope only", m.part));
        needs = needs.max(m.height + c.clearance);
    }
    let mut effective = original.clone();
    let mut fixes = vec![];
    let mut issues = vec![];
    let min_wall = d
        .fdm
        .as_ref()
        .map_or(0., |f| f.line_width * f.perimeters as f64);
    // A single opt-in retry. Never change a hard maximum or lower a requirement.
    for attempt in 0..=1 {
        let previous = fixes.len();
        issues.clear();
        for (key, min, cap) in [
            ("wall", min_wall, d.repair.max_wall),
            ("headroom", needs, d.repair.max_headroom),
        ] {
            let actual = effective["case"][key]
                .as_f64()
                .ok_or("missing case dimension")?;
            if !min.is_finite() || min > 10000. {
                return Err("required dimension exceeds supported range".into());
            }
            if let Some(limit) = cap {
                if !(0.001..=10000.).contains(&limit) || actual > limit {
                    return Err(format!(
                        "{key} exceeds declared repair limit or limit is invalid"
                    ));
                }
            }
            if actual + 1e-9 >= min {
                continue;
            }
            let item = json!({"field":format!("case.{key}"),"actual_mm":actual,"minimum_mm":min,"max_mm":cap,
                "fix":if cap.is_some_and(|v|v<min){format!("Choose a smaller component or review the {key} constraint.")}else{format!("Increase {key} to at least {min:.3} mm and rebuild.")}});
            if attempt == 0 && cap.map_or(fix, |limit| min <= limit) {
                effective["case"][key] = json!(min);
                fixes.push(item);
            } else {
                issues.push(item)
            }
        }
        if previous == fixes.len() {
            break;
        }
    }
    if d.analysis.keys().any(|k| {
        !matches!(
            k.as_str(),
            "thermal"
                | "beam"
                | "manufacturing"
                | "plate"
                | "column"
                | "stack"
                | "derate"
                | "bolt"
                | "shear"
                | "shaft"
                | "bearing"
        )
    }) {
        return Err("unsupported device analysis section".into());
    }
    let mut analysis = Value::Object(d.analysis);
    analysis["project"] = json!({"name":d.name});
    if let Some(f) = d.fdm {
        analysis.as_object_mut().unwrap().entry("manufacturing").or_insert(json!([])).as_array_mut().ok_or("expected [[analysis.manufacturing]]")?.push(json!({"name":"Enclosure wall","process":"fdm","line_width":f.line_width,"perimeters":f.perimeters,"wall":effective["case"]["wall"]}));
    }
    let check_text = toml_text(&analysis)?;
    let checks = checks::run(&model::parse(&check_text)?, None)?;
    let mut pcb = d.pcb;
    pcb["kind"] = json!("pcb");
    fs::create_dir(out).map_err(|e| format!("need new output directory: {e}"))?;
    write(out, "requested.toml", toml_text(&original)?)?;
    write(out, "design.toml", toml_text(&effective)?)?;
    write(out, "analysis.toml", check_text)?;
    let mut result = json!({"name":d.name,"output":out,"verdict":"incomplete","fixes":fixes,"issues":issues,"checks":checks.checks,"open":["Refill copper zones and run KiCad DRC. Confirm pin assignments and circuit function.","Module envelopes do not add electrical footprints or connectivity.","Engineering calculations use declared inputs. Inspect fastener clearances and connector reach."]});
    result["preflight_attempts"] = json!(if fixes.is_empty() { 1 } else { 2 });
    if !issues.is_empty() {
        result["verdict"] = json!("fail");
        let mut svg = String::from(
            r#"<svg xmlns="http://www.w3.org/2000/svg" width="740" height="210"><rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" font-size="18" fill="darkred">"#,
        );
        for (i, item) in issues.iter().enumerate() {
            let a = item["actual_mm"].as_f64().unwrap();
            let r = item["minimum_mm"].as_f64().unwrap();
            svg += &format!(
                r#"<g transform="translate(24 {})"><text y="24">{}   {a:.3} mm   /   required {r:.3} mm</text><rect y="40" width="670" height="18" fill="mistyrose"/><rect y="40" width="{}" height="18" fill="firebrick"/></g>"#,
                16 + 90 * i,
                item["field"].as_str().unwrap(),
                670. * a / r
            );
        }
        write(out, "dimensions.svg", svg + "</g></svg>")?;
        result["annotation"] = json!("dimensions.svg");
    } else {
        let board = design::run(&toml_text(&pcb)?, out, &out.join("electronics"), false)?;
        let layout = fs::read_to_string(out.join("electronics/board.kicad_pcb"))
            .map_err(|e| e.to_string())?;
        result["routing"] = json!({"segments":layout.matches("(segment ").count(),"vias":layout.matches("(via ").count(),"mounts":board["board"]["holes"],"basis":"Greedy two-layer Manhattan search around pads, drills, keepouts and prior nets. No zone fill or electrical DRC."});
        let case = json!({"kind":"enclosure","board":"electronics/board.kicad_pcb","headroom":effective["case"]["headroom"],"wall":effective["case"]["wall"],"clearance":c.clearance,"standoff":c.standoff,"screw":c.screw,"lid":c.lid,"components":components,"modules":modules});
        let body = design::run(&toml_text(&case)?, out, &out.join("mechanical"), false)?;
        if body["verdict"] == "fail" {
            result["verdict"] = json!("fail");
            result["annotation"] = json!("mechanical/collision.png");
            result["geometry"] = body;
            write(
                out,
                "verification.json",
                serde_json::to_string_pretty(&result).unwrap(),
            )?;
            return Ok(result);
        }
        if let Some(cost) = d.cost {
            result["cost"] = cost.estimate(
                body["volume_mm3"]["enclosure"]
                    .as_f64()
                    .ok_or("tray missing")?
                    + body["volume_mm3"]["lid"].as_f64().ok_or("lid missing")?,
            )?
        }
        let mut bom = fs::read_to_string(out.join("mechanical/bom.csv"))
            .map_err(|e| e.to_string())?
            .lines()
            .filter(|l| !l.starts_with("component_") && !l.starts_with("module_"))
            .collect::<Vec<_>>()
            .join("\n");
        for label in labels {
            bom += &format!("\n{label},1,")
        }
        write(out, "bom.csv", bom + "\n")?;
        result["geometry"] = body;
        if checks.verdict == checks::Verdict::Fail {
            result["verdict"] = json!("fail")
        }
        write(out,"ASSEMBLY.md",format!("# Assembly checklist\n\n1. Review verification.json and resolve open checks. Refill zones and run DRC on electronics/board.kicad_pcb.\n2. Inspect mechanical/assembly.step for cable access and verify dimensions before fabrication.\n3. Fit the headers as labeled in bom.csv and confirm pin order. Check the installed heights and underside lead clearance.\n4. Align the board with the {} posts. Confirm {} bolt lengths, nut clearance and electrical isolation before securing the board.\n5. Verify connector access with the lid in place. {}\n",result["routing"]["mounts"].as_array().unwrap().len(),c.screw,if c.lid=="screws"{"Fit the four lid bolts and nuts."}else{"The loose lid has no retention."}))?;
    }
    write(
        out,
        "verification.json",
        serde_json::to_string_pretty(&result).unwrap(),
    )?;
    Ok(result)
}
