use crate::model::*;
use crate::standards as std_;
use crate::step::{Feature, Kind};
use serde::Serialize;
use std::collections::BTreeMap;

#[derive(Serialize)]
pub struct Check {
    pub kind: &'static str,
    pub name: String,
    pub pass: bool,
    pub summary: String,
    pub values: BTreeMap<String, f64>,
    /// What to change. Present only on failure.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub fix: Option<String>,
    /// Method, assumptions and limits of the check.
    pub basis: &'static str,
}

#[derive(Serialize, PartialEq, Debug, Clone, Copy)]
#[serde(rename_all = "snake_case")]
pub enum Verdict {
    Pass,
    Fail,
    /// Nothing failed, but `open` lists things that no check covers.
    Incomplete,
}

#[derive(Serialize)]
pub struct Report {
    pub project: String,
    pub verdict: Verdict,
    pub checks: Vec<Check>,
    pub open: Vec<String>,
}

fn positive(what: &str, v: f64) -> Result<f64, String> {
    if v.is_finite() && v > 0. {
        Ok(v)
    } else {
        Err(format!("{what} must be more than 0"))
    }
}
fn non_negative(what: &str, v: f64) -> Result<f64, String> {
    if v.is_finite() && v >= 0. {
        Ok(v)
    } else {
        Err(format!("{what} must be 0 or more"))
    }
}
fn range(min: f64, max: f64) -> Result<(), String> {
    if min.is_finite() && max.is_finite() && min <= max {
        Ok(())
    } else {
        Err("min must be a number that is not more than max".into())
    }
}
fn vals(v: &[(&str, f64)]) -> BTreeMap<String, f64> {
    v.iter().map(|(k, x)| (k.to_string(), *x)).collect()
}

/// `cad` holds the features read from the STEP file, if there is one.
pub fn run(p: &Project, cad: Option<&[Feature]>) -> Result<Report, String> {
    let mut checks = vec![];
    let mut open = vec![];
    macro_rules! each {
        ($list:expr, $f:expr, $kind:literal) => {
            for x in &$list {
                checks.push($f(x).map_err(|e| format!("{} '{}': {e}", $kind, x.name))?);
            }
        };
    }
    each!(p.thermal, thermal, "thermal");
    each!(p.manufacturing, manufacturing, "manufacturing");
    each!(p.beam, beam, "beam");
    each!(p.fit, fit, "fit");
    each!(p.stack, stack, "stack");
    each!(p.bolt, bolt, "bolt");
    each!(p.derate, derate, "derate");
    each!(p.shaft, shaft, "shaft");
    each!(p.column, column, "column");
    each!(p.shear, shear, "shear");
    each!(p.plate, plate, "plate");
    each!(p.bearing, bearing, "bearing");
    if checks.is_empty() && p.hole.is_empty() {
        open.push("The project declares no checks.".into());
    }
    for h in &p.hole {
        match (&h.centers_xy, h.position_tolerance_mm) {
            (None, None) => (),
            (Some(points), Some(tol)) if points.len() == h.count && h.count > 0
                && points.iter().flatten().all(|v| v.is_finite())
                && tol.is_finite() && tol >= 0. => (),
            _ => return Err(format!("hole '{}': supply one finite centers_xy pair per hole and a nonnegative position_tolerance_mm together", h.name)),
        }
    }
    match cad {
        Some(f) => geometry(p, f, &mut checks, &mut open)?,
        None => open.push("No STEP file was given, so no declared size is verified against the model.".into()),
    }
    let verdict = if checks.iter().any(|c| !c.pass) {
        Verdict::Fail
    } else if open.is_empty() {
        Verdict::Pass
    } else {
        Verdict::Incomplete
    };
    Ok(Report { project: p.project.name.clone(), verdict, checks, open })
}

/// CAD size comparison tolerance, mm. Absorbs export rounding only.
const CAD_EPS: f64 = 0.001;

