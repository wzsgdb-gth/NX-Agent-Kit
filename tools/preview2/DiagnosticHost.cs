// Test process only. No foreground session, model files, or production state.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Threading;
using NXOpen;
using Nxak.Resident;

class DiagnosticHost {
    static int Main(string[] args) {
        AppDomain.CurrentDomain.AssemblyResolve += (obj, a) => {
            var name = new AssemblyName(a.Name).Name;
            if (!name.StartsWith("NXOpen")) return null;
            var path = Path.Combine(Environment.GetEnvironmentVariable("UGII_BASE_DIR"),
                                    "NXBIN", "managed", name + ".dll");
            return File.Exists(path) ? Assembly.LoadFrom(path) : null;
        };
        try { Run(args[0]); return 0; }
        catch (Exception e) { Console.Error.WriteLine(e.GetType().Name); return 1; }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static void Run(string unit) {
        if (unit != "mm" && unit != "in") throw new ArgumentException();
        var session = Session.GetSession();
        if (session.Parts.Work != null) throw new InvalidOperationException();
        var inspect = typeof(NxakReadOnly).GetMethod("Inspect", BindingFlags.Static|BindingFlags.NonPublic);
        var home = Environment.CurrentDirectory;
        var root = Environment.GetEnvironmentVariable("UGII_BASE_DIR");
        using (var bridge = new Bridge(home, root)) {
            var clock = Stopwatch.StartNew();
            File.WriteAllText("ready", "");
            while (!bridge.Closed && clock.Elapsed.TotalSeconds < 40) {
                if (File.Exists("done")) return;
                if (File.Exists("create") && session.Parts.Work == null) {
                    session.Parts.NewDisplay(Path.Combine(home, Guid.NewGuid().ToString("N") + ".prt"),
                        unit == "mm" ? Part.Units.Millimeters : Part.Units.Inches);
                    File.WriteAllText("created", "");
                }
                if (File.Exists("blocks") && !File.Exists("built")) {
                    var uf = NXOpen.UF.UFSession.GetUFSession().Modl;
                    NXOpen.Tag feature;
                    foreach (double offset in new double[]{-1.0, 2.0}) {
                        uf.CreateBlock1(NXOpen.UF.FeatureSigns.Nullsign,
                            new double[]{offset, -2.0, 1.0}, new string[]{"1","2","3"}, out feature);
                    }
                    File.WriteAllText("built", "");
                }
                bridge.Tick(method => (string)inspect.Invoke(null, new object[]{method}));
                Thread.Sleep(10);
            }
            throw new TimeoutException();
        }
    }
}
