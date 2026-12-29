//! Rectangular plate with a centered four-hole pattern. Coordinates in mm.
use crate::{checks, model, standards, step};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{fmt::Write, fs::OpenOptions, io::Write as _, path::Path};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Plate {
    width: f64,
    height: f64,
    thickness: f64,
    screw: String,
    pitch: Option<[f64; 2]>,
    inset: Option<f64>,
}

// #1..21 contain product metadata, units and global axes. #22 is the shell.
struct Brep {
    data: String,
    next: usize,
}

fn refs(ids: &[usize]) -> String {
    ids.iter()
        .map(|i| format!("#{i}"))
        .collect::<Vec<_>>()
        .join(",")
}

impl Brep {
    fn add(&mut self, entity: String) -> usize {
        self.next += 1;
        writeln!(self.data, "#{}={entity};", self.next).unwrap();
        self.next
    }
    fn point(&mut self, [x, y, z]: [f64; 3]) -> usize {
        self.add(format!("CARTESIAN_POINT('',({x:.9},{y:.9},{z:.9}))"))
    }
    fn axis(&mut self, p: [f64; 3], normal: usize, x: usize) -> usize {
        let o = self.point(p);
        self.add(format!("AXIS2_PLACEMENT_3D('',#{o},#{normal},#{x})"))
    }
    fn vertex(&mut self, p: [f64; 3]) -> (usize, usize) {
        let o = self.point(p);
        (self.add(format!("VERTEX_POINT('',#{o})")), o)
    }
    fn line(&mut self, (a, p): (usize, usize), (b, _): (usize, usize), dir: usize) -> usize {
        let v = self.add(format!("VECTOR('',#{dir},1.)"));
        let l = self.add(format!("LINE('',#{p},#{v})"));
        self.add(format!("EDGE_CURVE('',#{a},#{b},#{l},.T.)"))
    }
    fn bound(&mut self, edges: &[(usize, bool)], outer: bool) -> usize {
        let oriented: Vec<_> = edges
            .iter()
            .map(|(id, forward)| {
                let sense = if *forward { "T" } else { "F" };
                self.add(format!("ORIENTED_EDGE('',*,*,#{id},.{sense}.)"))
            })
            .collect();
        let lp = self.add(format!("EDGE_LOOP('',({}))", refs(&oriented)));
        let kind = if outer {
            "FACE_OUTER_BOUND"
        } else {
            "FACE_BOUND"
        };
        self.add(format!("{kind}('',#{lp},.T.)"))
    }
    fn plane(&mut self, bounds: &[usize], axis: usize) -> usize {
        let s = self.add(format!("PLANE('',#{axis})"));
        self.add(format!("ADVANCED_FACE('',({}),#{s},.T.)", refs(bounds)))
    }
}

impl Plate {
    fn solid(&self, centers: &[[f64; 2]], r: f64) -> String {
        let mut b = Brep {
            data: include_str!("plate.step.in").into(),
            next: 22,
        };
        let mut faces = vec![];
        let y = b.add("DIRECTION('',(0.,1.,0.))".into());
        let nx = b.add("DIRECTION('',(-1.,0.,0.))".into());
        let ny = b.add("DIRECTION('',(0.,-1.,0.))".into());
        let nz = b.add("DIRECTION('',(0.,0.,-1.))".into());
        let (w, h, t) = (self.width / 2., self.height / 2., self.thickness);
        let corners = [[-w, -h], [w, -h], [w, h], [-w, h]];
        let vertices = [0., t].map(|z| corners.map(|[x, y]| b.vertex([x, y, z])));
        let rings = vertices
            .map(|v| [0, 1, 2, 3].map(|i| b.line(v[i], v[(i + 1) % 4], [14, y, nx, ny][i])));
        let vertical = [0, 1, 2, 3].map(|i| b.line(vertices[0][i], vertices[1][i], 13));
        for i in 0..4 {
            let [x, yy] = corners[i];
            let axis = b.axis([x, yy, 0.], [ny, 14, y, nx][i], 13);
            let lp = b.bound(
                &[
                    (rings[0][i], true),
                    (vertical[(i + 1) % 4], true),
                    (rings[1][i], false),
                    (vertical[i], false),
                ],
                true,
            );
            faces.push(b.plane(&[lp], axis));
        }
        let mut bottom = vec![b.bound(&[3, 2, 1, 0].map(|i| (rings[0][i], false)), true)];
        let mut top = vec![b.bound(&rings[1].map(|e| (e, true)), true)];
        for &[x, y] in centers {
            let ends = [0., t].map(|z| {
                let axis = b.axis([x, y, z], 13, 14);
                let v = b.vertex([x + r, y, z]);
                let c = b.add(format!("CIRCLE('',#{axis},{r:.9})"));
                let edge = b.add(format!("EDGE_CURVE('',#{0},#{0},#{c},.T.)", v.0));
                (v, axis, edge)
            });
            let [(lo, axis, a), (hi, _, c)] = ends;
            bottom.push(b.bound(&[(a, true)], false));
            top.push(b.bound(&[(c, false)], false));
            // Traverse the seam twice, in opposite directions, on the inward-facing cylinder.
            let seam = b.line(lo, hi, 13);
            let lp = b.bound(&[(a, false), (seam, true), (c, true), (seam, false)], true);
            let s = b.add(format!("CYLINDRICAL_SURFACE('',#{axis},{r:.9})"));
            faces.push(b.add(format!("ADVANCED_FACE('',(#{lp}),#{s},.F.)")));
        }
        let low = b.axis([0.; 3], nz, 14);
        let high = b.axis([0., 0., t], 13, 14);
        faces.push(b.plane(&bottom, low));
        faces.push(b.plane(&top, high));
        format!(
            "{}#22=CLOSED_SHELL('',({}));\nENDSEC;\nEND-ISO-10303-21;\n",
            b.data,
            refs(&faces)
        )
    }

