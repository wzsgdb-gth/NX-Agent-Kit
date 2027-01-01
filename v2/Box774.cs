// Fixed background Journal. No scripts, part names or commands from the caller.
using System;
using System.Globalization;
using System.IO;
using NXOpen;
using NXOpen.UF;

public class Box774
{
    static void Require(bool condition)
    {
        if (!condition) throw new InvalidOperationException("NXAK solid validation failed");
    }

    static string Read(string name)
    {
        string value = Environment.GetEnvironmentVariable(name);
        Require(!String.IsNullOrEmpty(value));
        return value;
    }

    static void CheckPart(Session session, Part part, string file)
    {
        Require(part != null && part == session.Parts.Work && part == session.Parts.Display);
        Require(part.PartUnits == BasePart.Units.Millimeters);
        Require(String.Equals(file, part.FullPath, StringComparison.OrdinalIgnoreCase));
    }

    static string Num(double value)
    {
        return value.ToString("0.############", CultureInfo.InvariantCulture);
    }

    // Positive and negative cylinders always reference a body in this new part.
    static void Bore(UFModl model, Tag body, double x, double y, double diameter, double h, double low = 0)
    {
        Tag cut;
        model.CreateCylinder(FeatureSigns.Negative, body, new double[] { x, y, low - 1 },
                             Num(h + 2), Num(diameter), new double[] { 0, 0, 1 }, out cut);
    }

    static double[,] Holes(string shape, double[] v)
    {
        if (shape == "array_plate")
        {
            int rows = (int)v[3], cols = (int)v[4];
            Require(rows == v[3] && cols == v[4] && rows >= 1 && cols >= 1 &&
                    rows <= 32 && cols <= 32 && rows*cols >= 2 && rows*cols <= 32);
            double d = v[7], c = v[8], r = v[9];
            Require(d >= 0.02 && c <= 10 && c + 0.01 < v[2] &&
                    (r == 0 || r >= 0.01) && 2*r + 0.01 < Math.Min(v[0], v[1]));
            Require(cols == 1 ? v[5] == 0 : v[5] > d + 2*c + 0.01);
            Require(rows == 1 ? v[6] == 0 : v[6] > d + 2*c + 0.01);
            double x = (v[0] - (cols-1)*v[5])/2, y = (v[1] - (rows-1)*v[6])/2;
            Require(Math.Min(x, y) > d/2 + 2*c + 0.01);
            if (x < r && y < r) Require(Math.Sqrt((r-x)*(r-x)+(r-y)*(r-y)) + d/2 + c + 0.01 < r);
            double[,] holes = new double[rows*cols, 3];
            for (int i = 0; i < rows*cols; i++)
            {
                holes[i,0] = x + (i/rows)*v[5]; holes[i,1] = y + (i%rows)*v[6]; holes[i,2] = d;
            }
            return holes;
        }
        if (shape == "extrude")
        {
            int start = 4 + 2*(int)v[3], n = (v.Length-start)/3;
            Require(n >= 0 && n <= 32 && start + 3*n == v.Length);
            double[,] holes = new double[n,3];
            for (int i = 0; i < n; i++)
            {
                for (int j = 0; j < 3; j++) holes[i,j] = v[start+3*i+j];
                Require(holes[i,2] >= 0.02);
            }
            return holes;
        }
        if (shape == "plate")
        {
            int n = v.Length / 3 - 1;
            double[,] holes = new double[n, 3];
            for (int i = 0; i < n; ++i)
            {
                double x = v[3*i+3], y = v[3*i+4], d = v[3*i+5];
                Require(d >= 0.02 && Math.Min(Math.Min(x, v[0]-x), Math.Min(y, v[1]-y)) > d/2);
                for (int j = 0; j < i; ++j)
                {
                    double dx = x - holes[j,0], dy = y - holes[j,1], spacing = (d + holes[j,2])/2;
                    Require(dx*dx + dy*dy > spacing*spacing);
                }
                holes[i,0] = x; holes[i,1] = y; holes[i,2] = d;
            }
            return holes;
        }
        if (shape != "tube" && shape != "flange") return new double[0,3];
        Require((v[0] - v[1])/2 >= 0.01);
        int count = 0;
        if (shape == "flange")
        {
            count = (int)v[5];
            Require(count == v[5] && count >= 2 && count <= 32);
            Require((v[3] - v[4] - v[1])/2 >= 0.01 && (v[0] - v[3] - v[4])/2 >= 0.01);
            Require(v[3]*Math.Sin(Math.PI/count) - v[4] >= 0.01);
        }
        double[,] bores = new double[count+1,3];
        bores[0,2] = v[1];
        for (int j = 0; j < count; ++j)
        {
            double a = 2*Math.PI*j/count;
            bores[j+1,0] = v[3]/2*Math.Cos(a);
            bores[j+1,1] = v[3]/2*Math.Sin(a);
            bores[j+1,2] = v[4];
        }
        return bores;
    }

