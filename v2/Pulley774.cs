// Fixed background Journal. No scripts, part names or commands from the caller.
using System;
using System.Globalization;
using System.IO;
using NXOpen;
using NXOpen.UF;

public class Pulley774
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

    // Same section coordinates as the Python recipe: axial position and radius.
    // The keyed family turns about X at the origin; a plain pulley starts at Z=0.
    static double Turn(Part part, UFModl model, bool keyed, double[] v,
                       double width, double span, double outer, double bore)
    {
        int count = (int)v[2];
        double pitch = keyed ? 19 : v[5], depth = keyed ? 12 : v[4];
        double slope = Math.Tan(v[3]*Math.PI/360);
        double foot = keyed ? 7-8.5*slope : pitch/10;
        double mouth = foot + depth*slope;
        double low = keyed ? -width/2 : 0, high = low + width;
        double root = outer-depth;
        if (keyed)
        {
            double hub = v[4]/2, half = v[6]/2, height = v[7];
            Require(v[3] >= 20 && v[3] <= 50 && outer <= 5000 && span <= 5000);
            Require(span == width || span-width >= 0.1);
            Require(hub < root-0.1 && bore > 1.1 && half < bore && height > 1.01);
            Require(half*half + Math.Pow(bore-1+height,2) < Math.Pow(hub-0.1,2) && hub > 0.1);
            Require(half*half + Math.Pow(bore-1,2) < Math.Pow(bore-0.01,2));
        }
        else
        {
            Require(width <= 100000 && root-bore >= 0.01 && v[3] >= 5 && v[3] <= 150);
            Require(Math.Min(pitch*0.4-depth*slope, depth*slope) >= 0.01);
        }
        int n = 4*count + (span > width ? 8 : 4), k = 0;
        double[,] section = new double[n,2];
        section[k,0] = low; section[k++,1] = outer;
        for (int i = 0; i < count; i++)
        {
            double c = low + (keyed ? 12.5 : v[6]+pitch/2) + i*pitch;
            section[k,0] = c-mouth; section[k++,1] = outer;
            section[k,0] = c-foot; section[k++,1] = root;
            section[k,0] = c+foot; section[k++,1] = root;
            section[k,0] = c+mouth; section[k++,1] = outer;
        }
        section[k,0] = high; section[k++,1] = outer;
        if (span > width)
        {
            section[k,0] = high; section[k++,1] = v[4]/2;
            section[k,0] = span/2; section[k++,1] = v[4]/2;
        }
        section[k,0] = keyed ? span/2 : high; section[k++,1] = bore;
        section[k,0] = keyed ? -span/2 : low; section[k++,1] = bore;
        if (span > width)
        {
            section[k,0] = -span/2; section[k++,1] = v[4]/2;
            section[k,0] = low; section[k++,1] = v[4]/2;
        }
        Require(k == n);
        Point3d[] points = new Point3d[n];
        for (int i = 0; i < n; i++)
            points[i] = keyed ? new Point3d(section[i,0],section[i,1],0)
                              : new Point3d(section[i,1],0,section[i,0]);
        Tag[] lines = new Tag[n], features;
        for (int i = 0; i < n; i++)
        {
            Line line = part.Curves.CreateLine(points[i], points[(i+1)%n]);
            line.Blank();
            lines[i] = line.Tag;
        }
        double[] axis = keyed ? new double[] {1,0,0} : new double[] {0,0,1};
        model.CreateRevolved(lines, new string[] {"0","360"}, new double[3], axis,
                             FeatureSigns.Nullsign, out features);
        Require(features.Length == 1);
        // Check the stock by subtracting the radial groove sections analytically.
        double groove = 2*foot*(outer*outer-root*root) +
                        2*(mouth-foot)*depth*(2*outer+root)/3;
        double expected = Math.PI*(width*(outer*outer-bore*bore)-count*groove);
        if (span > width) expected += Math.PI*(span-width)*(v[4]*v[4]/4-bore*bore);
        Require(Same(Mass(model, OnlySolid(part).Tag)[1],expected));
        return expected;
    }

    static double KeyAndDrill(Part part, UFModl model, double[] v, int holes,
                              double width, double span, double bore, double expected)
    {
        Tag block, tool, target = OnlySolid(part).Tag;
        int count;
        Tag[] results;
        double half = v[6]/2;
        model.CreateBlock1(FeatureSigns.Nullsign, new double[] {-span/2-1,-half,bore-1},
                           new string[] { Num(span+2),Num(v[6]),Num(v[7]) },out block);
        model.AskFeatBody(block, out tool);
        Require(part.Bodies.ToArray().Length == 2 && target != tool);
        model.SubtractBodies(target,tool,out count,out results);
        double arc = half*Math.Sqrt(bore*bore-half*half) + bore*bore*Math.Asin(half/bore);
        expected -= span*(v[6]*(bore-1+v[7])-arc);
        double[] before = Mass(model,OnlySolid(part).Tag);
        Require(Same(before[1],expected));
        for (int i = 0; i < holes; i++)
        {
            double a = 2*Math.PI*i/holes, d = v[10];
            Tag cut;
            model.CreateCylinder(FeatureSigns.Negative,OnlySolid(part).Tag,
                new double[] {-width/2-1,v[9]*Math.Cos(a),v[9]*Math.Sin(a)},Num(width+2),Num(d),
                new double[] {1,0,0},out cut);
            double[] after = Mass(model,OnlySolid(part).Tag);
            double removed = Math.PI*d*d*width/4;
            Require(Same(before[1]-after[1],removed));
            // When diameter == 2*width the new wall exactly offsets the two removed disks.
            double area = Math.PI*d*(width-d/2);
            Require(Math.Abs(after[0]-before[0]-area) <= 1e-6*Math.Max(1,Math.Abs(area)));
            expected -= removed;
            before = after;
        }
        return expected;
    }

    static void Verify(UFModl model, Body body, bool keyed, double[] v, int holes,
                       double width, double span, double outer, double bore)
    {
        double[] corner = new double[3], sizes = new double[3];
        model.AskBoundingBoxExact(body.Tag, Tag.Null, corner, new double[3,3], sizes);
        int axis = keyed ? 0 : 2;
        for (int i=0; i<3; i++)
        {
            double size = i == axis ? span : 2*outer;
            double low = i == axis && !keyed ? 0 : -size/2;
            Require(Math.Abs(corner[i]-low) < 0.001 && Math.Abs(sizes[i]-size) < 0.001);
        }
        int grooves = 0, offAxis = 0, left = 0, right = 0, top = 0;
        foreach (Face face in body.GetFaces())
        {
            int kind, sense;
            double radius, unused;
            double[] point = new double[3], dir = new double[3];
            model.AskFaceData(face.Tag, out kind, point, dir, new double[6], out radius, out unused, out sense);
            if (kind == 17) grooves++;
            if (!keyed) continue;
            if (kind == 16 && Math.Abs(point[1])+Math.Abs(point[2]) > 0.001) offAxis++;
            if (kind == 22 && Math.Abs(dir[1]) > 0.99999)
            {
                if (Math.Abs(point[1]-v[6]/2) < 0.001) right++;
                else if (Math.Abs(point[1]+v[6]/2) < 0.001) left++;
                else Require(false);
            }
            if (kind == 22 && Math.Abs(dir[2]) > 0.99999)
            {
                Require(Math.Abs(point[2]-(bore-1+v[7])) < 0.001);
                top++;
            }
        }
        Require(grooves == 2*v[2] && offAxis == holes);
        if (keyed) Require(left == 1 && right == 1 && top == 1);
        CheckCylinder(model,body,axis,new double[] {keyed ? -span/2 : 0,0,0},2*bore,span);
        for (int i=0; i<holes; i++)
        {
            double a = 2*Math.PI*i/holes;
            CheckCylinder(model,body,0,new double[] {-width/2,v[9]*Math.Cos(a),v[9]*Math.Sin(a)},v[10],width);
        }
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
        bool keyed = shape == "keyed_pulley";
        Require(keyed || shape == "vpulley");
        string file = Path.Combine(folder, "model.prt");
        string proof = Path.Combine(folder, "csharp.json");
        Require(!File.Exists(file) && !File.Exists(proof));
        string digest = Read("NXAK_REQUEST_DIGEST");
        Require(digest.Length == 64 && digest.Trim("0123456789abcdef".ToCharArray()).Length == 0);
        string[] dims = Read("NXAK_BOX_MM").Split(',');
        Require(keyed ? dims.Length == 8 || dims.Length == 11 : dims.Length == 7);
        double[] v = new double[dims.Length];
        for (int i = 0; i < dims.Length; i++)
        {
            v[i] = Double.Parse(dims[i],NumberStyles.AllowDecimalPoint,CultureInfo.InvariantCulture);
            Require(v[i] >= 0.01 && v[i] <= 100000);
        }
        Require(v[2] == (int)v[2] && v[2] >= 1 && v[2] <= 16);
        double outer = v[0]/2 + (keyed ? 3.5 : 0), bore = v[1]/2;
        double width = keyed ? 25+19*(v[2]-1) : 2*v[6]+v[2]*v[5];
        double span = keyed ? v[5] : width;
        int holes = 0;
        if (v.Length == 11)
        {
            holes = (int)v[8];
            Require(holes == v[8] && holes >= 2 && holes <= 32);
            Require(v[9]-v[10]/2 > v[4]/2+0.1 && v[9]+v[10]/2 < v[0]/2-8.5-0.1);
            Require(2*v[9]*Math.Sin(Math.PI/holes) > v[10]+0.1);
        }
        Session session = Session.GetSession();
        Require(session.Parts.Work == null && session.Parts.Display == null);
        Part part = session.Parts.NewDisplay(file, Part.Units.Millimeters);
        CheckPart(session, part, file);
        UFModl model = UFSession.GetUFSession().Modl;
        double expected = Turn(part,model,keyed,v,width,span,outer,bore);
        if (keyed) expected = KeyAndDrill(part,model,v,holes,width,span,bore,expected);
        CheckPart(session,part,file);
        PartSaveStatus save = part.Save(BasePart.SaveComponents.False, BasePart.CloseAfterSave.True);
        try { Require(save.NumberUnsavedParts == 0); }
        finally { save.Dispose(); }
        Require(session.Parts.Work == null && session.Parts.Display == null && File.Exists(file));
        PartLoadStatus status;
        Part reopened = session.Parts.OpenDisplay(file, out status);
        try { Require(status.NumberUnloadedParts == 0); }
        finally { status.Dispose(); }
        CheckPart(session, reopened, file);
        Body body = OnlySolid(reopened);
        Verify(model,body,keyed,v,holes,width,span,outer,bore);
        double[] mass = Mass(model,body.Tag);
        Require(Same(mass[1],expected));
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