// Require a unique candidate per target. A second declaration cannot reuse a hole.
fn hole_position(name: &str, points: &[[f64; 2]], tol: f64, (lo, hi): (f64, f64),
                 cad: &[Feature], claimed: &mut [bool]) -> Check {
    let mut matched = 0;
    let mut first_problem = None;
    for &[x, y] in points {
        let mut hits = cad.iter().enumerate().filter(|(_, f)| {
            f.kind == Kind::Hole && (lo - CAD_EPS..=hi + CAD_EPS).contains(&f.diameter_mm)
                && f.axis[0].hypot(f.axis[1]) <= 1e-8
                && (f.origin_mm[0] - x).hypot(f.origin_mm[1] - y) <= tol + 1e-10
        });
        match (hits.next(), hits.next()) {
            (Some((i, _)), None) if !claimed[i] => {
                claimed[i] = true;
                matched += 1;
            }
            _ => { first_problem.get_or_insert((x, y)); }
        }
    }
    Check {
        kind: "hole_position",
        name: name.into(),
        pass: first_problem.is_none(),
        summary: format!("{matched}/{} unique XY centers within {tol} mm radial error", points.len()),
        values: vals(&[("matched", matched as f64), ("declared", points.len() as f64), ("tolerance_mm", tol)]),
        fix: first_problem.map(|(x, y)| format!("Check the STEP origin and hole pattern. Expected one distinct Z-parallel hole at ({x}, {y}) mm within {tol} mm.")),
        basis: "Radial XY distance in the STEP frame. Requires unique, non-reused Z-parallel holes in the specified diameter range. Excludes depth, edge distance, GD&T and manufacturing variation.",
    }
}

fn geometry(p: &Project, cad: &[Feature], checks: &mut Vec<Check>, open: &mut Vec<String>) -> Result<(), String> {
    let mut used = vec![false; cad.len()];
    let mut positioned = vec![false; cad.len()];
    // Two declarations can ask for the same size, so add up what they need.
    let mut groups: Vec<(f64, f64, f64, usize, Vec<&str>, String)> = vec![];
    for h in &p.hole {
        let at = |e| format!("hole '{}': {e}", h.name);
        if h.count == 0 {
            return Err(at("count must be 1 or more".into()));
        }
        let (lo, best, hi) = match h.purpose {
            HolePurpose::Clearance => std_::clearance_hole(&h.size).map_err(at)?,
            HolePurpose::Tapped => std_::tap_hole(&h.size).map_err(at)?,
        };
        if let (Some(points), Some(tol)) = (&h.centers_xy, h.position_tolerance_mm) {
            checks.push(hole_position(&h.name, points, tol, (lo, hi), cad, &mut positioned));
        }
        match groups.iter_mut().find(|g| g.0 == lo && g.2 == hi) {
            Some(g) => {
                g.3 += h.count;
                g.4.push(&h.name);
            }
            None => {
                let what = if h.purpose == HolePurpose::Tapped { "tap drill" } else { "clearance" };
                groups.push((lo, best, hi, h.count, vec![&h.name], format!("{} {what}", h.size)));
            }
        }
    }
    for (lo, best, hi, want, names, what) in groups {
        let mut found = 0;
        for (f, u) in cad.iter().zip(&mut used) {
            if f.kind == Kind::Hole && f.diameter_mm >= lo - CAD_EPS && f.diameter_mm <= hi + CAD_EPS {
                found += 1;
                *u = true;
            }
        }
        let pass = found == want;
        checks.push(Check {
            kind: "hole",
            name: names.join(" + "),
            pass,
            summary: format!("{what}: model has {found} holes from {lo} to {hi} mm, declared {want}"),
            values: vals(&[("found", found as f64), ("declared", want as f64), ("min_mm", lo), ("max_mm", hi), ("preferred_mm", best)]),
            fix: (!pass).then(|| format!("Model these holes at {best} mm, or correct the declared count. See 'open' for holes with no declaration.")),
            basis: "Diameters read from the STEP file. ISO 273 range for clearance holes, ISO 965-1 6H minor diameter for tapped holes (coarse). Holes on one axis count once. Not included: depth, thread engagement, edge distance, position.",
        });
    }
    for x in &p.fit {
        let mut found = 0;
        for (f, u) in cad.iter().zip(&mut used) {
            if f.kind != Kind::Partial && (f.diameter_mm - x.diameter).abs() <= CAD_EPS {
                found += 1;
                *u = true;
            }
        }
        checks.push(Check {
            kind: "fit_geometry",
            name: x.name.clone(),
            pass: found > 0,
            summary: format!("model has {found} cylinders of {} mm", x.diameter),
            values: vals(&[("found", found as f64)]),
            fix: (found == 0).then(|| format!("Model the hole or shaft at the nominal {} mm. The tolerance class goes on the drawing.", x.diameter)),
            basis: "Diameters read from the STEP file, at nominal size.",
        });
    }
    for (f, u) in cad.iter().zip(&used) {
        if !u && f.kind != Kind::Partial {
            let k = if f.kind == Kind::Hole { "Hole" } else { "Shaft or boss" };
            let o = f.origin_mm;
            open.push(format!(
                "{k} of {:.3} mm on the axis through ({:.2}, {:.2}, {:.2}) has no [[hole]] or [[fit]] declaration.",
                f.diameter_mm, o[0], o[1], o[2]
            ));
        }
    }
    Ok(())
}