    static void CheckCylinder(UFModl model, Body body, int axis, double[] at, double d, double length)
    {
        foreach (Face face in body.GetFaces())
        {
            if (face.SolidFaceType != Face.FaceType.Cylindrical) continue;
            int kind, sense;
            double radius, unused;
            double[] point = new double[3], dir = new double[3];
            model.AskFaceData(face.Tag, out kind, point, dir, new double[6], out radius, out unused, out sense);
            if (Math.Abs(2*radius-d) >= 0.001 || Math.Abs(dir[axis]) < 0.999999) continue;
            int a = (axis+1)%3, b = (axis+2)%3;
            if (Math.Abs(point[a]-at[a]) >= 0.001 || Math.Abs(point[b]-at[b]) >= 0.001) continue;
            double[] corner = new double[3], lengths = new double[3];
            model.AskBoundingBoxExact(face.Tag, Tag.Null, corner, new double[3,3], lengths);
            if (Math.Abs(corner[axis]-at[axis]) < 0.001 && Math.Abs(lengths[axis]-length) < 0.001) return;
        }
        throw new InvalidOperationException("NXAK cylinder location or depth mismatch");
    }

    static void RoundBlank(Part part, UFModl model, double r)
    {
        Tag[] edges = new Tag[4];
        int i = 0;
        foreach (Edge edge in part.Bodies.ToArray()[0].GetEdges())
        {
            Point3d a, b;
            edge.GetVertices(out a, out b);
            if (Math.Abs(a.Z - b.Z) > 0.001) edges[i++] = edge.Tag;
        }
        Require(i == 4);
        Tag feature;
        model.CreateBlend(Num(r), edges, 0, 0, 0, 0.001, out feature);
    }

    static void CheckEntries(UFModl model, Body body, double[,] holes, double[] v)
    {
        double r = v[9], c = v[8], mouth = v[7] + 2*c;
        if (r > 0)
            foreach (double x in new double[] { r, v[0]-r })
                foreach (double y in new double[] { r, v[1]-r })
                    CheckCylinder(model, body, 2, new double[] { x, y, 0 }, 2*r, v[2]);
        bool[] found = new bool[holes.GetLength(0)];
        foreach (Face face in body.GetFaces())
        {
            if (face.SolidFaceType != Face.FaceType.Conical) continue;
            double[] p = new double[3], size = new double[3];
            model.AskBoundingBoxExact(face.Tag, Tag.Null, p, new double[3,3], size);
            Require(Math.Abs(p[2] - (v[2]-c)) < 0.001 && Math.Abs(size[2]-c) < 0.001 &&
                    Math.Abs(size[0]-mouth) < 0.001 && Math.Abs(size[1]-mouth) < 0.001);
            int j = 0;
            while (j < found.Length && (Math.Abs(p[0]+mouth/2-holes[j,0]) >= 0.001 ||
                                        Math.Abs(p[1]+mouth/2-holes[j,1]) >= 0.001)) j++;
            Require(j < found.Length && !found[j]);
            found[j] = true;
        }
        foreach (bool present in found) Require(present);
    }

    static void Include(double[] min, double[] max, double x, double y, double z)
    {
        double[] xyz = { x, y, z };
        for (int i = 0; i < 3; i++)
        {
            min[i] = Math.Min(min[i], xyz[i]);
            max[i] = Math.Max(max[i], xyz[i]);
        }
    }

    static Tag ArcProfile(Part part, UFModl model, double[] v, double z,
                          double[] min, double[] max)
    {
        // Rotate the local basis to the start ray. An arc crossing 0 degrees
        // then stays a single analytic curve even in older NX versions.
        double x = v[3], y = v[4], radius = v[5], start = (v[6]%360+360)%360;
        double sweep = v[7]-v[6], a = start*Math.PI/180, angle = sweep*Math.PI/180;
        bool sector = Count(v[8], 0, 1) == 1;
        Require(radius >= 0.01 && Math.Max(Math.Abs(x), Math.Abs(y))+radius <= 100000);
        Require(sweep > 0 && sweep < 360 && 2*radius*Math.Sin(angle/2) >= 0.01);
        Require(sector || radius*(1-Math.Cos(angle/2)) >= 0.01);
        Point3d center = new Point3d(x, y, z);
        Point3d first = new Point3d(x+radius*Math.Cos(a), y+radius*Math.Sin(a), z);
        Point3d last = new Point3d(x+radius*Math.Cos(a+angle), y+radius*Math.Sin(a+angle), z);
        // Include only extrema on the selected sweep, plus the straight closure.
        Include(min, max, first.X, first.Y, z);
        Include(min, max, last.X, last.Y, z+v[0]);
        if (sector) Include(min, max, x, y, z);
        for (int q = 0; q <= 8; ++q)
        {
            if (90*q < start || 90*q > start+sweep) continue;
            double t = q*Math.PI/2;
            Include(min, max, x+radius*Math.Cos(t), y+radius*Math.Sin(t), z);
        }
        Arc arc = part.Curves.CreateArc(center, new Vector3d(Math.Cos(a), Math.Sin(a), 0),
                                       new Vector3d(-Math.Sin(a), Math.Cos(a), 0), radius, 0, angle);
        Line end = part.Curves.CreateLine(last, sector ? center : first);
        Tag[] curves = new Tag[sector ? 3 : 2], features;
        curves[0] = arc.Tag;
        curves[1] = end.Tag;
        arc.Blank();
        end.Blank();
        if (sector)
        {
            Line begin = part.Curves.CreateLine(center, first);
            curves[2] = begin.Tag;
            begin.Blank();
        }
        model.CreateExtruded(curves, "0", new string[] { "0", Num(v[0]) }, new double[] { 0, 0, z },
                             new double[] { 0, 0, 1 }, FeatureSigns.Nullsign, out features);
        Require(features.Length == 1);
        return features[0];
    }

