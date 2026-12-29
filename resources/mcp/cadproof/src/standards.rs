//! Embedded reference values. Check against the current standard before production use.

/// Upper end of each ISO 286 size range, mm ("over previous, up to and including").
const RANGES: [f64; 8] = [3., 6., 10., 18., 30., 50., 80., 120.];

fn row(d: f64) -> Result<usize, String> {
    if !(d.is_finite() && d > 0.) {
        return Err("diameter must be more than 0".into());
    }
    RANGES
        .iter()
        .position(|r| d <= *r)
        .ok_or_else(|| "ISO 286 data here stops at 120 mm".into())
}

/// ISO 286 tolerance width, micrometres.
fn it(grade: u8, r: usize) -> Result<f64, String> {
    let t: [f64; 8] = match grade {
        6 => [6., 8., 9., 11., 13., 16., 19., 22.],
        7 => [10., 12., 15., 18., 21., 25., 30., 35.],
        8 => [14., 18., 22., 27., 33., 39., 46., 54.],
        9 => [25., 30., 36., 43., 52., 62., 74., 87.],
        11 => [60., 75., 90., 110., 130., 160., 190., 220.],
        _ => return Err(format!("grade {grade} is not supported (use 6, 7, 8, 9 or 11)")),
    };
    Ok(t[r])
}

fn split(code: &str) -> Result<(char, u8), String> {
    let bad = || format!("'{code}' is not a tolerance class such as H7 or g6");
    let mut c = code.chars();
    let letter = c.next().ok_or_else(bad)?;
    Ok((letter, c.as_str().parse().map_err(|_| bad())?))
}

/// (lower, upper) deviation of a hole, micrometres.
pub fn hole(code: &str, d: f64) -> Result<(f64, f64), String> {
    let (l, g) = split(code)?;
    if l != 'H' {
        return Err(format!("hole '{code}' is not supported (use H, the hole-basis system)"));
    }
    Ok((0., it(g, row(d)?)?))
}

/// (lower, upper) deviation of a shaft, micrometres.
pub fn shaft(code: &str, d: f64) -> Result<(f64, f64), String> {
    let (l, g) = split(code)?;
    let r = row(d)?;
    let t = it(g, r)?;
    let upper = |v: [f64; 8]| Ok((v[r] - t, v[r]));
    let lower = |v: [f64; 8]| Ok((v[r], v[r] + t));
    match l {
        'd' => upper([-20., -30., -40., -50., -65., -80., -100., -120.]),
        'f' => upper([-6., -10., -13., -16., -20., -25., -30., -36.]),
        'g' => upper([-2., -4., -5., -6., -7., -9., -10., -12.]),
        'h' => upper([0.; 8]),
        'k' if g == 6 || g == 7 => lower([0., 1., 1., 1., 2., 2., 2., 3.]),
        'n' => lower([4., 8., 10., 12., 15., 17., 20., 23.]),
        'p' => lower([6., 12., 15., 18., 22., 26., 32., 37.]),
        _ => Err(format!("shaft '{code}' is not supported (use d, f, g, h, k6, k7, n or p)")),
    }
}

/// ISO metric coarse thread: (nominal diameter mm, tensile stress area mm2).
pub fn thread(size: &str) -> Result<(f64, f64), String> {
    Ok(match size {
        "M3" => (3., 5.03),
        "M4" => (4., 8.78),
        "M5" => (5., 14.2),
        "M6" => (6., 20.1),
        "M8" => (8., 36.6),
        "M10" => (10., 58.0),
        "M12" => (12., 84.3),
        "M16" => (16., 157.),
        "M20" => (20., 245.),
        _ => return Err(format!("bolt size '{size}' is not supported (coarse M3 to M20)")),
    })
}

/// ISO 898-1 proof strength, MPa.
pub fn proof(class: &str, d: f64) -> Result<f64, String> {
    Ok(match class {
        "8.8" if d <= 16. => 580.,
        "8.8" => 600.,
        "10.9" => 830.,
        "12.9" => 970.,
        _ => return Err(format!("bolt class '{class}' is not supported (8.8, 10.9, 12.9)")),
    })
}

/// Typical (yield MPa, E GPa). Use the supplier certificate for real parts.
pub fn material(name: &str) -> Result<(f64, f64), String> {
    Ok(match name {
        "6061-T6" => (276., 68.9),
        "1018-CD" => (370., 205.),
        "A36" => (250., 200.),
        "304" => (215., 193.),
        _ => {
            return Err(format!(
                "material '{name}' is unknown (6061-T6, 1018-CD, A36, 304), or give yield_mpa and e_gpa"
            ))
        }
    })
}

/// ISO 273 clearance hole diameters, mm: (fine, medium, coarse).
pub fn clearance_hole(size: &str) -> Result<(f64, f64, f64), String> {
    Ok(match size {
        "M3" => (3.2, 3.4, 3.6),
        "M4" => (4.3, 4.5, 4.8),
        "M5" => (5.3, 5.5, 5.8),
        "M6" => (6.4, 6.6, 7.0),
        "M8" => (8.4, 9.0, 10.0),
        "M10" => (10.5, 11.0, 12.0),
        "M12" => (13.0, 13.5, 14.5),
        "M16" => (17.0, 17.5, 18.5),
        "M20" => (21.0, 22.0, 24.0),
        _ => return Err(format!("screw size '{size}' is not supported (M3 to M20)")),
    })
}

/// Hole before a coarse internal thread, mm: (min, common drill, max).
/// The limits are the ISO 965-1 class 6H minor diameter.
pub fn tap_hole(size: &str) -> Result<(f64, f64, f64), String> {
    Ok(match size {
        "M3" => (2.459, 2.5, 2.599),
        "M4" => (3.242, 3.3, 3.422),
        "M5" => (4.134, 4.2, 4.334),
        "M6" => (4.917, 5.0, 5.153),
        "M8" => (6.647, 6.8, 6.912),
        "M10" => (8.376, 8.5, 8.676),
        "M12" => (10.106, 10.2, 10.441),
        "M16" => (13.835, 14.0, 14.210),
        "M20" => (17.294, 17.5, 17.744),
        _ => return Err(format!("screw size '{size}' is not supported (M3 to M20)")),
    })
}

/// Typical ultimate strength of steels, MPa. Only steels have the endurance limit that the shaft check uses.
pub fn steel_ultimate(name: &str) -> Result<f64, String> {
    Ok(match name {
        "1018-CD" => 440.,
        "A36" => 400.,
        _ => return Err(format!("no fatigue data for '{name}' (1018-CD, A36), or for another steel give yield_mpa and ultimate_mpa")),
    })
}
