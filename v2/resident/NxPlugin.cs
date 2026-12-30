using System;
using System.Windows.Forms;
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
        if (MessageBox.Show("Allow local NXAK read-only status, units and part counts for 15 minutes?",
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
                + ",\"units\":" + unit + ",\"work_part_tag\":" + tag + ",\"session_pid\":" + pid + "}";
        }
        if (part == null) return "{\"connected\":true,\"work_part\":false}";
        int bodies = 0, features = 0;
        foreach (var body in part.Bodies) if (++bodies > 10000) throw new InvalidOperationException();
        foreach (var feature in part.Features) if (++features > 10000) throw new InvalidOperationException();
        return "{\"connected\":true,\"work_part\":true,\"body_count\":" + bodies
            + ",\"work_part_tag\":\"" + Convert.ToUInt64(part.Tag).ToString(System.Globalization.CultureInfo.InvariantCulture)
            + "\",\"feature_count\":" + features + "}";
    }

    private static void Stop()
    {
        if (timer != null) { timer.Stop(); timer.Dispose(); timer = null; }
        if (bridge != null) { bridge.Dispose(); bridge = null; }
    }

    public static void UnloadLibrary(string ignored) { Stop(); }
}