    static Tag Profile(Part part, UFModl model, double[] v, bool turn, double low,
                       double[] min, double[] max)
    {
        int start = turn ? 7 : 4, n = (int)v[start-1];
        double[] origin = { 0, 0, low }, axis = { 0, 0, 1 };
        if (turn)
        {
            double dx = v[4]-v[2], dy = v[5]-v[3], length = Math.Sqrt(dx*dx + dy*dy);
            Require(length >= 0.01);
            double sign = v[1] == 1 ? -1 : 1;
            origin[0] = v[2]; origin[1] = v[3];
            axis[0] = sign*dx/length; axis[1] = sign*dy/length; axis[2] = 0;
        }
        Point3d[] points = new Point3d[n];
        for (int i = 0; i < n; i++)
        {
            double x = v[start+2*i], y = v[start+2*i+1];
            points[i] = new Point3d(x, y, low);
            Include(min, max, x, y, low);
            if (!turn) Include(min, max, x, y, low + v[0]);
            else
            {
                // For an axis in XY, each swept vertex reaches extrema at quadrant
                // boundaries or the sweep endpoints. Linear profile edges add none.
                double radius = axis[0]*(y-origin[1]) - axis[1]*(x-origin[0]);
                for (int q = 1; q <= 4; q++)
                {
                    double a = Math.Min(v[0], q*90)*Math.PI/180;
                    double delta = radius*(1-Math.Cos(a));
                    Include(min, max, x+axis[1]*delta, y-axis[0]*delta, radius*Math.Sin(a));
                    if (q*90 >= v[0]) break;
                }
            }
        }
        Tag[] lines = new Tag[n], features;
        for (int i = 0; i < n; i++)
        {
            Line line = part.Curves.CreateLine(points[i], points[(i+1)%n]);
            line.Blank();
            lines[i] = line.Tag;
        }
        string[] limits = { "0", Num(v[0]) };
        if (turn) model.CreateRevolved(lines, limits, origin, axis, FeatureSigns.Nullsign, out features);
        else model.CreateExtruded(lines, "0", limits, origin, axis, FeatureSigns.Nullsign, out features);
        Require(features.Length == 1);
        return features[0];
    }

    static int Count(double n, int low, int high)
    {
        Require(n == (int)n && n >= low && n <= high);
        return (int)n;
    }

    static bool Same(double a, double b)
    {
        return Math.Abs(a-b) <= Math.Max(1e-6*Math.Abs(b), Math.Min(0.001,1e-4*Math.Abs(b)));
    }

    static double[] Mass(UFModl model, Tag body)
    {
        double[] settings = new double[11], mass = new double[47];
        settings[0] = 0.99999;
        model.AskMassProps3d(new Tag[] { body }, 1, 1, 3, 1.0, 1, settings, mass, new double[13]);
        // UF unit system 3 reports square and cubic centimetres.
        mass[0] *= 100; mass[1] *= 1000;
        Require(mass[0] > 0 && mass[1] > 0 && !Double.IsInfinity(mass[1]));
        return mass;
    }

    static Body OnlySolid(Part part)
    {
        Body[] bodies = part.Bodies.ToArray();
        Require(bodies.Length == 1 && bodies[0].IsSolidBody);
        return bodies[0];
    }