fn elastic(material: &Option<String>, sy: Option<f64>, e: Option<f64>) -> Result<(f64, f64), String> {
    match (material, sy, e) {
        (Some(m), None, None) => std_::material(m),
        (None, Some(y), Some(e)) => Ok((positive("yield_mpa", y)?, positive("e_gpa", e)?)),
        _ => Err("give either material, or both yield_mpa and e_gpa".into()),
    }
}

fn beam(b: &Beam) -> Result<Check, String> {
    let l = positive("length", b.length)?;
    let f = positive("load_n", b.load_n)?;
    let want = positive("safety_factor", b.safety_factor)?;
    let (sy, e) = elastic(&b.material, b.yield_mpa, b.e_gpa)?;
    let (i, c) = match (b.width, b.height, b.diameter) {
        (Some(w), Some(h), None) => {
            let (w, h) = (positive("width", w)?, positive("height", h)?);
            (w * h.powi(3) / 12., h / 2.)
        }
        (None, None, Some(d)) => {
            let d = positive("diameter", d)?;
            (std::f64::consts::PI * d.powi(4) / 64., d / 2.)
        }
        _ => return Err("give either width and height, or diameter".into()),
    };
    let (m, k) = match b.support {
        Support::Cantilever => (f * l, 3.),
        Support::SimplySupported => (f * l / 4., 48.),
    };
    let stress = m * c / i;
    let defl = f * l.powi(3) / (k * e * 1000. * i);
    let sf = sy / stress;
    let mut v = vals(&[
        ("stress_mpa", stress),
        ("safety_factor", sf),
        ("required_safety_factor", want),
        ("deflection_mm", defl),
    ]);
    let mut pass = sf >= want;
    if let Some(max) = b.max_deflection {
        pass &= defl <= positive("max_deflection", max)?;
        v.insert("max_deflection_mm".into(), max);
    }
    Ok(Check {
        kind: "beam",
        name: b.name.clone(),
        pass,
        summary: format!(
            "stress {stress:.1} MPa, safety factor {sf:.2} (need {want:.2}), deflection {defl:.3} mm"
        ),
        values: v,
        fix: (!pass).then(|| {
            "Make the section taller in the load direction first: stiffness grows with height cubed. Or shorten the beam.".into()
        }),
        basis: "Linear elastic bending, static point load. Not included: self-weight, shear, holes, stress concentration, buckling, fatigue, impact.",
    })
}

