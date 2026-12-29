//! Small two-layer Manhattan router. All search edges are checked as swept
//! rectangles, including the short segments between grid lines and pad centers.
use super::*;
use std::cmp::Reverse;
use std::collections::{BTreeMap, BinaryHeap};
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Rules {
    width: f64,
    clearance: f64,
    #[serde(default)]
    zone: Option<String>,
    #[serde(default)]
    via_cost: Option<f64>,
}
#[derive(Clone, Copy, Debug, PartialEq)]
struct Point(f64, f64, usize);
#[derive(Clone, Copy)]
struct Block {
    min: [f64; 2],
    max: [f64; 2],
    layer: usize,
}
impl Block {
    fn rect(x: f64, y: f64, w: f64, h: f64) -> Self {
        Self {
            min: [x, y],
            max: [x + w, y + h],
            layer: 2,
        }
    }
    fn sweep(a: Point, b: Point, r: f64) -> Self {
        let mut s = Self::rect(
            a.0.min(b.0) - r,
            a.1.min(b.1) - r,
            (a.0 - b.0).abs() + 2. * r,
            (a.1 - b.1).abs() + 2. * r,
        );
        if a.2 == b.2 {
            s.layer = a.2
        }
        s
    }
    fn near(&self, b: &Self, g: f64) -> bool {
        (self.layer == 2 || b.layer == 2 || self.layer == b.layer)
            && (0..2).all(|i| self.max[i] + g > b.min[i] && b.max[i] + g > self.min[i])
    }
}
struct Grid {
    w: f64,
    h: f64,
    xs: Vec<f64>,
    ys: Vec<f64>,
    walls: Vec<Block>,
    gap: f64,
    r: f64,
    via_cost: f64,
}
impl Grid {
    fn valid(&self, b: &Block) -> bool {
        b.min[0] >= self.gap
            && b.min[1] >= self.gap
            && b.max[0] <= self.w - self.gap
            && b.max[1] <= self.h - self.gap
            && !self.walls.iter().any(|a| a.near(b, self.gap))
    }
    fn route(&self, start: [f64; 2], end: [f64; 2]) -> R<Vec<Point>> {
        let nx = self.xs.len();
        let ny = self.ys.len();
        let point = |n: usize| Point(self.xs[n % nx], self.ys[n / nx % ny], n / (nx * ny));
        let at = |[x, y]: [f64; 2]| {
            self.xs.iter().position(|a| *a == x).unwrap()
                + nx * self.ys.iter().position(|a| *a == y).unwrap()
        };
        let goal = at(end);
        let mut queue = BinaryHeap::new();
        let mut cost = vec![u64::MAX; nx * ny * 2];
        let mut parent = vec![None; cost.len()];
        // Prefer front copper for the first connection. Through-hole pins can start on either face.
        for n in [at(start), at(start) + nx * ny] {
            cost[n] = 0;
            queue.push(Reverse((0, 0, n)))
        }
        while let Some(Reverse((_, d, n))) = queue.pop() {
            if d != cost[n] {
                continue;
            }
            let a = point(n);
            if n % (nx * ny) == goal {
                let mut path = vec![a];
                let mut cursor = n;
                while let Some(prev) = parent[cursor] {
                    path.push(point(prev));
                    cursor = prev;
                }
                path.reverse();
                let mut compact = vec![path[0]];
                for p in path.windows(3) {
                    if !(p[0].2 == p[2].2
                        && (p[0].0 == p[1].0 && p[1].0 == p[2].0
                            || p[0].1 == p[1].1 && p[1].1 == p[2].1))
                    {
                        compact.push(p[1])
                    }
                }
                compact.push(a);
                return Ok(compact);
            }
            let x = n % nx;
            let y = n / nx % ny;
            for m in [
                if x > 0 { n - 1 } else { n },
                if x + 1 < nx { n + 1 } else { n },
                if y > 0 { n - nx } else { n },
                if y + 1 < ny { n + nx } else { n },
                (n + nx * ny) % cost.len(),
            ] {
                if m == n {
                    continue;
                }
                let b = point(m);
                let via = a.2 != b.2;
                let length = if via {
                    self.via_cost
                } else {
                    (a.0 - b.0).abs() + (a.1 - b.1).abs()
                };
                let nd = d + (length * 1000.).ceil() as u64;
                if nd >= cost[m] || !self.valid(&Block::sweep(a, b, if via { 0.4 } else { self.r }))
                {
                    continue;
                }
                if via
                    && [start, end]
                        .iter()
                        .any(|&[x, y]| (a.0 - x).hypot(a.1 - y) < 1.25 + self.gap)
                {
                    continue;
                }
                cost[m] = nd;
                parent[m] = Some(n);
                let estimate = ((end[0] - b.0).abs() + (end[1] - b.1).abs()) * 1000.;
                queue.push(Reverse((nd + estimate as u64, nd, m)));
            }
        }
        Err("no path on 1 mm grid; adjust placement or keepouts".into())
    }
}
pub(super) fn route(s: &mut String, b: &Blank, r: &Rules) -> R<()> {
    if !((0.05..=1.).contains(&r.width)
        && (0.05..=3.).contains(&r.clearance)
        && (1.0..=100.).contains(&r.via_cost.unwrap_or(6.))
        && b.width <= 250.
        && b.height <= 250.
        && b.tracks.is_empty()
        && b.keepouts.len() <= 64)
    {
        return Err("autoroute requires a board up to 250 mm, no explicit tracks, width 0.05..1, clearance 0.05..3, via_cost 1..100 and at most 64 keepouts".into());
    }
    let mut nets: BTreeMap<&str, (usize, Vec<[f64; 2]>)> = BTreeMap::new();
    let mut grid = Grid {
        w: b.width,
        h: b.height,
        r: r.width / 2.,
        gap: r.clearance,
        via_cost: r.via_cost.unwrap_or(6.),
        walls: vec![],
        xs: (1..b.width.ceil() as usize).map(|i| i as f64).collect(),
        ys: (1..b.height.ceil() as usize).map(|i| i as f64).collect(),
    };
    for &[x, y, w, h] in &b.keepouts {
        grid.walls.push(Block::rect(x, y, w, h))
    }
    for &[x, y, d] in &b.holes {
        grid.walls.push(Block::rect(x - d / 2., y - d / 2., d, d))
    }
    let mut pads = vec![];
    for h in &b.headers {
        for (i, net) in h.nets.iter().enumerate() {
            let x = h.at[0] + i as f64 * h.pitch;
            let y = h.at[1];
            let pad = Block::rect(x - 0.85, y - 0.85, 1.7, 1.7);
            if !grid.valid(&pad) || pads.iter().any(|(_, p)| pad.near(p, r.clearance)) {
                return Err(format!(
                    "pad clearance violation {} pin {}",
                    h.reference,
                    i + 1
                ));
            }
            pads.push((net.as_str(), pad));
            grid.xs.push(x);
            grid.ys.push(y);
            let id = nets.len() + 1;
            nets.entry(net).or_insert((id, vec![])).1.push([x, y]);
            if pads.len() > 64 {
                return Err("maximum 64 pads for autorouting".into());
            }
        }
    }
    if nets.is_empty() {
        return Err("autoroute needs headers".into());
    }
    for axis in [&mut grid.xs, &mut grid.ys] {
        axis.sort_by(f64::total_cmp);
        axis.dedup()
    }
    let yy = |y: f64| b.height - y;
    for (net, (id, pins)) in &nets {
        if pins.len() < 2 {
            return Err(format!("net {net} has only one pin"));
        }
        let prior = grid.walls.len();
        grid.walls
            .extend(pads.iter().filter(|(name, _)| name != net).map(|(_, p)| *p));
        let mut copper = vec![];
        for pair in pins.windows(2) {
            let path = grid
                .route(pair[0], pair[1])
                .map_err(|e| format!("net {net}: {e}"))?;
            for step in path.windows(2) {
                let (a, c) = (step[0], step[1]);
                if a.2 != c.2 {
                    let via = Block::sweep(a, c, 0.4);
                    if pads.iter().any(|(_, p)| via.near(p, r.clearance))
                        || copper
                            .iter()
                            .any(|p: &Block| p.layer == 2 && via.near(p, r.clearance))
                    {
                        return Err(format!("net {net}: via overlaps a drill; change placement"));
                    }
                    writeln!(s,r#" (via (at {} {}) (size 0.8) (drill 0.4) (layers "F.Cu" "B.Cu") (net {id}))"#,a.0,yy(a.1)).unwrap();
                    copper.push(via)
                } else {
                    writeln!(s,r#" (segment (start {} {}) (end {} {}) (width {}) (layer "{}.Cu") (net {id}))"#,a.0,yy(a.1),c.0,yy(c.1),r.width,["F","B"][a.2]).unwrap();
                    copper.push(Block::sweep(a, c, grid.r))
                }
            }
        }
        grid.walls.truncate(prior);
        grid.walls.extend(copper);
    }
    if let Some(net) = &r.zone {
        let id = nets
            .get(net.as_str())
            .ok_or("zone net must be present on a header")?
            .0;
        let g = r.clearance;
        if g * 2. >= b.width.min(b.height) {
            return Err("zone clearance exceeds board".into());
        }
        writeln!(
            s,
            r#" (zone (net {id}) (net_name "{net}") (layer "B.Cu") (hatch edge 0.5)
 (connect_pads yes (clearance {g})) (min_thickness 0.2)
 (fill yes (thermal_gap 0.4) (thermal_bridge_width 0.4))
 (polygon (pts (xy {g} {g}) (xy {0} {g}) (xy {0} {1}) (xy {g} {1}))))"#,
            b.width - g,
            b.height - g
        )
        .unwrap();
    }
    Ok(())
}