    // Each operand is a fresh solid. Verify its measured size before consuming
    // it. No feature IDs, selection handles or expressions enter from outside.
    static double Operand(UFModl model, int op, double[] v, ref int pos, out Tag body)
    {
        int i = pos;
        pos += op == 1 || op == 5 ? 6 : op == 2 ? 8 : op == 3 ? 9 : 4;
        Require(pos <= v.Length);
        double[] at = { v[i], v[i+1], v[i+2] };
        double a = v[i+3], expected;
        Require(a >= 0.01);
        Tag f;
        if (op == 1)
        {
            Require(v[i+4] >= 0.01 && v[i+5] >= 0.01);
            expected = a*v[i+4]*v[i+5];
            model.CreateBlock1(FeatureSigns.Nullsign, at, new string[] { Num(a), Num(v[i+4]), Num(v[i+5]) }, out f);
        }
        else if (op == 4)
        {
            expected = Math.PI*a*a*a/6;
            model.CreateSphere1(FeatureSigns.Nullsign, at, Num(a), out f);
        }
        else
        {
            double h = v[i+(op == 3 ? 5 : 4)];
            Require(h >= 0.01);
            double[] axis = { 0, 0, -1 };
            if (op == 5)
            {
                Require(a >= 0.02 && at[2]-h >= -100000);
                Count(v[i+5], 0, 1);
            }
            else
            {
                double norm = 0;
                for (int j = 0; j < 3; j++) { axis[j] = v[pos-3+j]; norm += axis[j]*axis[j]; }
                Require(norm >= 1e-18);
                for (int j = 0; j < 3; j++) axis[j] /= Math.Sqrt(norm);
            }
            if (op == 3)
            {
                double b = v[i+4];
                Require(b >= 0 && b < a);
                expected = Math.PI*h*(a*a+a*b+b*b)/12;
                model.CreateCone1(FeatureSigns.Nullsign, at, Num(h), new string[] { Num(a), Num(b) }, axis, out f);
            }
            else
            {
                expected = Math.PI*h*a*a/4;
                model.CreateCyl1(FeatureSigns.Nullsign, at, Num(h), Num(a), axis, out f);
            }
        }
        model.AskFeatBody(f, out body);
        double volume = Mass(model, body)[1];
        Require(Same(volume, expected));
        return volume;
    }

    static double ProfileLow(string shape, double[] values)
    {
        double zLow = 0;
        int start = shape == "extrude" ? 4 : 7;
        double count = values[start-1], reverse = values[start == 4 ? 2 : 1];
        Require(count == (int)count && count >= 3 && count <= 64 && values[0] >= 0.01 &&
                (reverse == 0 || reverse == 1));
        if (shape == "extrude")
        {
            Require(values[1] >= 0 && values[1]+values[0] <= 100000);
            zLow = reverse == 1 ? -values[1]-values[0] : values[1];
        }
        else Require(values[0] <= 360 && values.Length == start + 2*count);
        return zLow;
    }

    static void StartProfile(Part part, UFModl model, bool turn, double[] v, ref int pos)
    {
        int len = Count(v[pos++], 10, 228);
        Require(pos+len <= v.Length);
        double[] dims = new double[len], min = { 1e10, 1e10, 1e10 }, max = { -1e10, -1e10, -1e10 };
        Array.Copy(v, pos, dims, 0, len);
        pos += len;
        string shape = turn ? "revolve" : "extrude";
        double low = ProfileLow(shape, dims);
        double[,] holes = Holes(shape, dims);
        Profile(part, model, dims, turn, low, min, max);
        for (int j = 0; j < holes.GetLength(0); j++)
        {
            double x = holes[j,0], y = holes[j,1], d = holes[j,2];
            Bore(model, OnlySolid(part).Tag, x, y, d, dims[0], low);
            CheckCylinder(model, OnlySolid(part), 2, new double[] { x, y, low }, d, dims[0]);
        }
        double[] at = new double[3], extent = new double[3];
        model.AskBoundingBoxExact(OnlySolid(part).Tag, Tag.Null, at, new double[3,3], extent);
        for (int i = 0; i < 3; i++)
            Require(Math.Abs(at[i]-min[i]) < 0.001 && Math.Abs(extent[i]-(max[i]-min[i])) < 0.001);
    }

    // Use only unique linear edges in the current result. A prior step's
    // topology cannot be reused after a cut or blend.
    static void Finish(Part part, UFModl model, bool blend, double[] v, ref int pos)
    {
        Require(pos+2 <= v.Length);
        double size = v[pos++];
        int count = Count(v[pos++], 1, 32);
        Require(size >= 0.01 && pos+6*count <= v.Length);
        Edge[] lines = OnlySolid(part).GetEdges();
        Tag[] selected = new Tag[count];
        for (int i = 0; i < count; i++, pos += 6)
        {
            foreach (Edge line in lines)
            {
                if (line.SolidEdgeType != Edge.EdgeType.Linear) continue;
                Point3d a, b;
                line.GetVertices(out a, out b);
                double[] limits = { Math.Min(a.X,b.X), Math.Min(a.Y,b.Y), Math.Min(a.Z,b.Z),
                                    Math.Max(a.X,b.X), Math.Max(a.Y,b.Y), Math.Max(a.Z,b.Z) };
                bool match = true;
                for (int j = 0; j < 6; j++) if (Math.Abs(limits[j]-v[pos+j]) > 0.001) match = false;
                if (!match) continue;
                Require(selected[i] == Tag.Null && Array.IndexOf(selected, line.Tag) < 0);
                selected[i] = line.Tag;
            }
            Require(selected[i] != Tag.Null);
        }
        Tag feature;
        if (blend) model.CreateBlend(Num(size), selected, 0, 0, 0, 0.001, out feature);
        else model.CreateChamfer(1, Num(size), Num(size), "45", selected, out feature);
    }

