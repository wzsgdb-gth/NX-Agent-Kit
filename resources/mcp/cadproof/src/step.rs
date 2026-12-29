//! Reads cylinders from a STEP (ISO 10303-21) part. This is not a general CAD kernel.
use serde::Serialize;
use std::collections::{BTreeMap, HashMap};

#[derive(Serialize, Clone, Copy, PartialEq, Debug)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Hole,
    Shaft,
    /// Not a full turn: a fillet, a slot end, or a cut cylinder.
    Partial,
}

#[derive(Serialize, Clone, Debug)]
pub struct Feature {
    pub kind: Kind,
    pub diameter_mm: f64,
    pub axis: [f64; 3],
    pub origin_mm: [f64; 3],
}

#[derive(Debug)]
enum V {
    Ref(u64),
    Num(f64),
    Word(String), // enum or string
    List(Vec<V>),
    Other,
}
type Entity = Vec<(String, Vec<V>)>;

struct Parser<'a> {
    s: &'a [u8],
    i: usize,
}

impl Parser<'_> {
    fn peek(&mut self) -> u8 {
        loop {
            while self.s.get(self.i).is_some_and(|c| c.is_ascii_whitespace()) {
                self.i += 1;
            }
            if self.s[self.i.min(self.s.len())..].starts_with(b"/*") {
                let end = self.s[self.i + 2..].windows(2).position(|w| w == b"*/");
                self.i = end.map_or(self.s.len(), |e| self.i + e + 4);
            } else {
                return *self.s.get(self.i).unwrap_or(&0);
            }
        }
    }
    fn take(&mut self, f: impl Fn(u8) -> bool) -> String {
        let start = self.i;
        while self.s.get(self.i).is_some_and(|c| f(*c)) {
            self.i += 1;
        }
        String::from_utf8_lossy(&self.s[start..self.i]).into_owned()
    }
    fn expect(&mut self, c: u8) -> Option<()> {
        (self.peek() == c).then(|| self.i += 1)
    }
    fn name(&mut self) -> String {
        self.peek();
        self.take(|c| c.is_ascii_alphanumeric() || c == b'_' || c == b'-')
    }
    fn list(&mut self, depth: usize) -> Option<Vec<V>> {
        if depth > 64 {
            return None;
        }
        self.expect(b'(')?;
        let mut out = vec![];
        loop {
            match self.peek() {
                b')' => {
                    self.i += 1;
                    return Some(out);
                }
                b',' => self.i += 1,
                b'(' => out.push(V::List(self.list(depth + 1)?)),
                b'#' => {
                    self.i += 1;
                    out.push(V::Ref(self.take(|c| c.is_ascii_digit()).parse().ok()?));
                }
                b'\'' => out.push(V::Word(self.string()?)),
                b'.' => {
                    self.i += 1;
                    let w = self.take(|c| c != b'.' && c != b')');
                    self.expect(b'.')?;
                    out.push(V::Word(w));
                }
                b'$' | b'*' => {
                    self.i += 1;
                    out.push(V::Other);
                }
                b'"' => {
                    self.i += 1;
                    self.take(|c| c != b'"');
                    self.i += 1;
                    out.push(V::Other);
                }
                c if c.is_ascii_digit() || c == b'-' || c == b'+' => {
                    let n = self.take(|c| c.is_ascii_digit() || b"+-.eE".contains(&c));
                    out.push(V::Num(n.parse().ok()?));
                }
                c if c.is_ascii_alphabetic() => {
                    self.name(); // typed value, such as LENGTH_MEASURE(1.)
                    out.push(V::List(self.list(depth + 1)?));
                }
                _ => return None,
            }
        }
    }
    fn string(&mut self) -> Option<String> {
        self.expect(b'\'')?;
        let mut out = String::new();
        loop {
            out += &self.take(|c| c != b'\'');
            self.i += 1;
            match self.s.get(self.i) {
                Some(b'\'') => {
                    out.push('\'');
                    self.i += 1;
                }
                Some(_) => return Some(out),
                None => return None,
            }
        }
    }
    fn entity(&mut self) -> Option<(u64, Entity)> {
        self.expect(b'#')?;
        let id = self.take(|c| c.is_ascii_digit()).parse().ok()?;
        self.expect(b'=')?;
        let mut e = vec![];
        if self.peek() == b'(' {
            self.i += 1;
            while self.peek() != b')' {
                let n = self.name();
                e.push((n, self.list(0)?));
            }
            self.i += 1;
        } else {
            let n = self.name();
            e.push((n, self.list(0)?));
        }
        self.expect(b';')?;
        Some((id, e))
    }
}

