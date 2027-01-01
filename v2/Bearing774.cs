// Associative bearing support with fixed mounting and shaft datums; isolated metric jobs only.
using System;
using System.Globalization;
using System.IO;
using NXOpen;
using NXOpen.UF;

public class Bearing774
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

    static readonly string[] Names = { "length", "width", "foot", "span", "web", "boss", "bore", "bolt" };

    static string Number(double value)
    {
        return value.ToString("R", CultureInfo.InvariantCulture);
    }

    static void Build(Part part, string[] dims)
    {
        Unit mm = part.UnitCollection.GetBase("Length");
        for (int i = 0; i < Names.Length; i++)
            part.Expressions.CreateWithUnits("nxak_" + Names[i] + "=" + dims[i], mm);
        part.Expressions.CreateWithUnits("nxak_height=nxak_foot+nxak_span", mm);
        part.Expressions.CreateWithUnits("nxak_reach=nxak_web+10", mm);
        UFModl model = UFSession.GetUFSession().Modl;
        Tag feature, target;
        model.CreateBlock1(FeatureSigns.Nullsign, new double[3],
                           new string[] { "nxak_length", "nxak_width", "nxak_foot" }, out feature);
        model.AskFeatBody(feature, out target);
        // The web overlaps the foot. Its top follows changes to the foot thickness.
        model.CreateBlock(FeatureSigns.Positive, target, new double[] { 28, 14, 0 },
                          new string[] { "nxak_span", "nxak_web", "nxak_height" }, out feature);
        double[] center = { 60, 9, 44 }, axis = { 0, 1, 0 };
        model.CreateCylinder(FeatureSigns.Positive, target, center, "nxak_reach", "nxak_boss", axis, out feature);
        model.CreateCylinder(FeatureSigns.Negative, target, center, "nxak_reach", "nxak_bore", axis, out feature);
        foreach (double x in new double[] { 12, 108 })
            foreach (double y in new double[] { 12, 48 })
                model.CreateCylinder(FeatureSigns.Negative, target, new double[] { x, y, 0 },
                                     "nxak_foot", "nxak_bolt", new double[] { 0, 0, 1 }, out feature);
    }

    static string Row(Part part, string name, double expected, string formula)
    {
        Expression expr = part.Expressions.FindObject("nxak_" + name);
        Require(expr.Name == "nxak_" + name && Math.Abs(expr.Value - expected) < 1e-6);
        string fields = "\"mm\":" + Number(expr.Value);
        if (formula != null)
        {
            Require(expr.RightHandSide.Replace(" ", "") == formula);
            fields += ",\"formula\":\"" + formula + "\"";
        }
        return "\"nxak_" + name + "\":{" + fields + "}";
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

    static double Verify(Part part, double[] v, out string rows)
    {
        rows = "";
        for (int i = 0; i < Names.Length; i++)
            rows += Row(part, Names[i], v[i], null) + ",";
        double height = v[2]+v[3], reach = v[4]+10;
        rows += Row(part, "height", height, "nxak_foot+nxak_span") + ",";
        rows += Row(part, "reach", reach, "nxak_web+10");

        Body[] bodies = part.Bodies.ToArray();
        Require(bodies.Length == 1 && bodies[0].IsSolidBody);
        UFModl model = UFSession.GetUFSession().Modl;
        double[] corner = new double[3], lengths = new double[3];
        model.AskBoundingBoxExact(bodies[0].Tag, Tag.Null, corner, new double[3,3], lengths);
        for (int i = 0; i < 3; i++)
        {
            Require(Math.Abs(corner[i]) < 0.001);
            Require(Math.Abs(lengths[i] - (i < 2 ? v[i] : height)) < 0.001);
        }
        CheckCylinder(model, bodies[0], 1, new double[] { 60, 9, 44 }, v[6], reach);
        foreach (double x in new double[] { 12, 108 })
            foreach (double y in new double[] { 12, 48 })
                CheckCylinder(model, bodies[0], 2, new double[] { x, y, 0 }, v[7], v[2]);
        double[] settings = new double[11], mass = new double[47];
        settings[0] = 0.99999;
        model.AskMassProps3d(new Tag[] { bodies[0].Tag }, 1, 1, 3, 1.0, 1, settings, mass, new double[13]);
        double actual = mass[1]*1000;
        double expected = v[0]*v[1]*v[2] + v[3]*v[3]*v[4] + Math.PI/4 *
                          (10*v[5]*v[5] - reach*v[6]*v[6] - 4*v[2]*v[7]*v[7]);
        Require(actual > 0 && Math.Abs(actual-expected) <= Math.Max(expected*1e-6, Math.Min(0.001, expected*1e-4)));
        return actual;
    }

    static string Digest(string file)
    {
        Require((File.GetAttributes(file) & FileAttributes.ReparsePoint) == 0);
        // The NX 2612 Journal compiler does not reference the crypto assembly.
        // Resolve only the standard SHA256 implementation on CoreCLR or .NET Framework.
        const string api = "System.Security.Cryptography.SHA256";
        Type type = typeof(object).Assembly.GetType(api) ?? Type.GetType(api + ", System.Security.Cryptography", true);
        using (var sha = (IDisposable)type.GetMethod("Create", Type.EmptyTypes).Invoke(null, null))
        using (var stream = File.OpenRead(file))
        {
            var compute = type.GetMethod("ComputeHash", new Type[] { typeof(Stream) });
            byte[] digest = (byte[])compute.Invoke(sha, new object[] { stream });
            return BitConverter.ToString(digest).Replace("-", "").ToLowerInvariant();
        }
    }

    static Part Open(Session session, string file)
    {
        PartLoadStatus status;
        Part part = session.Parts.OpenDisplay(file, out status);
        try { Require(status.NumberUnloadedParts == 0); }
        finally { status.Dispose(); }
        CheckPart(session, part, file);
        Require(part.ComponentAssembly.RootComponent == null);
        return part;
    }

    static double[] Dimensions(string[] dims)
    {
        Require(dims.Length == Names.Length);
        double[] v = new double[dims.Length];
        for (int i = 0; i < dims.Length; i++)
        {
            v[i] = Double.Parse(dims[i], NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture);
            Require(v[i] >= 0.1 && v[i] <= 100000);
        }
        Require(v[7] >= 2 && v[7] <= 16 && v[0] >= 110+v[7]/2 && v[1] >= 50+v[7]/2);
        Require(v[4] >= 8 && v[1] >= 21+v[4] && 28+v[3] <= 106-v[7]/2);
        Require(v[6] >= 6 && v[5] >= v[6]+6 && v[5] <= 60 && v[3] >= 34+v[5]/2);
        Require(v[2] >= 4 && v[2] <= 42-v[5]/2 && v[2]+v[3] >= 46+v[5]/2);
        return v;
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
        bool edit = shape == "native_edit";
        if (edit) shape = Read("NXAK_EDIT_KIND");
        Require(shape == "native_bearing");
        string file = Path.Combine(folder, edit ? "editing.prt" : "model.prt");
        string proof = Path.Combine(folder, "csharp.json");
        Require(!File.Exists(Path.Combine(folder, "model.prt")) && !File.Exists(proof));
        string digest = Read("NXAK_REQUEST_DIGEST");
        Require(digest.Length == 64 && digest.Trim("0123456789abcdef".ToCharArray()).Length == 0);
        string[] dims = Read("NXAK_BOX_MM").Split(',');
        double[] v = Dimensions(dims);
        Session session = Session.GetSession();
        Require(session.Parts.Work == null && session.Parts.Display == null);
        Part part;
        string rows, source = "", edited = "";
        if (edit)
        {
            // Python supplies only an exclusive copy in this fresh job. Never open the source.
            source = Digest(file);
            Require(source == Read("NXAK_EDIT_SHA"));
            double[] original = Dimensions(Read("NXAK_BASE_MM").Split(','));
            part = Open(session, file);
            Verify(part, original, out rows);
            Session.UndoMarkId change = session.SetUndoMark(Session.MarkVisibility.Invisible, "NXAK copy");
            int edits = 0;
            for (int i = 0; i < Names.Length; i++)
                if (original[i] != v[i])
                {
                    part.Expressions.Edit(part.Expressions.FindObject("nxak_" + Names[i]), dims[i]);
                    edits++;
                }
            Require(edits > 0 && session.UpdateManager.DoUpdate(change) == 0);
            CheckPart(session, part, file);
            Verify(part, v, out rows);
            session.DeleteUndoMark(change, null);
        }
        else
        {
            part = session.Parts.NewDisplay(file, Part.Units.Millimeters);
            CheckPart(session, part, file);
            Build(part, dims);
        }
        PartSaveStatus save = part.Save(BasePart.SaveComponents.False, BasePart.CloseAfterSave.True);
        try { Require(save.NumberUnsavedParts == 0); }
        finally { save.Dispose(); }
        Require(session.Parts.Work == null && session.Parts.Display == null && File.Exists(file));
        if (edit)
        {
            edited = Digest(file);
            Require(edited != source);
        }
        Part reopened = Open(session, file);
        Verify(reopened, v, out rows);
        // Exercise the real feature dependencies in memory, never save the probe.
        Session.UndoMarkId mark = session.SetUndoMark(Session.MarkVisibility.Invisible, "NXAK verify");
        try
        {
            // Perturb the web thickness to exercise the dependent boss and shaft hole.
            double[] changed = (double[])v.Clone();
            changed[4] += v[4] >= 8.5 ? -0.5 : 0.5;
            if (changed[1] < changed[4]+21) changed[1] += 1;
            for (int i = 0; i < Names.Length; i++)
                if (changed[i] != v[i])
                    reopened.Expressions.Edit(reopened.Expressions.FindObject("nxak_" + Names[i]),
                                               changed[i].ToString("0.############", CultureInfo.InvariantCulture));
            Require(session.UpdateManager.DoUpdate(mark) == 0);
            Verify(reopened, changed, out rows);
        }
        finally
        {
            session.UndoToMark(mark, null);
            session.DeleteUndoMark(mark, null);
        }
        CheckPart(session, reopened, file);
        double volume = Verify(reopened, v, out rows);
        string hashes = "";
        if (edit)
        {
            Require(Digest(file) == edited);
            hashes = "\"source_sha256\":\"" + source + "\",\"edited_sha256\":\"" + edited + "\",";
        }
        using (FileStream stream = new FileStream(proof, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        using (StreamWriter writer = new StreamWriter(stream, System.Text.Encoding.ASCII))
        {
            writer.Write("{\"digest\":\"" + digest + "\",\"reopened\":true,\"edit_verified\":true," +
                         hashes + "\"volume_mm3\":" + Number(volume) + ",\"expressions\":{" + rows + "}}");
        }
    }
}