    static Tag FreeformPatch(UFModl model, double[] v, int side)
    {
        double[] knots = { 0, 0, 0, 0, 1, 1, 1, 1 };
        double[] poles = new double[64];
        // Top, bottom and four vertical ruled faces. Match each boundary
        // exactly with opposite traversal on the adjacent patch.
        for (int j = 0; j < 4; ++j)
        for (int i = 0; i < 4; ++i)
        {
            int x = i, y = j;
            if (side == 1) x = 3-i;
            if (side == 2) y = 0;
            if (side == 3) { x = 3; y = i; }
            if (side == 4) { x = 3-i; y = 3; }
            if (side == 5) { x = 0; y = 3-i; }
            int k = 4*(4*j+i);
            poles[k] = v[0]*x/3;
            poles[k+1] = v[1]*y/3;
            poles[k+2] = v[2+4*y+x]*(side == 0 ? 1 : side == 1 ? 0 : j/3.0);
            poles[k+3] = 1;
        }
        Tag patch;
        int kfix, pfix;
        model.CreateBsurf(4, 4, 4, 4, knots, knots, poles, out patch, out kfix, out pfix);
        Require(patch != Tag.Null && kfix == 0 && pfix == 0);
        return patch;
    }

    static Tag Freeform(UFModl model, double[] v)
    {
        Require(v.Length == 18);
        foreach (double a in v) Require(a >= 0.1 && a <= 100000);
        Part part = Session.GetSession().Parts.Work;
        NXOpen.Features.SewBuilder sew = part.Features.CreateSewBuilder(null);
        try
        {
            sew.Type = NXOpen.Features.SewBuilder.Types.Sheet;
            sew.BodyPreference = NXOpen.Features.SewBuilder.BodyPreferenceTypes.Solid;
            sew.Tolerance = 0.001;
            for (int i = 0; i < 6; ++i)
            {
                Tag t = FreeformPatch(model, v, i);
                Body patch = (Body)NXOpen.Utilities.NXObjectManager.Get(t);
                Require((i == 0 ? sew.TargetBodies : sew.ToolBodies).Add(patch));
            }
            sew.CommitFeature();
            Body[] bodies = part.Bodies.ToArray();
            Require(bodies.Length == 1 && bodies[0].IsSolidBody);
            return bodies[0].Tag;
        }
        finally { sew.Destroy(); }
    }

    static double Prism(Part part, UFModl model, double[] v, ref int pos, out Tag tool)
    {
        Require(pos + 5 <= v.Length);
        double height = v[pos++];
        double[] normal = {v[pos++], v[pos++], v[pos++]};
        int n = Count(v[pos++], 3, 64);
        Require(height > 0 && pos + 3*n <= v.Length);
        double[] origin = {v[pos], v[pos+1], v[pos+2]};
        Point3d[] pts = new Point3d[n];
        for (int i=0; i<n; i++) pts[i] = new Point3d(v[pos++],v[pos++],v[pos++]);
        Tag[] edges = new Tag[n], features;
        double area = 0;
        for (int i=0; i<n; i++)
        {
            Point3d a = pts[i], b = pts[(i+1)%n];
            Line edge = part.Curves.CreateLine(a,b);
            edge.Blank();
            edges[i] = edge.Tag;
            double x=a.X-origin[0], y=a.Y-origin[1], z=a.Z-origin[2];
            double r=b.X-origin[0], s=b.Y-origin[1], t=b.Z-origin[2];
            area += (y*t-z*s)*normal[0]+(z*r-x*t)*normal[1]+(x*s-y*r)*normal[2];
        }
        model.CreateExtruded(edges,"0",new string[]{"0",Num(height)},origin,normal,FeatureSigns.Nullsign,out features);
        Require(features.Length == 1);
        model.AskFeatBody(features[0],out tool);
        double volume = Mass(model,tool)[1];
        Require(Same(volume,Math.Abs(area)*height/2));
        return volume;
    }