type P3 = [f64; 3];
fn dot(a: P3, b: P3) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
fn cross(a: P3, b: P3) -> P3 {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}
fn sub(a: P3, b: P3) -> P3 {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
fn unit(a: P3) -> Option<P3> {
    let n = dot(a, a).sqrt();
    (n.is_finite() && n > 1e-12).then(|| a.map(|x| x / n))
}

struct Model(HashMap<u64, Entity>);

impl Model {
    fn get(&self, v: &V, name: &str) -> Option<&Vec<V>> {
        let V::Ref(id) = v else { return None };
        self.0.get(id)?.iter().find(|(n, _)| n == name).map(|(_, a)| a)
    }
    fn triple(&self, v: &V, name: &str) -> Option<P3> {
        let V::List(l) = self.get(v, name)?.get(1)? else { return None };
        match l[..] {
            [V::Num(a), V::Num(b), V::Num(c)] => Some([a, b, c]),
            _ => None,
        }
    }
    /// (origin, axis)
    fn placement(&self, v: &V) -> Option<(P3, P3)> {
        let a = self.get(v, "AXIS2_PLACEMENT_3D")?;
        let z = match a.get(2)? {
            V::Other => [0., 0., 1.],
            d => self.triple(d, "DIRECTION")?,
        };
        Some((self.triple(a.get(1)?, "CARTESIAN_POINT")?, unit(z)?))
    }
    /// Largest arc, in radians, that bounds this face on a circle.
    fn sweep(&self, bounds: &V) -> Option<f64> {
        let V::List(bounds) = bounds else { return None };
        let mut best = 0f64;
        for b in bounds {
            let Some(b) = self.get(b, "FACE_OUTER_BOUND").or_else(|| self.get(b, "FACE_BOUND")) else { continue };
            let Some(lp) = self.get(b.get(1)?, "EDGE_LOOP") else { continue };
            let V::List(edges) = lp.get(1)? else { return None };
            for e in edges {
                let edge = self.get(self.get(e, "ORIENTED_EDGE")?.get(3)?, "EDGE_CURVE")?;
                // Some exporters wrap the circle in a surface curve.
                let curve = ["SURFACE_CURVE", "SEAM_CURVE"]
                    .iter()
                    .find_map(|n| self.get(&edge[3], n))
                    .and_then(|c| c.get(1))
                    .unwrap_or(edge.get(3)?);
                let Some(circle) = self.get(curve, "CIRCLE") else { continue };
                let (o, z) = self.placement(circle.get(1)?)?;
                let pt = |v: &V| self.triple(self.get(v, "VERTEX_POINT")?.get(1)?, "CARTESIAN_POINT");
                let (a, b) = (sub(pt(&edge[1])?, o), sub(pt(&edge[2])?, o));
                let mut t = dot(cross(a, b), z).atan2(dot(a, b));
                if matches!(edge.get(4), Some(V::Word(w)) if w == "F") {
                    t = -t;
                }
                if t <= 1e-6 {
                    t += std::f64::consts::TAU; // same start and end: a full circle
                }
                best = best.max(t);
            }
        }
        Some(best)
    }
    fn scale(&self) -> Result<f64, String> {
        let mut scales = vec![];
        for e in self.0.values().filter(|e| e.iter().any(|(n, _)| n == "LENGTH_UNIT")) {
            let part = |n: &str| e.iter().find(|(m, _)| m == n).map(|(_, a)| a);
            if let Some(a) = part("CONVERSION_BASED_UNIT") {
                match a.first() {
                    Some(V::Word(w)) if w.eq_ignore_ascii_case("inch") => return Ok(25.4),
                    _ => return Err("unsupported length unit (export in mm or inch)".into()),
                }
            }
            match part("SI_UNIT").and_then(|a| a.first()) {
                Some(V::Word(w)) if w == "MILLI" => scales.push(1.),
                Some(V::Word(w)) if w == "CENTI" => scales.push(10.),
                Some(V::Other) => scales.push(1000.),
                _ => return Err("unsupported length unit (export in mm or inch)".into()),
            }
        }
        match scales[..] {
            [a, ref rest @ ..] if rest.iter().all(|x| *x == a) => Ok(a),
            _ => Err("the file has no single length unit".into()),
        }
    }
}

pub fn read(text: &str) -> Result<Vec<Feature>, String> {
    if !text.trim_start().starts_with("ISO-10303-21") {
        return Err("this is not a STEP file".into());
    }
    let start = text.find("DATA;").ok_or("the STEP file has no DATA section")? + 5;
    let mut p = Parser { s: text.as_bytes(), i: start };
    let mut m = Model(HashMap::new());
    while p.peek() == b'#' {
        let at = p.i;
        let (id, e) = p.entity().ok_or_else(|| format!("cannot read the STEP data at byte {at}"))?;
        m.0.insert(id, e);
    }
    if !text[p.i.min(text.len())..].starts_with("ENDSEC") {
        return Err(format!("cannot read the STEP data at byte {}", p.i));
    }
    let has = |n: &str| m.0.values().flatten().any(|(x, _)| x == n);
    // Instances have transforms that this reader does not apply.
    if has("NEXT_ASSEMBLY_USAGE_OCCURRENCE") || has("MAPPED_ITEM") {
        return Err("this is an assembly; export and check each part as its own STEP file".into());
    }
    if !has("MANIFOLD_SOLID_BREP") {
        return Err("the file has no solid body".into());
    }
    let scale = m.scale()?;

    // Faces on one axis with one radius and one side are one feature.
    let mut groups: BTreeMap<[i64; 8], (Feature, f64)> = BTreeMap::new();
    for (id, e) in &m.0 {
        let Some((_, face)) = e.iter().find(|(n, _)| n == "ADVANCED_FACE") else { continue };
        let Some(cyl) = face.get(2).and_then(|s| m.get(s, "CYLINDRICAL_SURFACE")) else { continue };
        let bad = || format!("cannot read the cylinder of face #{id}");
        let (o, mut z) = cyl.get(1).and_then(|a| m.placement(a)).ok_or_else(bad)?;
        let Some(V::Num(r)) = cyl.get(2) else { return Err(bad()) };
        let angle = m.sweep(&face[1]).ok_or_else(bad)?;
        // The surface normal points away from the axis. A reversed face has material outside: a hole.
        let hole = match face.get(3) {
            Some(V::Word(w)) => w == "F",
            _ => return Err(bad()),
        };
        if z.iter().find(|x| x.abs() > 1e-6).is_some_and(|x| *x < 0.) {
            z = z.map(|x| -x);
        }
        // The axis point nearest to the model origin identifies the axis.
        let t = dot(o, z);
        let foot = [0, 1, 2].map(|i| (o[i] - t * z[i]) * scale);
        let d = 2. * r * scale;
        let q = |x: f64, s: f64| (x * s).round() as i64;
        let key = [
            q(foot[0], 1e3), q(foot[1], 1e3), q(foot[2], 1e3),
            q(z[0], 1e5), q(z[1], 1e5), q(z[2], 1e5),
            q(d, 1e4), hole as i64,
        ];
        let f = Feature {
            kind: if hole { Kind::Hole } else { Kind::Shaft },
            diameter_mm: (d * 1e6).round() / 1e6,
            axis: z,
            origin_mm: foot.map(|x| (x * 1e6).round() / 1e6 + 0.),
        };
        groups.entry(key).or_insert((f, 0.)).1 += angle;
    }
    Ok(groups
        .into_values()
        .map(|(mut f, a)| {
            if a < std::f64::consts::TAU - 1e-3 {
                f.kind = Kind::Partial;
            }
            f
        })
        .collect())
}

pub fn load(path: &str) -> Result<Vec<Feature>, String> {
    let bytes = std::fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    read(&String::from_utf8_lossy(&bytes)).map_err(|e| format!("{path}: {e}"))
}
