//! The project file. Units: mm, N, MPa, GPa unless a field name says otherwise.
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Project {
    pub project: Info,
    #[serde(default)]
    pub thermal: Vec<Thermal>,
    #[serde(default)]
    pub manufacturing: Vec<Manufacturing>,
    #[serde(default)]
    pub hole: Vec<Hole>,
    #[serde(default)]
    pub beam: Vec<Beam>,
    #[serde(default)]
    pub fit: Vec<Fit>,
    #[serde(default)]
    pub stack: Vec<Stack>,
    #[serde(default)]
    pub bolt: Vec<Bolt>,
    #[serde(default)]
    pub derate: Vec<Derate>,
    #[serde(default)]
    pub shaft: Vec<Shaft>,
    #[serde(default)]
    pub column: Vec<Column>,
    #[serde(default)]
    pub shear: Vec<Shear>,
    #[serde(default)]
    pub plate: Vec<Plate>,
    #[serde(default)]
    pub bearing: Vec<Bearing>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Info {
    pub name: String,
}

#[derive(Deserialize, Clone, Copy, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum HolePurpose {
    Clearance,
    Tapped,
}

/// Screw holes that the CAD model must contain.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Hole {
    pub name: String,
    pub purpose: HolePurpose,
    pub size: String,
    pub count: usize,
    pub centers_xy: Option<Vec<[f64; 2]>>,
    pub position_tolerance_mm: Option<f64>,
}

#[derive(Deserialize, Clone, Copy, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum Support {
    Cantilever,
    SimplySupported,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Beam {
    pub name: String,
    pub support: Support,
    pub length: f64,
    /// Static point load: at the tip (cantilever) or at midspan (simply supported).
    pub load_n: f64,
    pub material: Option<String>,
    pub yield_mpa: Option<f64>,
    pub e_gpa: Option<f64>,
    pub width: Option<f64>,
    /// Section size in the load direction.
    pub height: Option<f64>,
    pub diameter: Option<f64>,
    pub safety_factor: f64,
    pub max_deflection: Option<f64>,
}

#[derive(Deserialize, Clone, Copy, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum FitKind {
    Clearance,
    Transition,
    Interference,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Fit {
    pub name: String,
    pub diameter: f64,
    pub hole: String,
    pub shaft: String,
    pub want: FitKind,
}

#[derive(Deserialize, Clone, Copy, PartialEq, Default)]
#[serde(rename_all = "snake_case")]
pub enum Method {
    #[default]
    WorstCase,
    Rss,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Stack {
    pub name: String,
    pub min: f64,
    pub max: f64,
    #[serde(default)]
    pub method: Method,
    pub link: Vec<Link>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub name: String,
    pub nominal: f64,
    pub plus: f64,
    pub minus: f64,
    /// +1 if a larger part makes the gap larger, -1 if it makes the gap smaller.
    pub dir: i8,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bolt {
    pub name: String,
    pub size: String,
    pub class: String,
    /// External tension per bolt.
    pub load_n: f64,
    /// Share of the external load that the bolt carries (0..1).
    #[serde(default = "default_c")]
    pub joint_constant: f64,
    #[serde(default = "default_k")]
    pub nut_factor: f64,
    pub safety_factor: f64,
}
fn default_c() -> f64 {
    0.25
}
fn default_k() -> f64 {
    0.2
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Derate {
    pub name: String,
    pub quantity: String,
    pub actual: f64,
    pub rating: f64,
    /// Highest allowed actual / rating (0..1).
    pub limit: f64,
}

/// Rotating steel shaft: fully reversed bending, steady torque.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Shaft {
    pub name: String,
    pub diameter: f64,
    pub bending_nmm: f64,
    pub torque_nmm: f64,
    pub material: Option<String>,
    pub yield_mpa: Option<f64>,
    pub ultimate_mpa: Option<f64>,
    /// Fatigue stress concentration factors. Required: 1 means a plain shaft.
    pub kf_bending: f64,
    pub kf_torsion: f64,
    pub safety_factor: f64,
}

#[derive(Deserialize, Clone, Copy)]
#[serde(rename_all = "snake_case")]
pub enum Ends {
    Pinned,
    Fixed,
    FixedPinned,
    FixedFree,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Column {
    pub name: String,
    pub ends: Ends,
    pub length: f64,
    pub load_n: f64,
    pub material: Option<String>,
    pub yield_mpa: Option<f64>,
    pub e_gpa: Option<f64>,
    pub width: Option<f64>,
    pub height: Option<f64>,
    pub diameter: Option<f64>,
    pub safety_factor: f64,
}

/// Bolt in single shear, with threads in the shear plane.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Shear {
    pub name: String,
    pub size: String,
    pub class: String,
    pub load_n: f64,
    pub plate_thickness: f64,
    pub plate_yield_mpa: f64,
    pub safety_factor: f64,
}

/// Flat plate in tension with one central hole.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Plate {
    pub name: String,
    pub load_n: f64,
    pub width: f64,
    pub thickness: f64,
    pub hole_diameter: f64,
    pub yield_mpa: f64,
    pub safety_factor: f64,
}

#[derive(Deserialize, Clone, Copy, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum BearingKind {
    Ball,
    Roller,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Bearing {
    pub name: String,
    pub kind: BearingKind,
    /// Basic dynamic load rating C from the catalogue.
    pub rating_n: f64,
    /// Equivalent dynamic load P.
    pub load_n: f64,
    pub rpm: f64,
    pub min_hours: f64,
}

pub fn parse(text: &str) -> Result<Project, String> {
    toml::from_str(text).map_err(|e| e.to_string())
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Thermal {
    pub name: String,
    pub ambient_c: f64,
    pub power_w: f64,
    pub resistance_k_w: f64,
    pub max_c: f64,
    pub capacity_j_k: Option<f64>,
    pub seconds: Option<f64>,
}

#[derive(Deserialize)]
#[serde(tag="process", rename_all="snake_case", deny_unknown_fields)]
pub enum Process {
    Fdm { wall: f64, line_width: f64, perimeters: u32 },
    Cnc { inside_radius: f64, cutter_diameter: f64 },
    SheetMetal { bend_radius: f64, thickness: f64, min_ratio: f64 },
    Injection { draft_deg: f64, min_draft_deg: f64 },
}
#[derive(Deserialize)]
pub struct Manufacturing {
    pub name: String,
    #[serde(flatten)]
    pub rule: Process,
}
