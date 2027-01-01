// Associative mirrored and linearly patterned six-hole plate.
using System;
using System.Globalization;
using System.IO;
using NXOpen;
using NXOpen.UF;

using NXOpen.Features;
using NXOpen.GeometricUtilities;
using Type = System.Type;

public class Pattern774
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

    static readonly string[] Names = { "length", "width", "height", "pitch", "margin", "d" };
    static readonly string[] Derived = { "mid", "left", "right", "back", "ycenter" };
    static readonly string[] Formulas = { "nxak_length/2", "nxak_mid-nxak_pitch", "nxak_mid+nxak_pitch", "nxak_width-nxak_margin", "nxak_width/2" };

    static string Number(double value)
    {
        return value.ToString("R", CultureInfo.InvariantCulture);
    }

    const SmartObject.UpdateOption Update = SmartObject.UpdateOption.WithinModeling;
    const Scalar.DimensionalityType Length = Scalar.DimensionalityType.Length;
    static readonly Point3d Origin = new Point3d(0, 0, 0);

    static Scalar Linked(Part part, string name)
    {
        return part.Scalars.CreateScalarExpression(part.Expressions.FindObject("nxak_" + name), Length, Update);
    }

    static Feature Seed(Part part, string x, string y)
    {
        Body target = part.Bodies.ToArray()[0];
        Point point = part.Points.CreatePoint(Linked(part,x), Linked(part,y), part.Scalars.CreateScalar(0, Length, Update), Update);
        Direction dir = part.Directions.CreateDirection(Origin, new Vector3d(0, 0, 1), Update);
        CylinderBuilder cutter = part.Features.CreateCylinderBuilder(null);
        try
        {
            cutter.Axis = part.Axes.CreateAxis(point, dir, Update);
            cutter.ParentAssociativity = true;
            cutter.Diameter.RightHandSide = "nxak_d";
            cutter.Height.RightHandSide = "nxak_height";
            cutter.BooleanOption.Type = BooleanOperation.BooleanType.Subtract;
            cutter.BooleanOption.SetTargetBodies(new Body[] { target });
            return cutter.CommitFeature();
        }
        finally { cutter.Destroy(); }
    }

    static void Mirror(Part part, Feature seed, double width)
    {
        MirrorFeatureBuilder mirror = part.Features.CreateMirrorFeatureBuilder(null);
        try
        {
            mirror.FeatureSet.Add(seed);
            mirror.PlaneOption = MirrorFeatureBuilder.PlaneOptions.New;
            Vector3d normal = new Vector3d(0, 1, 0);
            Plane plane = part.Planes.CreatePlane(new Point3d(0, width/2, 0), normal, Update);
            plane.SetMethod(PlaneTypes.MethodType.PointDir);
            Scalar zero = part.Scalars.CreateScalar(0, Length, Update);
            Point point = part.Points.CreatePoint(zero, Linked(part,"ycenter"), zero, Update);
            Direction direction = part.Directions.CreateDirection(Origin, normal, Update);
            plane.SetGeometry(new NXObject[] { point, direction });
            plane.Evaluate();
            mirror.PlaneConstructor = plane;
            Require(mirror.Validate());
            mirror.CommitFeature();
        }
        finally { mirror.Destroy(); }
    }

    static void Pattern(Part part, Feature[] seeds)
    {
        PatternFeatureBuilder pattern = part.Features.CreatePatternFeatureBuilder(null);
        try
        {
            pattern.FeatureList.Add(seeds);
            pattern.PatternMethod = PatternFeatureBuilder.PatternMethodOptions.Simple;
            pattern.PatternService.PatternType = PatternDefinition.PatternEnum.Linear;
            var layout = pattern.PatternService.RectangularDefinition;
            layout.XDirection = part.Directions.CreateDirection(Origin, new Vector3d(1, 0, 0), Update);
            layout.XSpacing.NCopies.SetFormula("2");
            layout.XSpacing.PitchDistance.SetFormula("2*nxak_pitch");
            Require(pattern.Validate());
            pattern.CommitFeature();
        }
        finally { pattern.Destroy(); }
    }

    static void Build(Part part, bool nodes, string[] dims, double width)
    {
        Unit mm = part.UnitCollection.GetBase("Length");
        for (int i = 0; i < Names.Length; i++)
            part.Expressions.CreateWithUnits("nxak_" + Names[i] + "=" + dims[i], mm);
        for (int i = 0; i < (nodes ? 5 : 4); i++)
            part.Expressions.CreateWithUnits("nxak_" + Derived[i] + "=" + Formulas[i], mm);
        BlockFeatureBuilder blank = part.Features.CreateBlockFeatureBuilder(null);
        try
        {
            blank.SetOriginAndLengths(Origin, "nxak_length", "nxak_width", "nxak_height");
            blank.CommitFeature();
        }
        finally { blank.Destroy(); }
        if (nodes)
        {
            // Independent seeds keep mirror and array parents unambiguous.
            Mirror(part, Seed(part, "mid", "margin"), width);
            Pattern(part, new Feature[] { Seed(part,"left","margin"), Seed(part,"left","back") });
        }
        else
        {
            foreach (string y in new string[] { "margin", "back" })
                foreach (string x in new string[] { "left", "mid", "right" })
                    Seed(part,x,y);
        }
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

    static void CheckHoles(UFModl model, Body body, double[] v)
    {
        bool[,] seen = new bool[3,2];
        int count = 0;
        foreach (Face face in body.GetFaces())
        {
            if (face.SolidFaceType != Face.FaceType.Cylindrical) continue;
            int kind, sense;
            double radius, unused;
            double[] at = new double[3], axis = new double[3], box = new double[6];
            model.AskFaceData(face.Tag, out kind, at, axis, box, out radius, out unused, out sense);
            Require(sense == -1 && Math.Abs(axis[2]) > 0.999999 && Math.Abs(2*radius-v[5]) < 0.002);
            model.AskBoundingBox(face.Tag, box);
            Require(Math.Abs(box[2]) < 0.002 && Math.Abs(box[5]-v[2]) < 0.002);
            int hits = 0;
            for (int i=0; i<3; i++)
                for (int j=0; j<2; j++)
                {
                    double x = v[0]/2 + (i-1)*v[3], y = j == 0 ? v[4] : v[1]-v[4];
                    if (Math.Abs(x-at[0]) > 0.002 || Math.Abs(y-at[1]) > 0.002) continue;
                    Require(!seen[i,j]);
                    seen[i,j] = true;
                    hits++;
                }
            Require(hits == 1);
            count++;
        }
        Require(count == 6);
    }

    static double Verify(Part part, bool nodes, double[] v, out string rows)
    {
        rows = "";
        for (int i = 0; i < Names.Length; i++)
            rows += Row(part, Names[i], v[i], null) + ",";
        double mid = v[0]/2;
        double[] values = { mid, mid-v[3], mid+v[3], v[1]-v[4], v[1]/2 };
        for (int i = 0; i < (nodes ? 5 : 4); i++)
            rows += (i == 0 ? "" : ",") + Row(part, Derived[i], values[i], Formulas[i]);

        bool mirror = false, pattern = false;
        foreach (Feature feature in part.Features)
        {
            string type = feature.FeatureType.Replace(" ","").Replace("_","").ToUpperInvariant();
            mirror |= type == "MIRRORSET";
            pattern |= type == "PATTERNFEATURE";
        }
        Require(nodes == mirror && nodes == pattern);
        Body[] bodies = part.Bodies.ToArray();
        Require(bodies.Length == 1 && bodies[0].IsSolidBody);
        UFModl model = UFSession.GetUFSession().Modl;
        CheckHoles(model,bodies[0],v);
        double[] corner = new double[3], lengths = new double[3];
        model.AskBoundingBoxExact(bodies[0].Tag, Tag.Null, corner, new double[3,3], lengths);
        for (int i = 0; i < 3; i++)
            Require(Math.Abs(corner[i]) < 0.001 && Math.Abs(lengths[i]-v[i]) < 0.001);
        double[] settings = new double[11], mass = new double[47];
        settings[0] = 0.99999;
        model.AskMassProps3d(new Tag[] { bodies[0].Tag }, 1, 1, 3, 1.0, 1, settings, mass, new double[13]);
        double actual = mass[1]*1000;
        double expected = (v[0]*v[1]-1.5*Math.PI*v[5]*v[5])*v[2];
        Require(actual > 0 && Math.Abs(actual-expected) <= Math.Max(expected*1e-6, Math.Min(0.001, expected*1e-4)));
        return actual;
    }

    static double[] Parse(string[] dims)
    {
        Require(dims.Length == Names.Length);
        double[] v = new double[dims.Length];
        for (int i = 0; i < dims.Length; i++)
        {
            v[i] = Double.Parse(dims[i], NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture);
            Require(v[i] >= 0.1 && v[i] <= 100000);
        }
        Require(v[0]/2-v[3]-v[5]/2 >= 0.1 && v[4]-v[5]/2 >= 0.1 &&
                v[3]-v[5] >= 0.1 && v[1]-2*v[4]-v[5] >= 0.1);
        return v;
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
        bool nodes = shape == "native_nodes";
        Require(nodes || shape == "native_pattern");
        string file = Path.Combine(folder, edit ? "editing.prt" : "model.prt");
        string proof = Path.Combine(folder, "csharp.json");
        Require(!File.Exists(Path.Combine(folder, "model.prt")) && !File.Exists(proof));
        string digest = Read("NXAK_REQUEST_DIGEST");
        Require(digest.Length == 64 && digest.Trim("0123456789abcdef".ToCharArray()).Length == 0);
        string[] dims = Read("NXAK_BOX_MM").Split(',');
        double[] v = Parse(dims);
        Session session = Session.GetSession();
        Require(session.Parts.Work == null && session.Parts.Display == null);
        Part part;
        string rows, source = "", edited = "";
        if (edit)
        {
            // Python supplies only an exclusive copy in this fresh job. Never open the source.
            source = Digest(file);
            Require(source == Read("NXAK_EDIT_SHA"));
            double[] original = Parse(Read("NXAK_BASE_MM").Split(','));
            part = Open(session, file);
            Verify(part, nodes, original, out rows);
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
            Verify(part, nodes, v, out rows);
            session.DeleteUndoMark(change, null);
        }
        else
        {
            part = session.Parts.NewDisplay(file, Part.Units.Millimeters);
            CheckPart(session, part, file);
            Build(part, nodes, dims, v[1]);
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
        Verify(reopened, nodes, v, out rows);
        // Exercise the real feature dependencies in memory, never save the probe.
        Session.UndoMarkId mark = session.SetUndoMark(Session.MarkVisibility.Invisible, "NXAK verify");
        try
        {
            double[] changed = (double[])v.Clone();
            // Move side holes with pitch and the reflected row with the plate width.
            changed[0] += 2;
            changed[1] += 1;
            changed[3] += 0.5;
            foreach (int index in new int[] { 0, 1, 3 })
            {
                Expression expr = reopened.Expressions.FindObject("nxak_" + Names[index]);
                reopened.Expressions.Edit(expr, changed[index].ToString("0.############", CultureInfo.InvariantCulture));
            }
            Require(session.UpdateManager.DoUpdate(mark) == 0);
            Verify(reopened, nodes, changed, out rows);
        }
        finally
        {
            session.UndoToMark(mark, null);
            session.DeleteUndoMark(mark, null);
        }
        CheckPart(session, reopened, file);
        double volume = Verify(reopened, nodes, v, out rows);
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
                         hashes + "\"shape\":\"" + shape + "\",\"holes_verified\":6," +
                         (nodes ? "\"mirror_verified\":true,\"pattern_verified\":true," : "") +
                         "\"volume_mm3\":" + Number(volume) + ",\"expressions\":{" + rows + "}}");
        }
    }
}
