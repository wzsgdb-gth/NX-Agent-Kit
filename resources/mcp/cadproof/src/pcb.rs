//! Rectangular KiCad boards. Local coordinates: bottom left origin, Y up.
mod router;
use serde::{Deserialize, Serialize};
use sexp::{Atom, Sexp};
use std::fmt::Write;
type R<T> = Result<T, String>;
fn list(s: &Sexp) -> &[Sexp] {
    if let Sexp::List(l) = s {
        l
    } else {
        &[]
    }
}
fn word(s: &Sexp, i: usize) -> &str {
    match list(s).get(i) {
        Some(Sexp::Atom(Atom::S(v))) => v,
        _ => "",
    }
}
fn children<'a>(s: &'a Sexp, name: &'a str) -> impl Iterator<Item = &'a Sexp> {
    list(s).iter().filter(move |x| word(x, 0) == name)
}
fn field<'a>(s: &'a Sexp, name: &str) -> R<&'a Sexp> {
    list(s)
        .iter()
        .find(|x| word(x, 0) == name)
        .ok_or_else(|| format!("missing {name}"))
}
fn num(s: &Sexp, i: usize) -> R<f64> {
    match list(s).get(i) {
        Some(Sexp::Atom(Atom::I(v))) => Ok(*v as f64),
        Some(Sexp::Atom(Atom::F(v))) if v.is_finite() => Ok(*v),
        _ => Err(format!("expected number at {}[{i}]", word(s, 0))),
    }
}
fn xy(s: &Sexp) -> R<[f64; 2]> {
    Ok([num(s, 1)?, num(s, 2)?])
}
#[derive(Serialize, Debug)]
pub struct Board {
    pub width: f64,
    pub height: f64,
    pub thickness: f64,
    pub holes: Vec<[f64; 3]>,
    pub components: Vec<serde_json::Value>,
    pub basis: &'static str,
}
fn edge(s: &Sexp) -> bool {
    field(s, "layer").is_ok_and(|x| word(x, 1) == "Edge.Cuts")
}
pub fn read(text: &str) -> R<Board> {
    // Bound nesting before handing the input to the recursive S-expression reader.
    let (mut depth, mut quote, mut escape) = (0, false, false);
    for c in text.chars() {
        if escape {
            escape = false;
            continue;
        }
        match c {
            '\\' if quote => escape = true,
            '"' => quote = !quote,
            '(' if !quote => depth += 1,
            ')' if !quote => depth -= 1,
            _ => (),
        }
        if !(0..=128).contains(&depth) {
            return Err("invalid board nesting".into());
        }
    }
    let root = sexp::parse(text).map_err(|e| e.to_string())?;
    if word(&root, 0) != "kicad_pcb" {
        return Err("expected kicad_pcb".into());
    }
    let mut lines = vec![];
    for item in list(&root).iter().filter(|s| edge(s)) {
        let a = xy(field(item, "start")?)?;
        let b = xy(field(item, "end")?)?;
        match word(item, 0) {
            "gr_rect" => {
                let c = [b[0], a[1]];
                let d = [a[0], b[1]];
                lines.extend([(a, c), (c, b), (b, d), (d, a)])
            }
            "gr_line" => lines.push((a, b)),
            _ => return Err("only rectangular Edge.Cuts supported".into()),
        }
    }
    if lines.len() != 4 {
        return Err("need one Edge.Cuts rectangle or four complete sides".into());
    }
    let mut min = [f64::INFINITY; 2];
    let mut max = [f64::NEG_INFINITY; 2];
    for (a, b) in &lines {
        for i in 0..2 {
            min[i] = min[i].min(a[i]).min(b[i]);
            max[i] = max[i].max(a[i]).max(b[i]);
        }
    }
    for i in 0..2 {
        let j = 1 - i;
        for side in [min[i], max[i]] {
            if !lines.iter().any(|(a, b)| {
                a[i] == side && b[i] == side && a[j].min(b[j]) == min[j] && a[j].max(b[j]) == max[j]
            }) {
                return Err("open or nonrectangular outline".into());
            }
        }
    }
    let mut board=Board{width:max[0]-min[0],height:max[1]-min[1],thickness:num(field(field(&root,"general")?,"thickness")?,1)?,holes:vec![],components:vec![],basis:"mm from bottom left, Y up. Round mounting drills and footprint origins only. Component envelopes, electrical rules and routing unchecked."};
    for f in children(&root, "footprint") {
        if list(f).iter().any(edge) {
            return Err("footprint Edge.Cuts unsupported".into());
        }
        let at = field(f, "at")?;
        let [x, y] = xy(at)?;
        let angle = if list(at).len() > 3 { num(at, 3)? } else { 0. };
        let (sin, cos) = angle.to_radians().sin_cos();
        let (x, y) = (x - min[0], max[1] - y);
        let reference = children(f, "property")
            .find(|p| word(p, 1) == "Reference")
            .or_else(|| children(f, "fp_text").find(|p| word(p, 1) == "reference"))
            .map_or("", |p| word(p, 2));
        let mount = word(f, 1).to_lowercase().contains("mountinghole");
        if !mount {
            board.components.push(serde_json::json!({"reference":reference,"footprint":word(f,1),"at":[x,y,angle],"layer":word(field(f,"layer")?,1)}));
        }
        for pad in children(f, "pad") {
            if !mount || !matches!(word(pad, 2), "np_thru_hole" | "thru_hole") {
                continue;
            }
            let drill = field(pad, "drill")?;
            if list(drill).len() != 2 {
                return Err("only round centered mounting drills supported".into());
            }
            let [u, v] = xy(field(pad, "at")?)?;
            board
                .holes
                .push([x + u * cos + v * sin, y + u * sin - v * cos, num(drill, 1)?]);
        }
    }
    validate(board.width, board.height, board.thickness, &board.holes)?;
    Ok(board)
}
fn validate(w: f64, h: f64, t: f64, holes: &[[f64; 3]]) -> R<()> {
    if ![w, h, t].iter().all(|x| (0.01..=10000.).contains(x)) || holes.len() > 256 {
        return Err("invalid board dimensions or too many mounts".into());
    }
    for (i, &[x, y, d]) in holes.iter().enumerate() {
        if !(d >= 0.01 && x.min(w - x).min(y).min(h - y) > d / 2.)
            || holes[..i]
                .iter()
                .any(|[a, b, c]| (x - a).hypot(y - b) <= (d + c) / 2.)
        {
            return Err(format!(
                "mount {} intersects board edge or another mount",
                i + 1
            ));
        }
    }
    Ok(())
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Header {
    reference: String,
    at: [f64; 2],
    pitch: f64,
    nets: Vec<String>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Track {
    net: String,
    points: Vec<[f64; 2]>,
    width: f64,
}
fn label(value: &str) -> R<()> {
    if value.is_empty()
        || value.len() > 64
        || !value
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"_+./-".contains(&c))
    {
        return Err(format!("invalid PCB identifier {value:?}"));
    }
    Ok(())
}
fn layout(
    s: &mut String,
    w: f64,
    h: f64,
    headers: Vec<Header>,
    tracks: Vec<Track>,
    keepouts: Vec<[f64; 4]>,
) -> R<()> {
    let mut nets = std::collections::BTreeMap::new();
    let mut refs = std::collections::HashSet::new();
    for header in &headers {
        label(&header.reference)?;
        if !header.reference.starts_with('J') || !refs.insert(&header.reference) {
            return Err("expected unique J references".into());
        }
        for net in &header.nets {
            label(net)?;
            let next = nets.len() + 1;
            nets.entry(net.clone()).or_insert(next);
        }
    }
    for (name, id) in &nets {
        writeln!(s, " (net {id} \"{name}\")").unwrap()
    }
    let inside = |x: f64, y: f64, r: f64| x.min(w - x).min(y).min(h - y) > r;
    for header in headers {
        let [x, y] = header.at;
        let pitch = header.pitch;
        if !(1.9..=w).contains(&pitch) || !(1..=100).contains(&header.nets.len()) {
            return Err("invalid header pitch or pin count".into());
        }
        writeln!(s,r#" (footprint "Cadproof:PinHeader" (layer "F.Cu") (at {x} {})
 (attr through_hole)
 (fp_text reference "{}" (at 0 -2) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))"#,h-y,header.reference).unwrap();
        for (i, net) in header.nets.iter().enumerate() {
            let dx = i as f64 * pitch;
            if !inside(x + dx, y, 0.85) {
                return Err("header crosses edge".into());
            }
            writeln!(s,r#" (pad "{}" thru_hole circle (at {dx} 0) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask") (net {} "{net}"))"#,i+1,nets[net]).unwrap()
        }
        s.push_str(" )\n");
    }
    for t in tracks {
        let net = nets.get(&t.net).ok_or("track references unknown net")?;
        if t.points.len() < 2 || !(0.01..=10.).contains(&t.width) {
            return Err("invalid track".into());
        }
        for line in t.points.windows(2) {
            let ([x, y], [a, b]) = (line[0], line[1]);
            if line[0] == line[1] || !inside(x, y, t.width / 2.) || !inside(a, b, t.width / 2.) {
                return Err("invalid track endpoints".into());
            }
            writeln!(
                s,
                r#" (segment (start {x} {}) (end {a} {}) (width {}) (layer "F.Cu") (net {net}))"#,
                h - y,
                h - b,
                t.width
            )
            .unwrap();
        }
    }
    for [x, y, width, height] in keepouts {
        let (a, b) = (x + width, y + height);
        if !(width > 0. && height > 0. && x >= 0. && y >= 0. && a <= w && b <= h) {
            return Err("invalid keepout bounds".into());
        }
        for layer in ["F.Cu", "B.Cu"] {
            writeln!(s,r#" (zone (net 0) (net_name "") (layer "{layer}") (hatch edge 0.5)
 (connect_pads (clearance 0)) (min_thickness 0.25)
 (keepout (tracks not_allowed) (vias not_allowed) (pads not_allowed) (copperpour not_allowed) (footprints not_allowed))
 (fill (thermal_gap 0.5) (thermal_bridge_width 0.5))
 (polygon (pts (xy {x} {0}) (xy {a} {0}) (xy {a} {1}) (xy {x} {1}))))"#,h-y,h-b).unwrap();
        }
    }
    Ok(())
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Blank {
    width: f64,
    height: f64,
    thickness: f64,
    #[serde(default)]
    holes: Vec<[f64; 3]>,
    autoroute: Option<router::Rules>,
    #[serde(default)]
    headers: Vec<Header>,
    #[serde(default)]
    tracks: Vec<Track>,
    #[serde(default)]
    keepouts: Vec<[f64; 4]>,
}
pub fn blank(spec: Blank) -> R<String> {
    let mut routed = String::new();
    validate(spec.width, spec.height, spec.thickness, &spec.holes)?;
    if let Some(rules) = &spec.autoroute {
        router::route(&mut routed, &spec, rules)?;
    }
    let Blank {
        width: w,
        height: h,
        thickness: t,
        holes,
        headers,
        tracks,
        keepouts,
        autoroute: _,
    } = spec;

    let mut s = format!(
        r#"(kicad_pcb (version 20221018) (generator cadproof)
 (general (thickness {t})) (paper "A4")
 (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (36 "B.SilkS" user "b.silkscreen") (37 "F.SilkS" user "f.silkscreen") (44 "Edge.Cuts" user))
 (setup (pad_to_mask_clearance 0))
 (net 0 "")
 (gr_rect (start 0 0) (end {w} {h}) (stroke (width 0.05) (type default)) (fill none) (layer "Edge.Cuts"))
"#
    );
    layout(&mut s, w, h, headers, tracks, keepouts)?;
    s.push_str(&routed);
    for (i, [x, y, d]) in holes.into_iter().enumerate() {
        writeln!(s,r#" (footprint "MountingHole:MountingHole_{d}mm" (layer "F.Cu") (at {x} {})
 (attr exclude_from_pos_files exclude_from_bom)
 (fp_text reference "H{}" (at 0 -3) (layer "F.SilkS") hide (effects (font (size 1 1) (thickness 0.15))))
 (pad "" np_thru_hole circle (at 0 0) (size {d} {d}) (drill {d}) (layers "*.Cu" "*.Mask")))"#,h-y,i+1).unwrap();
    }
    s.push_str(")\n");
    Ok(s)
}

/// A layer overlay from the emitted KiCad entities. Zones are not filled.
pub fn overlay(data: &str, board: &Board) -> R<String> {
    let root = sexp::parse(data).map_err(|e| e.to_string())?;
    let (w, h) = (board.width, board.height);
    let mut svg = format!(
        r##"<svg xmlns="http://www.w3.org/2000/svg" width="920" viewBox="-2 -2 {} {}">
<rect x="-2" y="-2" width="100%" height="100%" fill="#102a34"/>
<rect width="{w}" height="{h}" rx="0.3" fill="#193e49"/>"##,
        w + 4.,
        h + 10.
    );
    for z in children(&root, "zone").filter(|z| field(z, "keepout").is_ok()) {
        if word(field(z, "layer")?, 1) != "F.Cu" {
            continue;
        }
        svg.push_str("<polygon points=\"");
        for p in children(field(field(z, "polygon")?, "pts")?, "xy") {
            let [x, y] = xy(p)?;
            write!(svg, "{x},{y} ").unwrap()
        }
        svg.push_str("\" fill=\"#885660\"/>");
    }
    for (layer, color) in [("B.Cu", "#6dbbff"), ("F.Cu", "#ffae63")] {
        for t in children(&root, "segment") {
            if word(field(t, "layer")?, 1) != layer {
                continue;
            }
            let [x, y] = xy(field(t, "start")?)?;
            let [a, b] = xy(field(t, "end")?)?;
            let width = num(field(t, "width")?, 1)?;
            writeln!(svg,r#"<path d="M{x} {y} L{a} {b}" stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>"#).unwrap();
        }
    }
    let mut ring = |x: f64, y: f64, d: f64, hole: f64| {
        writeln!(svg,r##"<circle cx="{x}" cy="{y}" r="{}" fill="#f9dc94"/><circle cx="{x}" cy="{y}" r="{}" fill="#102a34"/>"##,d/2.,hole/2.).unwrap()
    };
    for &[x, y, d] in &board.holes {
        ring(x, h - y, d + 0.18, d)
    }
    for f in children(&root, "footprint").filter(|f| word(f, 1) == "Cadproof:PinHeader") {
        let [x, y] = xy(field(f, "at")?)?;
        for p in children(f, "pad") {
            let [a, b] = xy(field(p, "at")?)?;
            ring(
                x + a,
                y + b,
                num(field(p, "size")?, 1)?,
                num(field(p, "drill")?, 1)?,
            )
        }
    }
    for v in children(&root, "via") {
        let [x, y] = xy(field(v, "at")?)?;
        ring(
            x,
            y,
            num(field(v, "size")?, 1)?,
            num(field(v, "drill")?, 1)?,
        )
    }
    writeln!(svg,r##"<text x="0" y="{}" font-size="{}" font-family="monospace" fill="white"><tspan fill="#ffae63">F.Cu</tspan>   <tspan fill="#6dbbff">B.Cu</tspan>   <tspan fill="#ffa4ae">Keepout</tspan>   {w} x {h} mm</text></svg>"##,h+4.,(w/25.).min(2.)).unwrap();
    Ok(svg)
}
