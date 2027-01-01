// Editable hub or counterbored shaft in a fresh isolated metric part. No scripts, part names or commands from the caller.
using System;
using System.Globalization;
using System.IO;
using NXOpen;
using NXOpen.UF;

public class Native774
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

    static readonly string[] HubNames = { "od", "plate", "hub", "rise", "bore" };
    static readonly string[] ShaftNames = { "d1", "d2", "d3", "l1", "l2", "l3", "bore", "recess", "depth" };

    static string Number(double value)
    {
        return value.ToString("R", CultureInfo.InvariantCulture);
    }

    static void CutOrJoin(UFModl model, Tag target, bool cut, string height, string diameter)
    {
        // All features start at the origin. Moving a shoulder cannot detach the bore.
        Tag feature;
        model.CreateCylinder(cut ? FeatureSigns.Negative : FeatureSigns.Positive, target,
                             new double[3], "nxak_" + height, "nxak_" + diameter,
                             new double[] { 0, 0, 1 }, out feature);
    }

    static void Build(Part part, bool shaft, string[] names, string[] dims)
    {
        Unit mm = part.UnitCollection.GetBase("Length");
        for (int i = 0; i < names.Length; i++)
            part.Expressions.CreateWithUnits("nxak_" + names[i] + "=" + dims[i], mm);
        if (shaft) part.Expressions.CreateWithUnits("nxak_mid=nxak_l1+nxak_l2", mm);
        part.Expressions.CreateWithUnits(shaft ? "nxak_height=nxak_mid+nxak_l3" :
                                                "nxak_height=nxak_plate+nxak_rise", mm);
        UFModl model = UFSession.GetUFSession().Modl;
        Tag first, target;
        model.CreateCyl1(FeatureSigns.Nullsign, new double[3], shaft ? "nxak_l1" : "nxak_plate",
                         shaft ? "nxak_d1" : "nxak_od", new double[] { 0, 0, 1 }, out first);
        model.AskFeatBody(first, out target);
        if (shaft) CutOrJoin(model, target, false, "mid", "d2");
        CutOrJoin(model, target, false, "height", shaft ? "d3" : "hub");
        CutOrJoin(model, target, true, "height", "bore");
        if (shaft) CutOrJoin(model, target, true, "depth", "recess");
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

    static double Annulus(double outer, double inner, double height)
    {
        return Math.PI * 0.25 * (outer - inner) * (outer + inner) * height;
    }

    static double Verify(Part part, bool shaft, string[] names, double[] v, out string rows)
    {
        rows = "";
        for (int i = 0; i < names.Length; i++)
            rows += Row(part, names[i], v[i], null) + ",";
        double height = shaft ? v[3]+v[4]+v[5] : v[1]+v[3];
        if (shaft) rows += Row(part, "mid", v[3]+v[4], "nxak_l1+nxak_l2") + ",";
        rows += Row(part, "height", height, shaft ? "nxak_mid+nxak_l3" : "nxak_plate+nxak_rise");

        Body[] bodies = part.Bodies.ToArray();
        Require(bodies.Length == 1 && bodies[0].IsSolidBody);
        UFModl model = UFSession.GetUFSession().Modl;
        double[] corner = new double[3], lengths = new double[3];
        model.AskBoundingBoxExact(bodies[0].Tag, Tag.Null, corner, new double[3,3], lengths);
        for (int i = 0; i < 3; i++)
        {
            Require(Math.Abs(corner[i] - (i < 2 ? -v[0]/2 : 0)) < 0.001);
            Require(Math.Abs(lengths[i] - (i < 2 ? v[0] : height)) < 0.001);
        }
        double[] settings = new double[11], mass = new double[47];
        settings[0] = 0.99999;
        model.AskMassProps3d(new Tag[] { bodies[0].Tag }, 1, 1, 3, 1.0, 1, settings, mass, new double[13]);
        double actual = mass[1]*1000;
        double expected = shaft ?
            Annulus(v[0], v[7], v[8]) + Annulus(v[0], v[6], v[3]-v[8]) +
            Annulus(v[1], v[6], v[4]) + Annulus(v[2], v[6], v[5]) :
            Annulus(v[0], v[4], v[1]) + Annulus(v[2], v[4], v[3]);
        Require(actual > 0 && Math.Abs(actual-expected) <= Math.Max(expected*1e-6, Math.Min(0.001, expected*1e-4)));
        return actual;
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
        Require(shape == "native_hub" || shape == "native_shaft");
        bool shaft = shape == "native_shaft";
        string[] names = shaft ? ShaftNames : HubNames;
        string file = Path.Combine(folder, "model.prt");
        string proof = Path.Combine(folder, "csharp.json");
        Require(!File.Exists(file) && !File.Exists(proof));
        string digest = Read("NXAK_REQUEST_DIGEST");
        Require(digest.Length == 64 && digest.Trim("0123456789abcdef".ToCharArray()).Length == 0);
        string[] dims = Read("NXAK_BOX_MM").Split(',');
        Require(dims.Length == names.Length);
        double[] v = new double[dims.Length];
        for (int i = 0; i < dims.Length; i++)
        {
            v[i] = Double.Parse(dims[i], NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture);
            Require(v[i] >= 0.1 && v[i] <= 100000);
        }
        if (shaft)
            Require(v[3]+v[4]+v[5] <= 100000 && v[0] >= v[1]+0.2 && v[1] >= v[2]+0.2 &&
                    v[2] >= v[6]+0.2 && v[7] >= v[6]+0.2 && v[0] >= v[7]+0.2 && v[3] >= v[8]+0.1);
        else
            Require(v[1]+v[3] <= 100000 && v[2] >= v[4]+0.2 && v[0] >= v[2]+0.2);
        Session session = Session.GetSession();
        Require(session.Parts.Work == null && session.Parts.Display == null);
        Part part = session.Parts.NewDisplay(file, Part.Units.Millimeters);
        CheckPart(session, part, file);
        Build(part, shaft, names, dims);
        PartSaveStatus save = part.Save(BasePart.SaveComponents.False, BasePart.CloseAfterSave.True);
        try { Require(save.NumberUnsavedParts == 0); }
        finally { save.Dispose(); }
        Require(session.Parts.Work == null && session.Parts.Display == null && File.Exists(file));
        PartLoadStatus status;
        Part reopened = session.Parts.OpenDisplay(file, out status);
        try { Require(status.NumberUnloadedParts == 0); }
        finally { status.Dispose(); }
        CheckPart(session, reopened, file);
        string rows;
        Verify(reopened, shaft, names, v, out rows);
        // Exercise the real feature dependencies in memory, never save the probe.
        Session.UndoMarkId mark = session.SetUndoMark(Session.MarkVisibility.Invisible, "NXAK verify");
        try
        {
            int index = shaft ? 3 : 1;
            double[] changed = (double[])v.Clone();
            changed[index] += 0.5;
            Expression expr = reopened.Expressions.FindObject("nxak_" + names[index]);
            reopened.Expressions.Edit(expr, changed[index].ToString("0.############", CultureInfo.InvariantCulture));
            Require(session.UpdateManager.DoUpdate(mark) == 0);
            Verify(reopened, shaft, names, changed, out rows);
        }
        finally
        {
            session.UndoToMark(mark, null);
            session.DeleteUndoMark(mark, null);
        }
        CheckPart(session, reopened, file);
        double volume = Verify(reopened, shaft, names, v, out rows);
        using (FileStream stream = new FileStream(proof, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        using (StreamWriter writer = new StreamWriter(stream, System.Text.Encoding.ASCII))
        {
            writer.Write("{\"digest\":\"" + digest + "\",\"reopened\":true,\"edit_verified\":true," +
                         "\"volume_mm3\":" + Number(volume) + ",\"expressions\":{" + rows + "}}");
        }
    }
}