fn fit(f: &Fit) -> Result<Check, String> {
    let (hl, hu) = std_::hole(&f.hole, f.diameter)?;
    let (sl, su) = std_::shaft(&f.shaft, f.diameter)?;
    let (min, max) = (hl - su, hu - sl);
    let pass = match f.want {
        FitKind::Clearance => min >= 0.,
        FitKind::Transition => min < 0. && max > 0.,
        FitKind::Interference => max <= 0.,
    };
    let d = f.diameter;
    Ok(Check {
        kind: "fit",
        name: f.name.clone(),
        pass,
        summary: format!(
            "{d} {}/{}: make hole {:.3} to {:.3} mm, shaft {:.3} to {:.3} mm; clearance {min:.0} to {max:.0} um (negative = interference)",
            f.hole, f.shaft,
            d + hl / 1000., d + hu / 1000., d + sl / 1000., d + su / 1000.
        ),
        values: vals(&[
            ("hole_min_mm", d + hl / 1000.),
            ("hole_max_mm", d + hu / 1000.),
            ("shaft_min_mm", d + sl / 1000.),
            ("shaft_max_mm", d + su / 1000.),
            ("min_clearance_um", min),
            ("max_clearance_um", max),
        ]),
        fix: (!pass).then(|| {
            match f.want {
                FitKind::Clearance => "For a part that slides or turns, try H7/g6 (close) or H8/f7 (looser).",
                FitKind::Transition => "For accurate location with light assembly force, try H7/k6.",
                FitKind::Interference => "For a press fit, try H7/p6.",
            }
            .into()
        }),
        basis: "ISO 286 limits at 20 C, hole basis. Not included: form error, coating, thermal growth, hub stress from a press fit.",
    })
}

/// Deterministic generator, so the same file always gives the same report.
struct Rng(u64);
impl Rng {
    fn unit(&mut self) -> f64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64
    }
    fn normal(&mut self) -> f64 {
        let r = (-2. * (1. - self.unit()).ln()).sqrt();
        r * (std::f64::consts::TAU * self.unit()).cos()
    }
}

fn stack(s: &Stack) -> Result<Check, String> {
    range(s.min, s.max)?;
    if s.link.is_empty() {
        return Err("add at least one link".into());
    }
    let (mut nominal, mut mean, mut lo, mut hi, mut sq) = (0., 0., 0., 0., 0.);
    let mut parts = vec![];
    for l in &s.link {
        let at = |e| format!("link '{}': {e}", l.name);
        if l.dir != 1 && l.dir != -1 {
            return Err(at("dir must be 1 or -1".to_string()));
        }
        positive("nominal", l.nominal).map_err(at)?;
        non_negative("plus", l.plus).map_err(at)?;
        non_negative("minus", l.minus).map_err(at)?;
        let d = l.dir as f64;
        let half = (l.plus + l.minus) / 2.;
        let centre = d * (l.nominal + (l.plus - l.minus) / 2.);
        nominal += d * l.nominal;
        mean += centre;
        lo += centre - half;
        hi += centre + half;
        sq += half * half;
        parts.push((l.name.as_str(), centre, half));
    }
    let rss = f64::sqrt(sq);
    let mut rng = Rng(1);
    const N: usize = 100_000;
    const EPS: f64 = 1e-9; // absorbs float rounding at an exact limit
    let inside = |a: f64, b: f64| a >= s.min - EPS && b <= s.max + EPS;
    let good = (0..N)
        .filter(|_| {
            let x: f64 = parts.iter().map(|(_, c, h)| c + h / 3. * rng.normal()).sum();
            inside(x, x)
        })
        .count();
    let yield_pct = 100. * good as f64 / N as f64;
    let wc_ok = inside(lo, hi);
    let rss_ok = inside(mean - rss, mean + rss);
    let pass = if s.method == Method::Rss { rss_ok } else { wc_ok };
    let mut v = vals(&[
        ("nominal_mm", nominal),
        ("worst_min_mm", lo),
        ("worst_max_mm", hi),
        ("rss_min_mm", mean - rss),
        ("rss_max_mm", mean + rss),
        ("monte_carlo_yield_pct", yield_pct),
    ]);
    for (n, _, h) in &parts {
        // Sum, so two links with the same name are not lost.
        *v.entry(format!("share_pct:{n}")).or_insert(0.) +=
            if sq > 0. { 100. * h * h / sq } else { 0. };
    }
    let big = parts.iter().max_by(|a, b| a.2.total_cmp(&b.2)).unwrap().0;
    let fix = (!pass).then(|| {
        let target = (s.min + s.max) / 2.;
        let spread = if s.method == Method::Rss { 2. * rss } else { hi - lo };
        if spread <= s.max - s.min + EPS {
            format!("The spread fits, but it is off centre. Change a nominal size to move the gap by {:+.3} mm.", target - mean)
        } else {
            format!("The spread is too wide. Tighten '{big}' first (largest tolerance), or use fewer parts.")
        }
    });
    Ok(Check {
        kind: "stack",
        name: s.name.clone(),
        pass,
        summary: format!(
            "gap {lo:.3} to {hi:.3} mm worst case, {:.3} to {:.3} mm RSS, allowed {} to {}; simulated yield {yield_pct:.2}%",
            mean - rss, mean + rss, s.min, s.max
        ),
        values: v,
        fix,
        basis: "1D stack, independent parts. RSS and Monte Carlo assume centred normal processes with tolerance = 3 sigma. Not included: GD&T, tilt, temperature.",
    })
}