    pub fn generate(&self, path: &str) -> Result<Value, String> {
        if !Path::new(path)
            .extension()
            .is_some_and(|e| e.eq_ignore_ascii_case("step"))
        {
            return Err("use a new .step file".into());
        }
        let (centers, d) = self.pattern()?;
        self.write_pattern(path, &centers, d)
    }
    fn pattern(&self) -> Result<([[f64; 2]; 4], f64), String> {
        let d = standards::clearance_hole(&self.screw)?.1;
        let (w, h, t) = (self.width, self.height, self.thickness);
        let [px, py] = match (self.pitch, self.inset) {
            (Some(p), None) => p,
            (None, Some(i)) => [w - 2. * i, h - 2. * i],
            _ => return Err("provide either pitch [x,y] or one inset from all edges".into()),
        };
        if ![w, h, t, px, py]
            .iter()
            .all(|x| (0.001..=100000.).contains(x))
        {
            return Err("dimensions and pitch must be 0.001 to 100000 mm".into());
        }
        if px - d < 0.001
            || py - d < 0.001
            || (w - px - d) / 2. < 0.001
            || (h - py - d) / 2. < 0.001
        {
            return Err(format!("holes of diameter {d} mm need at least 0.001 mm geometric separation from edges and each other. Adjust pitch or plate size"));
        }
        let centers = [
            [-px / 2., -py / 2.],
            [-px / 2., py / 2.],
            [px / 2., -py / 2.],
            [px / 2., py / 2.],
        ];
        Ok((centers, d))
    }

    pub fn board_plate(
        board: &crate::pcb::Board,
        t: f64,
        screw: String,
        path: &str,
    ) -> Result<Value, String> {
        let (w, h) = (board.width, board.height);
        let d = standards::clearance_hole(&screw)?.1;
        if board.holes.is_empty() || !(0.01..=10000.).contains(&t) {
            return Err("need mounting holes and positive thickness".into());
        }
        let mut centers: Vec<[f64; 2]> = vec![];
        for &[x, y, drill] in &board.holes {
            if drill < standards::clearance_hole(&screw)?.0
                || x.min(w - x).min(y).min(h - y) - d / 2. < 0.001
                || centers
                    .iter()
                    .any(|[a, b]| (x - w / 2. - a).hypot(y - h / 2. - b) - d < 0.001)
            {
                return Err("incompatible mounting pattern or screw".into());
            }
            centers.push([x - w / 2., y - h / 2.]);
        }
        Self {
            width: w,
            height: h,
            thickness: t,
            screw,
            pitch: None,
            inset: None,
        }
        .write_pattern(path, &centers, d)
    }
    fn write_pattern(&self, path: &str, centers: &[[f64; 2]], d: f64) -> Result<Value, String> {
        let data = self.verified(centers, d)?;
        let (w, h, t) = (self.width, self.height, self.thickness);
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(path)
            .map_err(|e| format!("{path}: {e}"))?;
        file.write_all(data.as_bytes()).map_err(|e| e.to_string())?;
        Ok(
            json!({"step_path":path,"verdict":"pass","size_mm":[w,h,t],"screw":self.screw,"diameter_mm":d,"centers_mm":centers,"basis":"ISO 273 medium clearance. STEP hole count, centers and diameters checked. Strength, manufacturing margins and mating parts unchecked."}),
        )
    }
    fn verified(&self, centers: &[[f64; 2]], d: f64) -> Result<String, String> {
        let data = self.solid(centers, d / 2.);
        let features = step::read(&data)?;
        let project=model::parse(&format!("[project]\nname='Plate'\n[[hole]]\nname='Mounts'\npurpose='clearance'\nsize='{}'\ncount={}",self.screw,centers.len()))?;
        let report = checks::run(&project, Some(&features))?;
        if report.verdict != checks::Verdict::Pass
            || features.len() != centers.len()
            || !centers.iter().all(|[x, y]| {
                features.iter().any(|f| {
                    f.kind == step::Kind::Hole
                        && (f.diameter_mm - d).abs() < 1e-6
                        && (f.origin_mm[0] - x).abs() < 1e-6
                        && (f.origin_mm[1] - y).abs() < 1e-6
                })
            })
        {
            return Err("generated STEP failed hole verification".into());
        }
        Ok(data)
    }
}

#[cfg(target_arch = "wasm32")]
mod web {
    use super::*;
    use std::cell::RefCell;
    thread_local! {static DATA: RefCell<Vec<u8>>=const{RefCell::new(Vec::new())};}
    // The returned buffer is borrowed until the next generate call.
    #[no_mangle]
    pub extern "C" fn generate(
        width: f64,
        height: f64,
        thickness: f64,
        inset: f64,
        size: u32,
    ) -> usize {
        let plate = Plate {
            width,
            height,
            thickness,
            inset: Some(inset),
            screw: format!("M{size}"),
            pitch: None,
        };
        let result = plate
            .pattern()
            .and_then(|(centers, d)| {
                let step = plate.verified(&centers, d)?;
                Ok(json!({"centers":centers,"diameter":d,"step":step}))
            })
            .unwrap_or_else(|e| json!({"error":e}));
        DATA.with(|buffer| {
            let mut bytes = buffer.borrow_mut();
            *bytes = result.to_string().into_bytes();
            bytes.len()
        })
    }
    #[no_mangle]
    pub extern "C" fn data_ptr() -> *const u8 {
        DATA.with(|b| b.borrow().as_ptr())
    }
}
