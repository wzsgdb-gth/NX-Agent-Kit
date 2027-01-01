// Associative XY sketch and extrusion. Editing is restricted to an isolated, hash-checked job copy.
using System;
using System.Globalization;
using System.IO;
using NXOpen;
using NXOpen.UF;

public class Sketch774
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

    static readonly string[] Names = { "length", "width", "height" };

    static string Number(double value)
    {
        return value.ToString("R", CultureInfo.InvariantCulture);
    }

    static Sketch.ConstraintGeometry End(Line line, Sketch.ConstraintPointType type)
    {
        Sketch.ConstraintGeometry g = new Sketch.ConstraintGeometry();
        g.Geometry = line;
        g.PointType = type;
        return g;
    }

    static Sketch.DimensionGeometry Vertex(Line line, Sketch.AssocType type)
    {
        Sketch.DimensionGeometry g = new Sketch.DimensionGeometry();
        g.Geometry = line;
        g.AssocType = type;
        g.HelpPoint = new Point3d();
        return g;
    }

    static void Solved(Sketch sketch)
    {
        int free;
        Sketch.Status status = sketch.GetStatus(out free);
        if (status == Sketch.Status.NotEvaluated)
        {
            // Newer releases can defer evaluation. NX 1872 lacks this method.
            System.Reflection.MethodInfo calculate = typeof(Sketch).GetMethod("CalculateStatus", Type.EmptyTypes);
            Require(calculate != null);
            calculate.Invoke(sketch, null);
            status = sketch.GetStatus(out free);
        }
        Require(status == Sketch.Status.WellConstrained && free == 0);
    }

    static void Build(Part part, string[] dims, double[] v)
    {
        Unit mm = part.UnitCollection.GetBase("Length");
        Expression[] inputs = new Expression[3];
        for (int i = 0; i < 3; i++)
            inputs[i] = part.Expressions.CreateWithUnits("nxak_" + Names[i] + "=" + dims[i], mm);
        Sketch sketch;
        var create = part.Sketches.CreateNewSketchInPlaceBuilder(null);
        try { sketch = (Sketch)create.Commit(); }
        finally { create.Destroy(); }

        Point3d origin = new Point3d();
        Point3d[] points = { origin, new Point3d(v[0],0,0), new Point3d(v[0],v[1],0), new Point3d(0,v[1],0) };
        Line[] lines = new Line[4];
        for (int i = 0; i < 4; i++)
            lines[i] = part.Curves.CreateLine(points[i], points[(i+1)%4]);
        sketch.Activate(Sketch.ViewReorient.False);
        try
        {
            foreach (Line line in lines)
                sketch.AddGeometry(line, Sketch.InferConstraintsOption.InferNoConstraints);
            for (int i = 0; i < 4; i++)
            {
                sketch.CreateCoincidentConstraint(End(lines[i], Sketch.ConstraintPointType.EndVertex),
                    End(lines[(i+1)%4], Sketch.ConstraintPointType.StartVertex));
                Sketch.ConstraintGeometry g = End(lines[i], Sketch.ConstraintPointType.None);
                if (i%2 == 0) sketch.CreateHorizontalConstraint(g);
                else sketch.CreateVerticalConstraint(g);
            }
            sketch.CreateFixedConstraint(End(lines[0], Sketch.ConstraintPointType.StartVertex));
            for (int i = 0; i < 2; i++)
                sketch.CreateDimension(i == 0 ? Sketch.ConstraintType.HorizontalDim : Sketch.ConstraintType.VerticalDim,
                    Vertex(lines[i], Sketch.AssocType.StartPoint), Vertex(lines[i], Sketch.AssocType.EndPoint),
                    i == 0 ? new Point3d(v[0]/2,-v[1]*0.2,0) : new Point3d(v[0]*1.2,v[1]/2,0),
                    inputs[i], Sketch.DimensionOption.CreateAsDriving);
            sketch.Update();
            Solved(sketch);
        }
        finally { sketch.Deactivate(Sketch.ViewReorient.False, Sketch.UpdateLevel.Model); }

        Section section = part.Sections.CreateSection(0.001, 0.001, 0.5);
        SelectionIntentRule rule = part.ScRuleFactory.CreateRuleCurveDumb(lines);
        section.AddToSection(new SelectionIntentRule[] { rule }, lines[0], null, null, origin, Section.Mode.Create);
        var extrude = part.Features.CreateExtrudeBuilder(null);
        try
        {
            extrude.Section = section;
            extrude.Direction = part.Directions.CreateDirection(origin, new Vector3d(0,0,1),
                SmartObject.UpdateOption.WithinModeling);
            extrude.Limits.StartExtend.Value.RightHandSide = "0";
            extrude.Limits.EndExtend.Value.RightHandSide = "nxak_height";
            extrude.CommitFeature();
        }
        finally { extrude.Destroy(); }
    }

    static double Verify(Part part, double[] v, out string rows)
    {
        Sketch[] sketches = part.Sketches.ToArray();
        Require(sketches.Length == 1);
        Sketch sketch = sketches[0];
        sketch.Activate(Sketch.ViewReorient.False);
        try { Solved(sketch); }
        finally { sketch.Deactivate(Sketch.ViewReorient.False, Sketch.UpdateLevel.Model); }

        rows = "";
        for (int i = 0; i < 3; i++)
        {
            string name = "nxak_" + Names[i];
            Expression expr = part.Expressions.FindObject(name);
            Require(expr.Name == name && Math.Abs(expr.Value - v[i]) < 1e-6);
            rows += (i == 0 ? "" : ",") + "\"" + name + "\":{\"mm\":" + Number(expr.Value) + "}";
        }
        Body[] bodies = part.Bodies.ToArray();
        Require(bodies.Length == 1 && bodies[0].IsSolidBody);
        UFModl model = UFSession.GetUFSession().Modl;
        double[] corner = new double[3], lengths = new double[3];
        model.AskBoundingBoxExact(bodies[0].Tag, Tag.Null, corner, new double[3,3], lengths);
        for (int i = 0; i < 3; i++)
        {
            Require(Math.Abs(corner[i] - 0) < 0.001);
            Require(Math.Abs(lengths[i] - v[i]) < 0.001);
        }
        double[] settings = new double[11], mass = new double[47];
        settings[0] = 0.99999;
        model.AskMassProps3d(new Tag[] { bodies[0].Tag }, 1, 1, 3, 1.0, 1, settings, mass, new double[13]);
        double actual = mass[1]*1000;
        double expected = v[0]*v[1]*v[2];
        Require(actual > 0 && Math.Abs(actual-expected) <= Math.Max(expected*1e-6, Math.Min(0.001, expected*1e-4)));
        return actual;
    }

    static string Hash(string file)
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
        return part;
    }

    static double[] Parse(string[] dims)
    {
        Require(dims.Length == 3);
        double[] v = new double[3];
        for (int i = 0; i < 3; i++)
        {
            v[i] = Double.Parse(dims[i], NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture);
            Require(v[i] >= 0.1 && v[i] <= 100000);
        }
        return v;
    }

    static void Change(Session session, Part part, Session.UndoMarkId mark, double[] before, string[] dims)
    {
        double[] after = Parse(dims);
        bool changed = false;
        for (int i = 0; i < 3; i++)
            if (after[i] != before[i])
            {
                part.Expressions.Edit(part.Expressions.FindObject("nxak_" + Names[i]), dims[i]);
                changed = true;
            }
        Require(changed && session.UpdateManager.DoUpdate(mark) == 0);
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
        Require(edit ? Read("NXAK_EDIT_KIND") == "native_sketch" : shape == "native_sketch");
        string file = Path.Combine(folder, edit ? "editing.prt" : "model.prt");
        string proof = Path.Combine(folder, "csharp.json");
        Require(File.Exists(file) == edit && !File.Exists(proof) && !File.Exists(Path.Combine(folder, "model.prt")));
        string digest = Read("NXAK_REQUEST_DIGEST");
        Require(digest.Length == 64 && digest.Trim("0123456789abcdef".ToCharArray()).Length == 0);
        string[] dims = Read("NXAK_BOX_MM").Split(',');
        double[] v = Parse(dims);
        Session session = Session.GetSession();
        Require(session.Parts.Work == null && session.Parts.Display == null);
        Part part;
        string source = "", rows;
        if (edit)
        {
            source = Hash(file);
            Require(source == Read("NXAK_EDIT_SHA"));
            double[] previous = Parse(Read("NXAK_BASE_MM").Split(','));
            part = Open(session, file);
            Verify(part, previous, out rows);
            var editMark = session.SetUndoMark(Session.MarkVisibility.Invisible, "NXAK modify copy");
            Change(session, part, editMark, previous, dims);
            Verify(part, v, out rows);
            Require(Hash(file) == source);
        }
        else
        {
            part = session.Parts.NewDisplay(file, Part.Units.Millimeters);
            CheckPart(session, part, file);
            Build(part, dims, v);
        }
        CheckPart(session, part, file);
        PartSaveStatus save = part.Save(BasePart.SaveComponents.False, BasePart.CloseAfterSave.True);
        try { Require(save.NumberUnsavedParts == 0); }
        finally { save.Dispose(); }
        Require(session.Parts.Work == null && session.Parts.Display == null && File.Exists(file));
        Part reopened = Open(session, file);
        Verify(reopened, v, out rows);
        // Change both sketch dimensions and extrusion depth without saving the probe.
        Session.UndoMarkId mark = session.SetUndoMark(Session.MarkVisibility.Invisible, "NXAK verify");
        try
        {
            string[] test = new string[3];
            for (int i = 0; i < 3; i++)
                test[i] = (v[i] + (v[i] > 99999 ? -0.5 : 0.5)).ToString("0.############", CultureInfo.InvariantCulture);
            Change(session, reopened, mark, v, test);
            Verify(reopened, Parse(test), out rows);
        }
        finally
        {
            session.UndoToMark(mark, null);
            session.DeleteUndoMark(mark, null);
        }
        CheckPart(session, reopened, file);
        double volume = Verify(reopened, v, out rows);
        string extra = "";
        if (edit)
        {
            string edited = Hash(file);
            Require(edited != source);
            extra = "\"source_sha256\":\"" + source + "\",\"edited_sha256\":\"" + edited + "\",";
        }
        using (FileStream stream = new FileStream(proof, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        using (StreamWriter writer = new StreamWriter(stream, System.Text.Encoding.ASCII))
        {
            writer.Write("{\"digest\":\"" + digest + "\",\"reopened\":true,\"edit_verified\":true," +
                         "\"fully_constrained\":true,\"degrees_of_freedom\":0," + extra +
                         "\"volume_mm3\":" + Number(volume) + ",\"expressions\":{" + rows + "}}");
        }
    }
}
