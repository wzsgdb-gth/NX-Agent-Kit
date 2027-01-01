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
    static void Bore(UFModl model, Tag body, double x, double y, double diameter, double h)
    {
        Tag cut;
        model.CreateCylinder(FeatureSigns.Negative, body, new double[] { x, y, -1 },
                             Num(h + 2), Num(diameter), new double[] { 0, 0, 1 }, out cut);
    }

    static double[,] Holes(string shape, double[] v)
    {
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
                shape == "tube" || shape == "flange" || shape == "shaft" || shape == "plate");
        string file = Path.Combine(folder, shape == "box" ? "block.prt" : "model.prt");
        string proof = Path.Combine(folder, "csharp.json");
        Require(!File.Exists(file) && !File.Exists(proof));
        string digest = Read("NXAK_REQUEST_DIGEST");
        Require(digest.Length == 64 && digest.Trim("0123456789abcdef".ToCharArray()).Length == 0);
        string[] dims = Read("NXAK_BOX_MM").Split(',');
        if (shape == "shaft") Require(dims.Length >= 2 && dims.Length <= 48 && dims.Length%2 == 0);
        else if (shape == "plate") Require(dims.Length >= 3 && dims.Length <= 99 && dims.Length%3 == 0);
        else Require(dims.Length == (shape == "sphere" ? 1 : shape == "cylinder" ? 2 : shape == "flange" ? 6 : 3));
        double[] values = new double[dims.Length];
        for (int i = 0; i < dims.Length; i++)
        {
            double n = Double.Parse(dims[i], NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture);
            double low = shape == "box" ? 0.001 : (shape == "cone" && i == 1 ? 0.0 : 0.01);
            Require(n >= low && n <= 100000);
            values[i] = n;
        }
        if (shape == "cone") Require(values[1] < values[0]);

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
            if (shape == "tube" || shape == "flange")
                model.CreateCyl1(FeatureSigns.Nullsign, origin, dims[2], dims[0], up, out feature);
            else
                model.CreateBlock1(FeatureSigns.Nullsign, origin, new string[] { dims[0], dims[1], dims[2] }, out feature);
            Tag target;
            model.AskFeatBody(feature, out target);
            for (int i = 0; i < holes.GetLength(0); ++i)
                Bore(model, target, holes[i,0], holes[i,1], holes[i,2], values[2]);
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
            bool centered = shape == "shaft" ? i > 0 :
                shape == "sphere" || (shape != "box" && shape != "plate" && i < 2);
            double size = shape == "shaft" ? (centered ? diameter : total) :
                centered ? values[0] : (shape == "cylinder" ? values[1] : values[i]);
            Require(Math.Abs(corner[i] - (centered ? -size / 2 : 0)) < 0.001);
            Require(Math.Abs(lengths[i] - size) < 0.001);
        }
        for (int i = 0; i < holes.GetLength(0); ++i)
            CheckCylinder(model, bodies[0], 2, new double[] { holes[i,0], holes[i,1], 0 }, holes[i,2], values[2]);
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