fn bolt(b: &Bolt) -> Result<Check, String> {
    let (d, area) = std_::thread(&b.size)?;
    let proof = std_::proof(&b.class, d)? * area;
    let p = non_negative("load_n", b.load_n)?;
    let want = positive("safety_factor", b.safety_factor)?;
    let k = positive("nut_factor", b.nut_factor)?;
    let c = b.joint_constant;
    if !(0. ..=1.).contains(&c) {
        return Err("joint_constant must be from 0 to 1".into());
    }
    let preload = 0.75 * proof;
    let total = preload + c * p;
    let clamp = preload - (1. - c) * p;
    // Both factors apply to the external load, not to the preload.
    let max_load = |room: f64, share: f64| if share * p > 0. { room / (share * p) } else { f64::MAX };
    let n = max_load(proof - preload, c).min(max_load(preload, 1. - c));
    let pass = n >= want;
    let torque = k * preload * d / 1000.;
    let shown = if n == f64::MAX { "no external load".into() } else { format!("load factor {n:.2} (need {want:.2})") };
    let mut v = vals(&[
        ("preload_n", preload),
        ("torque_nm", torque),
        ("bolt_tension_n", total),
        ("proof_load_n", proof),
        ("clamp_left_n", clamp),
        ("required_load_factor", want),
    ]);
    if n != f64::MAX {
        v.insert("load_factor".into(), n);
    }
    Ok(Check {
        kind: "bolt",
        name: b.name.clone(),
        pass,
        summary: format!("{} class {}: {shown}, tighten to about {torque:.1} N m", b.size, b.class),
        values: v,
        fix: (!pass).then(|| "Use a larger bolt, more bolts, or a higher class.".into()),
        basis: "Static tension, 75% proof preload, torque = K F d (about +/-25% scatter). joint_constant is an input; 0.25 is only a default. Not included: shear, thread strip, thread engagement, fatigue.",
    })
}

fn derate(x: &Derate) -> Result<Check, String> {
    let a = non_negative("actual", x.actual)?;
    let r = positive("rating", x.rating)?;
    if !(x.limit > 0. && x.limit <= 1.) {
        return Err("limit must be more than 0 and not more than 1".into());
    }
    let ratio = a / r;
    let pass = ratio <= x.limit + 1e-12;
    Ok(Check {
        kind: "derate",
        name: x.name.clone(),
        pass,
        summary: format!("{} at {:.0}% of rating (limit {:.0}%)", x.quantity, ratio * 100., x.limit * 100.),
        values: vals(&[("ratio", ratio), ("limit", x.limit)]),
        fix: (!pass).then(|| format!("Choose a part rated for at least {:.4}, or reduce the stress.", a / x.limit)),
        basis: "actual / rating. You supply the worst-case actual value and the rating at the real temperature.",
    })
}

