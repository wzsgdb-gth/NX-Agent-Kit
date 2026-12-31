using System;
using System.Windows.Forms;
using System.IO;
using NXOpen;
using Nxak.Resident;

public class NxakReadOnly
{
    private static Bridge bridge;
    private static Timer timer;
    private static bool inspecting;

    public static int GetUnloadOption(string ignored)
    {
        return (int)Session.LibraryUnloadOption.AtTermination;
    }

    public static void Main(string[] args)
    {
        if (bridge != null && !bridge.Closed) { Stop(); return; }
        Stop();
#if NXAK_NXBIN || NXAK_UGII
#if NXAK_UGII
        const string directory = "UGII";
#else
        const string directory = "NXBIN";
#endif
        var root = Environment.GetEnvironmentVariable("UGII_BASE_DIR");
        var bin = System.Diagnostics.Process.GetCurrentProcess().MainModule.FileName;
        if (String.IsNullOrEmpty(root) || !Path.IsPathRooted(root) ||
            !String.Equals(Path.GetFullPath(Path.Combine(root, directory, "ugraf.exe")), bin,
                StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("NX root mismatch");
#endif
#if NXAK_MEASURE
        const string permission = "Allow local NXAK read-only status, units, part counts and solid bounding box measurements for 15 minutes?";
#else
        const string permission = "Allow local NXAK read-only status, units and part counts for 15 minutes?";
#endif
        if (MessageBox.Show(permission,
            "NXAK", MessageBoxButtons.YesNo, MessageBoxIcon.Question,
            MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
        try
        {
            bridge = new Bridge(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                Environment.GetEnvironmentVariable("UGII_BASE_DIR"));
            timer = new Timer { Interval = 100 };
            timer.Tick += Poll;
            timer.Start();
            var listing = Session.GetSession().ListingWindow;
            listing.Open();
            listing.WriteLine("NXAK read-only profile: " + bridge.Profile);
        }
        catch { Stop(); throw; }
    }

    private static void Poll(object sender, EventArgs args)
    {
        if (inspecting || bridge == null) return;
        inspecting = true;
        try
        {
            bridge.Tick(Inspect);
            if (bridge != null && bridge.Closed) Stop();
        }
        catch { Stop(); }
        finally { inspecting = false; }
    }

    private static string Inspect(string method)
    {
        Part part = Session.GetSession().Parts.Work;
        if (method == "nx_status")
        {
            string tag = part == null ? "null" : "\"" + Convert.ToUInt64(part.Tag)
                .ToString(System.Globalization.CultureInfo.InvariantCulture) + "\"";
            string unit = "null";
            if (part != null)
            {
                try
                {
                    if (part.PartUnits == BasePart.Units.Millimeters) unit = "\"mm\"";
                    else if (part.PartUnits == BasePart.Units.Inches) unit = "\"in\"";
                }
                catch (NXException) { /* Report unavailable units without guessing. */ }
            }
            int pid = System.Diagnostics.Process.GetCurrentProcess().Id;
            return "{\"connected\":true,\"work_part\":" + (part == null ? "false" : "true")
                + ",\"units\":" + unit + ",\"work_part_tag\":" + tag + ",\"session_pid\":" + pid
#if NXAK_STAMP
                + ",\"bridge_build\":\"" + NxakBuildStamp.Id + "\""
#endif
                + "}";
        }
        if (part == null) return "{\"connected\":true,\"work_part\":false}";
        int bodies = 0, features = 0;
        foreach (var body in part.Bodies) if (++bodies > 10000) throw new InvalidOperationException();
        foreach (var feature in part.Features) if (++features > 10000) throw new InvalidOperationException();
        return "{\"connected\":true,\"work_part\":true,\"body_count\":" + bodies
            + ",\"work_part_tag\":\"" + Convert.ToUInt64(part.Tag).ToString(System.Globalization.CultureInfo.InvariantCulture)
            + "\",\"feature_count\":" + features
#if NXAK_MEASURE
            + Measurement(part, bodies)
#endif
            + "}";
    }

#if NXAK_MEASURE
    // Optional diagnostics: omit the entire measurement on unsupported input,
    // inconsistent geometry or a timeout. Never return a partial bounding box.
    private static string Measurement(Part part, int bodyCount)
    {
        if (bodyCount > 256) return "";
        try
        {
            var timer = System.Diagnostics.Stopwatch.StartNew();
            var parts = Session.GetSession().Parts;
            if (parts.Work != part || parts.Display != part || part.ComponentAssembly.RootComponent != null)
                return "";
            string units;
            if (part.PartUnits == BasePart.Units.Millimeters) units = "mm";
            else if (part.PartUnits == BasePart.Units.Inches) units = "in";
            else return "";

            var modl = NXOpen.UF.UFSession.GetUFSession().Modl;
            var combined = new double[6];
            int seen = 0, solids = 0;
            foreach (Body body in part.Bodies)
            {
                // Budget the optional work below the resident RPC's 1.5s limit.
                if (++seen > bodyCount || timer.ElapsedMilliseconds >= 500) return "";
                if (!body.IsSolidBody) continue;
                var box = new double[6];
                modl.AskBoundingBox(body.Tag, box);
                for (int axis = 0; axis < 3; ++axis)
                {
                    double lo = box[axis], hi = box[axis + 3];
                    if (Double.IsNaN(lo) || Double.IsInfinity(lo)
                        || Double.IsNaN(hi) || Double.IsInfinity(hi) || lo > hi) return "";
                    combined[axis] = solids == 0 ? lo : Math.Min(combined[axis], lo);
                    combined[axis + 3] = solids == 0 ? hi : Math.Max(combined[axis + 3], hi);
                }
                ++solids;
            }
            if (seen != bodyCount || parts.Work != part || parts.Display != part
                || timer.ElapsedMilliseconds >= 500) return "";
            var culture = System.Globalization.CultureInfo.InvariantCulture;
            string bounds = solids == 0 ? "null" : "[" + String.Join(",",
                Array.ConvertAll(combined, value => value.ToString("R", culture))) + "]";
            return ",\"measurement\":{\"units\":\"" + units + "\",\"solid_count\":"
                + solids.ToString(culture) + ",\"bounds\":" + bounds + "}";
        }
        catch (Exception) { return ""; }
    }

#endif
    private static void Stop()
    {
        if (timer != null) { timer.Stop(); timer.Dispose(); timer = null; }
        if (bridge != null) { bridge.Dispose(); bridge = null; }
    }

    public static void UnloadLibrary(string ignored) { Stop(); }
}