    static double[] Compound(Part part, UFModl model, double[] v, double[] min, double[] max, ref int step)
    {
        int n = Count(v[0], 1, 63), pos = 1, holes = 0, faces = 0;
        double[] previous = new double[2];
        for (int k = 0; k < n; k++)
        {
            step = k+1;
            Require(pos+2 <= v.Length);
            int op = Count(v[pos++], 1, 12);
            Require(n > 1 || op == 11);
            bool boolean = k > 0 && (op <= 5 || op == 10 || op == 12);
            int mode = Count(v[pos++], boolean ? 1 : 0, boolean ? 3 : 0);
            int start = pos;
            double operand = 0;
            if (op == 11)
            {
                Require(k == 0 && pos+18 <= v.Length);
                double[] poles = new double[18];
                Array.Copy(v,pos,poles,0,18);
                pos += 18;
                double total = 0;
                for (int m=2; m<18; m++) total += poles[m];
                Tag patchBody = Freeform(model,poles);
                Require(Same(Mass(model,patchBody)[1],poles[0]*poles[1]*total/16));
            }
            else if (op == 6 || op == 7)
            {
                Require(k == 0 && pos < v.Length);
                StartProfile(part, model, op == 7, v, ref pos);
            }
            else if (op == 8 || op == 9)
            {
                Require(k > 0);
                Finish(part, model, op == 9, v, ref pos);
            }
            else
            {
                if (op == 5) Require(mode == 2 && ++holes <= 32);
                Tag target = k == 0 ? Tag.Null : OnlySolid(part).Tag;
                Tag tool;
                if (op == 12)
                {
                    Require(pos+9 <= v.Length);
                    double[] arc = new double[9], lo = {1e10,1e10,1e10}, hi = {-1e10,-1e10,-1e10};
                    Array.Copy(v,pos,arc,0,9);
                    pos += 9;
                    double z = Count(arc[2],0,1) == 1 ? -arc[1]-arc[0] : arc[1];
                    Tag af = ArcProfile(part,model,arc,z,lo,hi);
                    model.AskFeatBody(af,out tool);
                    operand = Mass(model,tool)[1];
                    double sweep = (arc[7]-arc[6])*Math.PI/180;
                    Require(Same(operand,arc[0]*arc[5]*arc[5]*(sweep-(arc[8]==1 ? 0 : Math.Sin(sweep)))/2));
                }
                else operand = op == 10 ? Prism(part, model, v, ref pos, out tool) : Operand(model, op, v, ref pos, out tool);
                if (k != 0)
                {
                    Require(tool != target && part.Bodies.ToArray().Length == 2);
                    int count;
                    Tag[] result;
                    if (mode == 1) model.UniteBodies(target, tool);
                    else if (mode == 2) model.SubtractBodies(target, tool, out count, out result);
                    else model.IntersectBodies(target, tool, out count, out result);
                }
            }
            Body solid = OnlySolid(part);
            int current = solid.GetFaces().Length;
            double[] reading = Mass(model, solid.Tag);
            double before = previous[1], after = reading[1];
            Require(Math.Abs(after-before) > 1e-10*Math.Max(before,after));
            if (op == 5)
            {
                double d = v[start+3], h = v[start+4];
                bool through = v[start+5] == 1;
                double area = Math.PI*d*(h-(through ? d/2 : 0));
                Require(Same(before-after,operand) && current-faces == (through ? 1 : 2));
                Require(Math.Abs(reading[0]-previous[0]-area) <= 1e-6*Math.Max(1,Math.Abs(area)));
                CheckCylinder(model, solid, 2, new double[] { v[start], v[start+1], v[start+2]-h }, d, h);
            }
            else if (op == 8 || op == 9) Require(current > faces);
            else if (mode == 1) Require(after >= Math.Max(before,operand)*(1-1e-7) && after <= (before+operand)*(1+1e-7));
            else if (mode == 2) Require(after < before && before-after <= operand*(1+1e-6));
            else if (mode == 3) Require(after < before && after <= operand*(1+1e-6));
            previous = reading;
            faces = current;
        }
        Require(pos == v.Length);
        model.AskBoundingBoxExact(OnlySolid(part).Tag, Tag.Null, min, new double[3,3], max);
        for (int j = 0; j < 3; j++) max[j] += min[j];
        return previous;
    }

