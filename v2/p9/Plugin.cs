using System;
using System.IO;
using System.Windows.Forms;
using NXOpen;
using Nxak.P9;

public class NxakTestWriter {
    static Writer writer;
    static Timer timer;
    static bool busy;
    public static int GetUnloadOption(string ignored) { return (int)Session.LibraryUnloadOption.AtTermination; }
    public static void Main(string[] args) {
        if (busy) return;
        if (writer!=null && !writer.Closed) { Stop(); return; }
        Stop();
#if NXAK_PREVIEW && NXAK_SHAFT_PREVIEW
        if(MessageBox.Show("Allow local previews for 15 minutes in ONE NEW unsaved metric test part?\n"+
            "One fixed flange or stepped shaft per preview, up to 150 previews.\n"+
            "Measure cylindrical faces, bounds and volume. Automatic rollback. No keep or save.\n"+
            "Do not edit or switch the test part. Reload this DLL to revoke.",
            "NXAK 07.9 Preview",MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
#elif NXAK_PREVIEW
        if(MessageBox.Show("Allow local flange previews for 15 minutes in ONE NEW unsaved metric test part?\n"+
            "One fixed flange per preview, up to 150 previews. Automatic rollback. No keep or save.\n"+
            "Do not edit or switch the test part. Reload this DLL to revoke.",
            "NXAK 03.7 Preview",MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
#else
        if(MessageBox.Show("Allow local NXAK P9 test writes for 15 minutes in ONE NEW unsaved metric part?\n"+
            "Boxes (1-100 mm), fixed shafts and flanges only. Up to 12 steps per plan, 150 total.\n"+
            "May undo the last bridge batch. Do not edit the test part manually. Reload to revoke. No save.",
            "NXAK P9",MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return;
#endif
        try {
            var home=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            string root=Environment.GetEnvironmentVariable("UGII_BASE_DIR");
            string bin=System.Diagnostics.Process.GetCurrentProcess().MainModule.FileName;
#if NXAK_PREVIEW && NXAK_SHAFT_PREVIEW && NXAK_UGII
            const string directory="UGII";
#else
            const string directory="NXBIN";
#endif
            if (!String.Equals(Path.GetFullPath(Path.Combine(root,directory,"ugraf.exe")),bin,StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("NX root mismatch");
            string folder=Path.Combine(home,".nxak-v2");
            if ((Directory.CreateDirectory(folder).Attributes & FileAttributes.ReparsePoint)!=0) throw new IOException();
            var model=new NxModel(Path.Combine(folder,"p9test_"+Guid.NewGuid().ToString("N")+".prt"));
            writer=new Writer(home,root,model);
            timer=new Timer { Interval=100 };
            timer.Tick+=Poll;
            timer.Start();
        } catch { Stop(); throw; }
    }
    static void Poll(object sender, EventArgs args) {
        if (busy || writer==null) return;
        busy=true;
        try { writer.Tick(); if(writer.Closed) Stop(); }
        catch { Stop(); }
        finally { busy=false; }
    }
    static void Stop() {
        if(timer!=null) { timer.Stop(); timer.Dispose(); timer=null; }
        if(writer!=null) { writer.Dispose(); writer=null; }
    }
    public static void UnloadLibrary(string ignored) { Stop(); }
}
