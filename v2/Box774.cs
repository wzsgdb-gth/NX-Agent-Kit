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

    public static void Main(string[] args)
    {
        string folder = Path.GetFullPath(Read("NXAK_BOX_DIR"));
        string key = Read("NXAK_BLOCK_JOB");
        Require(key.Length == 32 && Path.GetFileName(folder) == key);
        Require(Path.Combine(folder, "temp") == Read("TEMP"));
        for (DirectoryInfo dir = new DirectoryInfo(folder); dir != null; dir = dir.Parent)
            Require((dir.Attributes & FileAttributes.ReparsePoint) == 0);
        string shape = Read("NXAK_SHAPE");
        Require(shape == "box" || shape == "sphere" || shape == "cylinder" || shape == "cone" ||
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
        if (profile) Require(dims.Length >= 10 && dims.Length <= 228);
        else if (array) Require(dims.Length == 10);
        else if (shape == "shaft") Require(dims.Length >= 2 && dims.Length <= 48 && dims.Length%2 == 0);
        else if (shape == "plate") Require(dims.Length >= 3 && dims.Length <= 99 && dims.Length%3 == 0);
        else Require(dims.Length == (shape == "sphere" ? 1 : shape == "cylinder" ? 2 : shape == "flange" ? 6 : 3));
        double[] values = new double[dims.Length];
        for (int i = 0; i < dims.Length; i++)
        {
            double n = Double.Parse(dims[i], NumberStyles.AllowDecimalPoint | NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture);
            double low = shape == "box" ? 0.001 : (shape == "cone" && i == 1 ? 0.0 : 0.01);
            if (profile) low = -100000;
            if (array && (i == 5 || i == 6 || i == 9)) low = 0;
            Require(n >= low && n <= 100000);
            values[i] = n;
        }
        if (shape == "cone") Require(values[1] < values[0]);

        double zLow = 0;
        double[] min = { 1e10, 1e10, 1e10 }, max = { -1e10, -1e10, -1e10 };
        if (profile)
        {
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
        }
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
        if (shape == "sphere")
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
            if (profile) feature = Profile(part, model, values, shape == "revolve", zLow, min, max);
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
            if (profile)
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
        double[] settings = new double[11];
        settings[0] = 0.99999;
        double[] mass = new double[47];
        model.AskMassProps3d(new Tag[] { bodies[0].Tag }, 1, 1, 3, 1.0, 1, settings, mass, new double[13]);
        // UF units 3 return centimetres. Check the large end of the cone is at Z=0.
        if (shape == "cone")
        {
            double r = values[1] / values[0];
            double centroid = values[2] * (1 + 2*r + 3*r*r) / (4 * (1 + r + r*r));
            Require(Math.Abs(10 * mass[5] - centroid) < 0.001);
        }
        double volume = mass[1] * 1000.0;
        Require(volume > 0 && !Double.IsInfinity(volume));
        using (FileStream stream = new FileStream(proof, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        using (StreamWriter writer = new StreamWriter(stream, System.Text.Encoding.ASCII))
        {
            writer.Write("{\"digest\":\"" + digest + "\",\"reopened\":true,\"volume_mm3\":" +
                         volume.ToString("R", CultureInfo.InvariantCulture) + "}");
        }
    }
}