    public static void Main(string[] args)
    {
        string folder = Path.GetFullPath(Read("NXAK_BOX_DIR"));
        string key = Read("NXAK_BLOCK_JOB");
        Require(key.Length == 32 && Path.GetFileName(folder) == key);
        Require(Path.Combine(folder, "temp") == Read("TEMP"));
        for (DirectoryInfo dir = new DirectoryInfo(folder); dir != null; dir = dir.Parent)
            Require((dir.Attributes & FileAttributes.ReparsePoint) == 0);
        string shape = Read("NXAK_SHAPE");
        bool compound = shape == "compound" || shape == "parametric";
        bool arc = shape == "arc_extrude";
        Require(arc || compound || shape == "box" || shape == "sphere" || shape == "cylinder" || shape == "cone" ||
                shape == "tube" || shape == "flange" || shape == "shaft" || shape == "plate" ||
                shape == "array_plate" || shape == "extrude" || shape == "revolve");
        bool profile = shape == "extrude" || shape == "revolve";
        bool array = shape == "array_plate";
        string file = Path.Combine(folder, shape == "box" ? "block.prt" : "model.prt");
        string proof = Path.Combine(folder, "csharp.json");
        Require(!File.Exists(file) && !File.Exists(proof));
        string digest = Read("NXAK_REQUEST_DIGEST");
        Require(digest.Length == 64 && digest.Trim("0123456789abcdef".ToCharArray()).Length == 0);
        string[] dims = Read("NXAK_BOX_MM").Split(',');
        if (arc) Require(dims.Length == 9);
        else if (compound) Require(dims.Length >= 13 && dims.Length <= 6400);
        else if (profile) Require(dims.Length >= 10 && dims.Length <= 228);
        else if (array) Require(dims.Length == 10);
        else if (shape == "shaft") Require(dims.Length >= 2 && dims.Length <= 48 && dims.Length%2 == 0);
        else if (shape == "plate") Require(dims.Length >= 3 && dims.Length <= 99 && dims.Length%3 == 0);
        else Require(dims.Length == (shape == "sphere" ? 1 : shape == "cylinder" ? 2 : shape == "flange" ? 6 : 3));
        double[] values = new double[dims.Length];
        for (int i = 0; i < dims.Length; i++)
        {
            double n = Double.Parse(dims[i], NumberStyles.AllowDecimalPoint | NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture);
            double low = shape == "box" ? 0.001 : (shape == "cone" && i == 1 ? 0.0 : 0.01);
            if (arc || profile || compound) low = -100000;
            if (array && (i == 5 || i == 6 || i == 9)) low = 0;
            Require(n >= low && n <= 100000);
            values[i] = n;
        }
        if (shape == "cone") Require(values[1] < values[0]);

        double zLow = profile ? ProfileLow(shape, values) : 0;
        if (arc)
        {
            Require(values[0] >= 0.01 && values[1] >= 0 && values[0]+values[1] <= 100000);
            zLow = Count(values[2], 0, 1) == 1 ? -values[1]-values[0] : values[1];
        }
        double[] min = { 1e10, 1e10, 1e10 }, max = { -1e10, -1e10, -1e10 };
        double height = shape == "extrude" ? values[0] : values.Length > 2 ? values[2] : 0;
        double chamfer = array ? values[8] : 0;
        double[,] holes = Holes(shape, values);
        double total = 0, diameter = 0;
        if (shape == "shaft")
        {
            for (int i = 0; i < values.Length; i += 2)
            {
                if (i > 0) Require(Math.Abs(values[i] - values[i-2]) >= 0.02);
                total += values[i+1];
                diameter = Math.Max(diameter, values[i]);
            }
            Require(total <= 100000);
        }
        Session session = Session.GetSession();
        Require(session.Parts.Work == null && session.Parts.Display == null);
        Part part = session.Parts.NewDisplay(file, Part.Units.Millimeters);
        CheckPart(session, part, file);
        UFModl model = UFSession.GetUFSession().Modl;
        Tag feature;
        double[] origin = new double[3];
        double[] up = { 0.0, 0.0, 1.0 };
        double[] prior = null;
        if (compound)
        {
            int step = 0;
            try { prior = Compound(part, model, values, min, max, ref step); }
            catch
            {
                // A failed plan never gets a success receipt. Retain just the
                // one-based operation index after expansion of hole patterns.
                if (step > 0)
                    using (FileStream note = new FileStream(Path.Combine(folder, "geometry_failure.json"),
                                                            FileMode.CreateNew, FileAccess.Write, FileShare.None))
                    using (StreamWriter writer = new StreamWriter(note, System.Text.Encoding.ASCII))
                        writer.Write("{\"step\":" + step.ToString(CultureInfo.InvariantCulture) + "}");
                throw;
            }
        }
        else if (shape == "sphere")
            model.CreateSphere1(FeatureSigns.Nullsign, origin, dims[0], out feature);
        else if (shape == "cylinder")
            model.CreateCyl1(FeatureSigns.Nullsign, origin, dims[1], dims[0], up, out feature);
        else if (shape == "cone")
            model.CreateCone1(FeatureSigns.Nullsign, origin, dims[2], new string[] { dims[0], dims[1] }, up, out feature);
        else if (shape == "shaft")
        {
            double[] axis = { 1, 0, 0 };
            model.CreateCyl1(FeatureSigns.Nullsign, origin, dims[1], dims[0], axis, out feature);
            Tag target;
            model.AskFeatBody(feature, out target);
            for (int i = 2; i < dims.Length; i += 2)
            {
                origin[0] += values[i-1];
                model.CreateCylinder(FeatureSigns.Positive, target, origin, dims[i+1], dims[i], axis, out feature);
            }
        }
        else
        {
            if (arc) feature = ArcProfile(part, model, values, zLow, min, max);
            else if (profile) feature = Profile(part, model, values, shape == "revolve", zLow, min, max);
            else if (shape == "tube" || shape == "flange")
                model.CreateCyl1(FeatureSigns.Nullsign, origin, dims[2], dims[0], up, out feature);
            else
                model.CreateBlock1(FeatureSigns.Nullsign, origin, new string[] { dims[0], dims[1], dims[2] }, out feature);
            Tag target;
            model.AskFeatBody(feature, out target);
            if (array && values[9] > 0) RoundBlank(part, model, values[9]);
            for (int i = 0; i < holes.GetLength(0); ++i)
            {
                double x = holes[i,0], y = holes[i,1], d = holes[i,2];
                Bore(model, target, x, y, d, height, zLow);
                if (array)
                    model.CreateCone(FeatureSigns.Negative, target, new double[] { x, y, height-chamfer },
                                     Num(chamfer+1), new string[] { Num(d), Num(d+2*(chamfer+1)) }, up, out feature);
            }
        }
        PartSaveStatus save = part.Save(BasePart.SaveComponents.False, BasePart.CloseAfterSave.True);
        try { Require(save.NumberUnsavedParts == 0); }
        finally { save.Dispose(); }
        Require(session.Parts.Work == null && session.Parts.Display == null && File.Exists(file));
        PartLoadStatus status;
        Part reopened = session.Parts.OpenDisplay(file, out status);
        try { Require(status.NumberUnloadedParts == 0); }
        finally { status.Dispose(); }
        CheckPart(session, reopened, file);
        Body[] bodies = reopened.Bodies.ToArray();
        Require(bodies.Length == 1 && bodies[0].IsSolidBody);
        double[] corner = new double[3];
        double[] lengths = new double[3];
        model.AskBoundingBoxExact(bodies[0].Tag, Tag.Null, corner, new double[3,3], lengths);
        for (int i = 0; i < 3; i++)
        {
            if (arc || profile || compound)
            {
                Require(Math.Abs(corner[i]-min[i]) < 0.001 && Math.Abs(corner[i]+lengths[i]-max[i]) < 0.001);
                continue;
            }
            bool centered = shape == "shaft" ? i > 0 :
                shape == "sphere" || (shape != "box" && shape != "plate" && !array && i < 2);
            double size = shape == "shaft" ? (centered ? diameter : total) :
                centered ? values[0] : (shape == "cylinder" ? values[1] : values[i]);
            Require(Math.Abs(corner[i] - (centered ? -size / 2 : 0)) < 0.001);
            Require(Math.Abs(lengths[i] - size) < 0.001);
        }
        for (int i = 0; i < holes.GetLength(0); ++i)
            CheckCylinder(model, bodies[0], 2, new double[] { holes[i,0], holes[i,1], zLow }, holes[i,2], height-chamfer);
        if (array) CheckEntries(model, bodies[0], holes, values);
        if (shape == "shaft")
        {
            double x = 0;
            for (int i = 0; i < values.Length; i += 2)
            {
                CheckCylinder(model, bodies[0], 0, new double[] { x, 0, 0 }, values[i], values[i+1]);
                x += values[i+1];
            }
        }
        double[] mass = Mass(model, bodies[0].Tag);
        if (arc)
        {
            double angle = (values[7]-values[6])*Math.PI/180, r = values[5];
            double area = r*r*(values[8] == 1 ? angle : angle-Math.Sin(angle))/2;
            Require(Same(mass[1], area*values[0]));
            CheckCylinder(model, bodies[0], 2, new double[] { values[3], values[4], zLow }, 2*r, values[0]);
        }
        if (compound) Require(Same(mass[1], prior[1]) && Same(mass[0], prior[0]));
        // UF units 3 return centimetres. Check the large end of the cone is at Z=0.
        if (shape == "cone")
        {
            double r = values[1] / values[0];
            double centroid = values[2] * (1 + 2*r + 3*r*r) / (4 * (1 + r + r*r));
            Require(Math.Abs(10 * mass[5] - centroid) < 0.001);
        }
        double volume = mass[1];
        Require(volume > 0 && !Double.IsInfinity(volume));
        using (FileStream stream = new FileStream(proof, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        using (StreamWriter writer = new StreamWriter(stream, System.Text.Encoding.ASCII))
        {
            writer.Write("{\"digest\":\"" + digest + "\",\"reopened\":true,\"volume_mm3\":" +
                         volume.ToString("R", CultureInfo.InvariantCulture) + "}");
        }
    }
}