fn shaft(s: &Shaft) -> Result<Check, String> {
    let d = positive("diameter", s.diameter)?;
    let m = non_negative("bending_nmm", s.bending_nmm)?;
    let t = non_negative("torque_nmm", s.torque_nmm)?;
    let want = positive("safety_factor", s.safety_factor)?;
    if m == 0. && t == 0. {
        return Err("give a bending moment or a torque".into());
    }
    for (n, k) in [("kf_bending", s.kf_bending), ("kf_torsion", s.kf_torsion)] {
        if !(k.is_finite() && k >= 1.) {
            return Err(format!("{n} must be 1 or more"));
        }
    }
    let (sy, su) = match (&s.material, s.yield_mpa, s.ultimate_mpa) {
        (Some(m), None, None) => {
            let su = std_::steel_ultimate(m)?;
            (std_::material(m)?.0, su)
        }
        (None, Some(y), Some(u)) => (positive("yield_mpa", y)?, positive("ultimate_mpa", u)?),
        _ => return Err("give either material, or both yield_mpa and ultimate_mpa".into()),
    };
    if su < sy {
        return Err("ultimate_mpa must not be less than yield_mpa".into());
    }
    let size = match d {
        d if (2.79..=51.).contains(&d) => 1.24 * d.powf(-0.107),
        d if d > 51. && d <= 254. => 1.51 * d.powf(-0.157),
        _ => return Err("diameter must be from 2.79 to 254 mm for this method".into()),
    };
    let surface = (4.51 * su.powf(-0.265)).min(1.);
    let se = surface * size * 0.814 * (0.5 * su).min(700.);
    let z = std::f64::consts::PI * d.powi(3);
    let bend = 32. * s.kf_bending * m / z;
    let twist = 3f64.sqrt() * 16. * s.kf_torsion * t / z;
    let fatigue = 1. / (bend / se + twist / su);
    let yielding = sy / bend.hypot(twist);
    let pass = fatigue.min(yielding) >= want;
    Ok(Check {
        kind: "shaft",
        name: s.name.clone(),
        pass,
        summary: format!("fatigue safety factor {fatigue:.2}, yield safety factor {yielding:.2} (need {want:.2})"),
        values: vals(&[
            ("fatigue_safety_factor", fatigue),
            ("yield_safety_factor", yielding),
            ("required_safety_factor", want),
            ("endurance_limit_mpa", se),
            ("bending_stress_mpa", bend),
        ]),
        fix: (!pass).then(|| "Increase the diameter first: stress falls with diameter cubed. Then use larger shoulder radii or a stronger steel.".into()),
        basis: "Distortion energy with Goodman, infinite life, steel, machined surface, 99% reliability. Bending fully reversed, torque steady. Not included: changing torque, axial load, corrosion, temperature, critical speed, deflection.",
    })
}

