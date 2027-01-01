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

    public static void Main(string[] args)
    {
        string folder = Path.GetFullPath(Read("NXAK_BOX_DIR"));
        string key = Read("NXAK_BLOCK_JOB");
        Require(key.Length == 32 && Path.GetFileName(folder) == key);
        Require(Path.Combine(folder, "temp") == Read("TEMP"));
        for (DirectoryInfo dir = new DirectoryInfo(folder); dir != null; dir = dir.Parent)
            Require((dir.Attributes & FileAttributes.ReparsePoint) == 0);
        string shape = Read("NXAK_SHAPE");
        Require(shape == "box" || shape == "sphere" || shape == "cylinder" || shape == "cone");
        string file = Path.Combine(folder, shape == "box" ? "block.prt" : "model.prt");
        string proof = Path.Combine(folder, "csharp.json");
        Require(!File.Exists(file) && !File.Exists(proof));
        string digest = Read("NXAK_REQUEST_DIGEST");
        Require(digest.Length == 64 && digest.Trim("0123456789abcdef".ToCharArray()).Length == 0);
        string[] dims = Read("NXAK_BOX_MM").Split(',');
        Require(dims.Length == (shape == "sphere" ? 1 : shape == "cylinder" ? 2 : 3));
        double[] values = new double[dims.Length];
        for (int i = 0; i < dims.Length; i++)
        {
            double n = Double.Parse(dims[i], NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture);
            double low = shape == "box" ? 0.001 : (shape == "cone" && i == 1 ? 0.0 : 0.01);
            Require(n >= low && n <= 100000);
            values[i] = n;
        }
        if (shape == "cone") Require(values[1] < values[0]);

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
        else
            model.CreateBlock1(FeatureSigns.Nullsign, origin, dims, out feature);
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
            bool centered = shape == "sphere" || (shape != "box" && i < 2);
            double size = centered ? values[0] : i == 2 ? values[values.Length - 1] : values[i];
            Require(Math.Abs(corner[i] - (centered ? -size / 2 : 0)) < 0.001);
            Require(Math.Abs(lengths[i] - size) < 0.001);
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