fn column(c: &Column) -> Result<Check, String> {
    let l = positive("length", c.length)?;
    let p = positive("load_n", c.load_n)?;
    let want = positive("safety_factor", c.safety_factor)?;
    let (sy, e) = elastic(&c.material, c.yield_mpa, c.e_gpa)?;
    let e = e * 1000.;
    let (area, r) = match (c.width, c.height, c.diameter) {
        (Some(w), Some(h), None) => {
            let (w, h) = (positive("width", w)?, positive("height", h)?);
            (w * h, w.min(h) / 12f64.sqrt()) // a column buckles about its weak axis
        }
        (None, None, Some(d)) => {
            let d = positive("diameter", d)?;
            (std::f64::consts::PI * d * d / 4., d / 4.)
        }
        _ => return Err("give either width and height, or diameter".into()),
    };
    let k = match c.ends {
        Ends::Pinned => 1.,
        Ends::Fixed => 0.65,
        Ends::FixedPinned => 0.8,
        Ends::FixedFree => 2.1,
    };
    let slender = k * l / r;
    let pi2 = std::f64::consts::PI.powi(2);
    let critical = if slender > (2. * pi2 * e / sy).sqrt() {
        pi2 * e / slender.powi(2) // Euler
    } else {
        sy * (1. - sy * slender.powi(2) / (4. * pi2 * e)) // Johnson
    } * area;
    let sf = critical / p;
    let pass = sf >= want;
    Ok(Check {
        kind: "column",
        name: c.name.clone(),
        pass,
        summary: format!("buckles at {critical:.0} N, safety factor {sf:.2} (need {want:.2}), slenderness {slender:.0}"),
        values: vals(&[("critical_load_n", critical), ("safety_factor", sf), ("required_safety_factor", want), ("slenderness", slender)]),
        fix: (!pass).then(|| "Increase the smaller section size, shorten the column, or fix its ends.".into()),
        basis: "Euler for slender, Johnson for short columns, weak axis, centred load. Not included: eccentric load, initial bend, local buckling, side load.",
    })
}

fn shear(s: &Shear) -> Result<Check, String> {
    let (d, area) = std_::thread(&s.size)?;
    let f = positive("load_n", s.load_n)?;
    let want = positive("safety_factor", s.safety_factor)?;
    let bolt = 0.577 * std_::proof(&s.class, d)? * area;
    let plate = d * positive("plate_thickness", s.plate_thickness)? * positive("plate_yield_mpa", s.plate_yield_mpa)?;
    let sf = bolt.min(plate) / f;
    let pass = sf >= want;
    let weak = if bolt <= plate { "bolt shear" } else { "plate bearing" };
    Ok(Check {
        kind: "shear",
        name: s.name.clone(),
        pass,
        summary: format!("{weak} governs, safety factor {sf:.2} (need {want:.2})"),
        values: vals(&[("bolt_shear_n", bolt), ("plate_bearing_n", plate), ("safety_factor", sf), ("required_safety_factor", want)]),
        fix: (!pass).then(|| if bolt <= plate { "Use a larger bolt, more bolts, or a higher class." } else { "Use a thicker or stronger plate, or a larger bolt." }.into()),
        basis: "Single shear, threads in the shear plane, 0.577 x proof strength, no help from friction. Not included: tension and shear together, edge tear-out, prying, unequal load per bolt.",
    })
}

fn plate(p: &Plate) -> Result<Check, String> {
    let f = positive("load_n", p.load_n)?;
    let w = positive("width", p.width)?;
    let t = positive("thickness", p.thickness)?;
    let d = positive("hole_diameter", p.hole_diameter)?;
    let sy = positive("yield_mpa", p.yield_mpa)?;
    let want = positive("safety_factor", p.safety_factor)?;
    if d >= w {
        return Err("hole_diameter must be less than width".into());
    }
    let x = d / w;
    let kt = 3. - 3.13 * x + 3.66 * x * x - 1.53 * x.powi(3);
    let peak = kt * f / ((w - d) * t);
    let sf = sy / peak;
    let pass = sf >= want;
    Ok(Check {
        kind: "plate",
        name: p.name.clone(),
        pass,
        summary: format!("peak stress {peak:.1} MPa at the hole (Kt {kt:.2}), safety factor {sf:.2} (need {want:.2})"),
        values: vals(&[("kt", kt), ("peak_stress_mpa", peak), ("safety_factor", sf), ("required_safety_factor", want)]),
        fix: (!pass).then(|| "Use a wider or thicker plate, or a smaller hole.".into()),
        basis: "Elastic peak stress, central round hole, even tension. Not included: load through a pin in the hole, bending, several holes, fatigue.",
    })
}

fn bearing(b: &Bearing) -> Result<Check, String> {
    let c = positive("rating_n", b.rating_n)?;
    let p = positive("load_n", b.load_n)?;
    let rpm = positive("rpm", b.rpm)?;
    let want = positive("min_hours", b.min_hours)?;
    let a = if b.kind == BearingKind::Ball { 3. } else { 10. / 3. };
    let hours = (c / p).powf(a) * 1e6 / (60. * rpm);
    let pass = hours >= want;
    Ok(Check {
        kind: "bearing",
        name: b.name.clone(),
        pass,
        summary: format!("L10 life {hours:.0} h (need {want:.0} h)"),
        values: vals(&[("l10_hours", hours), ("min_hours", want)]),
        fix: (!pass).then(|| format!("Choose a bearing with a dynamic rating of at least {:.0} N.", p * (want * 60. * rpm / 1e6).powf(1. / a))),
        basis: "ISO 281 basic rating life, 90% reliability. You supply C and the equivalent load P. Not included: static load, lubrication, dirt, speed limit.",
    })
}

fn thermal(x: &Thermal) -> Result<Check, String> {
    range(-273.15, x.ambient_c)?;
    range(-273.15, x.max_c)?;
    let rise = non_negative("power",x.power_w)? * positive("resistance",x.resistance_k_w)?;
    let steady = x.ambient_c + rise;
    let mut values = vals(&[("steady_c",steady),("margin_c",x.max_c-steady)]);
    range(steady,steady)?;
    match (x.capacity_j_k, x.seconds) {
        (Some(c),Some(t)) => {
            let tau = positive("capacity",c)? * x.resistance_k_w;
            range(tau,tau)?;
            values.insert("time_constant_s".into(), tau);
            values.insert("transient_c".into(), x.ambient_c-rise*(-non_negative("seconds",t)?/tau).exp_m1());
        }
        (None,None) => (),
        _ => return Err("give both capacity_j_k and seconds for transient analysis".into())
    }
    let pass=steady<=x.max_c;
    Ok(Check {name:x.name.clone(),kind:"thermal",pass,values,
        summary:format!("Steady state {steady:.2} °C, limit {} °C",x.max_c),
        fix:(!pass).then(||"Reduce dissipated power, ambient temperature or measured thermal resistance and recalculate.".into()),
        basis:"Single lumped thermal resistance at constant power from ambient. Verdict uses steady state. Excludes hotspots, changing airflow and transient loads."})
}

fn manufacturing(x: &Manufacturing) -> Result<Check, String> {
    use Process::*;
    let (feature,actual,required,unit,fix) = match x.rule {
        Fdm{wall,line_width,perimeters} => ("FDM wall",positive("wall",wall)?,positive("line_width",line_width)?*positive("perimeters",perimeters as f64)?,"mm","Increase wall thickness."),
        Cnc{inside_radius,cutter_diameter} => ("CNC inside radius",non_negative("inside_radius",inside_radius)?,positive("cutter_diameter",cutter_diameter)?/2.,"mm","Increase the corner radius or use a smaller cutter."),
        SheetMetal{bend_radius,thickness,min_ratio} => ("Inside bend radius",non_negative("bend_radius",bend_radius)?,positive("thickness",thickness)?*positive("min_ratio",min_ratio)?,"mm","Increase the bend radius for the specified material and tooling."),
        Injection{draft_deg,min_draft_deg} => {
            range(0.,draft_deg)?; range(draft_deg,90.)?; range(positive("min_draft_deg",min_draft_deg)?,90.)?;
            ("Mold draft",draft_deg,min_draft_deg,"degrees","Increase draft along the mold pull direction.")
        }
    };
    range(required,required)?;
    let pass = actual+1e-9>=required;
    Ok(Check{name:x.name.clone(),kind:"manufacturing",pass,
        summary:format!("{feature} {actual:.3} {unit}, minimum {required:.3} {unit}"),
        values:vals(&[("actual",actual),("required",required)]),fix:(!pass).then(||fix.into()),
        basis:"Scalar comparison with declared process parameters. Excludes tool access, tolerances, material behavior, print orientation and mold flow. No STEP measurement."})
}
