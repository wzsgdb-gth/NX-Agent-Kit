using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Collections.Generic;
using System.Globalization;
using System.Text.RegularExpressions;
using System.Diagnostics;
using System.Security.AccessControl;
using System.Security.Principal;
using Nxak.Resident;

#if NXAK_SHAFT_PREVIEW && !NXAK_PREVIEW
#error Shaft previews require NXAK_PREVIEW.
#endif

namespace Nxak.P9 {
    public sealed class Step {
        public string Shape;
        public double L, W, H;
        public static Step Parse(string line) {
            if (line == "shaft" || line == "flange") return new Step { Shape = line };
            var fields = line.Split(' ');
            if (fields.Length != 4 || fields[0] != "box") throw new FormatException();
            return new Step { Shape = "box", L = Length(fields[1]), W = Length(fields[2]), H = Length(fields[3]) };
        }
        static double Length(string text) {
            if (!Regex.IsMatch(text, @"\A[0-9]{1,3}(\.[0-9]{1,3})?\z")) throw new FormatException();
            double value = Double.Parse(text, CultureInfo.InvariantCulture);
            if (value < 1 || value > 100) throw new FormatException();
            return value;
        }
    }

    public interface IModel {
        string Tag { get; }
        bool Selected { get; }
        int Count { get; }
        int Features { get; }
        string Snapshot();
        void Begin();
        string Add(Step step);
        void Rollback();
        bool CanUndo { get; }
    }

    // A single foreground tick owns each bounded transaction. Never run NX on a worker.
    public sealed class Writer : IDisposable {
        readonly Bridge bridge;
        readonly IModel model;
        readonly string folder;
        readonly int owner = System.Threading.Thread.CurrentThread.ManagedThreadId;
        readonly int pid = Process.GetCurrentProcess().Id;
        readonly HashSet<string> used = new HashSet<string>();
        readonly Stopwatch life = Stopwatch.StartNew();
        string expected, previous;
        int sequence, attempts;
        bool locked;
        public string Profile { get { return bridge.Profile; } }
        public bool Closed { get { return bridge.Closed; } }

        public Writer(string home, string root, IModel part) {
            model = part;
            if (!model.Selected || model.Count != 0) throw new InvalidOperationException("Expected new test part");
            expected = model.Snapshot();
            bridge = new Bridge(home, root);
            try {
                folder = Path.Combine(home, ".nxak-v2", "p9-" + Profile);
                var acl = new DirectorySecurity();
                acl.SetAccessRuleProtection(true, false);
                using (var user = WindowsIdentity.GetCurrent())
                    acl.AddAccessRule(new FileSystemAccessRule(user.User, FileSystemRights.FullControl,
                        InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit,
                        PropagationFlags.None, AccessControlType.Allow));
                if (Directory.Exists(folder)) throw new IOException();
                Directory.CreateDirectory(folder, acl);
                CheckFolder();
            } catch { Dispose(); throw; }
        }
        public void Dispose() { bridge.Dispose(); }
        void CheckFolder() {
            if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0 ||
                (File.GetAttributes(Path.GetDirectoryName(folder)) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Redirected P9 folder");
        }
        static string Flag(bool b) { return b ? "true" : "false"; }
        string Inspect(string method) {
            if (!model.Selected) {
                locked=true;
                return "{\"connected\":true,\"work_part\":false,\"session_pid\":" + pid + "}";
            }
            if (method == "nx_part_info")
                return "{\"connected\":true,\"work_part\":true,\"body_count\":" + model.Count +
                    ",\"feature_count\":" + model.Features + "}";
            return "{\"connected\":true,\"work_part\":true,\"session_pid\":" + pid +
                ",\"work_part_tag\":\"" + model.Tag + "\",\"writer\":\"p9-v2\",\"seq\":" + sequence +
#if NXAK_PREVIEW
                ",\"preview_only\":true,\"hole_measurement\":true" +
#if NXAK_SHAFT_PREVIEW
                ",\"shaft_measurement\":true" +
#endif
#endif
                ",\"locked\":" + Flag(locked) + ",\"remaining\":" + (150-attempts) +
                ",\"bodies\":" + model.Count + ",\"undo\":" + Flag(!locked && previous != null && model.CanUndo) + "}";
        }
        public void Tick() {
            if (System.Threading.Thread.CurrentThread.ManagedThreadId != owner) throw new InvalidOperationException();
            bridge.Tick(Inspect);
            if (Closed || locked) return;
            if (!model.Selected) { locked=true; return; }
            CheckFolder();
            string name = Path.Combine(folder, sequence.ToString(CultureInfo.InvariantCulture));
            string source = name + ".reserved";
            if (!File.Exists(source)) return;
            // The publication pointer stays in place. Claim exactly once before
            // any model operation, including when a receipt cannot be written.
            using (var claim = new FileStream(name + ".claimed",FileMode.CreateNew,FileAccess.Write,FileShare.None))
                claim.Flush(true);
            string id = "invalid", result = "{\"state\":\"invalid\"}";
            try {
                var pointer = new FileInfo(source);
                if (pointer.Length != 32 || (pointer.Attributes & FileAttributes.ReparsePoint) != 0)
                    throw new FormatException();
                string key = File.ReadAllText(source, Encoding.ASCII);
                if (!Regex.IsMatch(key, @"\A[a-f0-9]{32}\z")) throw new FormatException();
                var index = new FileInfo(Path.Combine(folder,key+".index"));
                if (index.Length > 3 || (index.Attributes & FileAttributes.ReparsePoint) != 0 ||
                    File.ReadAllText(index.FullName, Encoding.ASCII) != sequence.ToString(CultureInfo.InvariantCulture))
                    throw new FormatException();
                var file = new FileInfo(Path.Combine(folder,key+".payload"));
                if (file.Length > 2048 || (file.Attributes & FileAttributes.ReparsePoint) != 0) throw new FormatException();
                string[] lines = File.ReadAllLines(file.FullName, Encoding.ASCII);
                if (lines.Length < 1 || lines.Length > 13) throw new FormatException();
                string[] h = lines[0].Split(' ');
                if (h.Length != 7 || h[0] != key) throw new FormatException();
                id = h[0];
                if (h[1]!=Profile || h[2]!=pid.ToString() || h[3]!=model.Tag || h[4]!=sequence.ToString()
                    || !used.Add(id)) throw new FormatException();
                double age = (DateTime.UtcNow - new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc)).TotalSeconds
                    - Int64.Parse(h[5], CultureInfo.InvariantCulture);
                if (age < -1 || age > 15) result = "{\"state\":\"expired\"}";
                else {
#if NXAK_PREVIEW
                    if (h[6]!="preview" || lines.Length!=2 ||
                        model.Count!=0 || model.Features!=0) throw new FormatException();
#if NXAK_SHAFT_PREVIEW
                    if (lines[1]!="flange" && lines[1]!="shaft") throw new FormatException();
#else
                    if (lines[1]!="flange") throw new FormatException();
#endif
#endif
                    var steps = lines.Skip(1).Select(Step.Parse).ToArray();
                    if (h[6]=="undo" ? steps.Length!=0 : (steps.Length==0 || (h[6]!="keep" && h[6]!="preview")))
                        throw new FormatException();
                    result = Run(id,h[6],steps);
                }
            } catch (FormatException) {} catch (OverflowException) {}
            catch { locked = true; result = "{\"state\":\"unknown\"}"; }
            string tmp = name + ".tmp";
            using (var stream = new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None)) {
                byte[] bytes = Encoding.ASCII.GetBytes("{\"id\":\"" + id + "\",\"seq\":" + sequence +
                    ",\"outcome\":" + result + "}");
                stream.Write(bytes,0,bytes.Length);
                stream.Flush(true);
            }
            File.Move(tmp,name + ".json");
            if (++sequence >= 256) Dispose();
        }
        bool Stopped(string id) {
            return Closed || life.Elapsed.TotalMinutes >= 15 || File.Exists(Path.Combine(folder,id+".stop"));
        }
        string Run(string id,string mode,Step[] steps) {
            if (Stopped(id) || !model.Selected || attempts+steps.Length>150 || model.Count+steps.Length>32)
                return "{\"state\":\"denied\"}";
            if (model.Snapshot()!=expected) { locked=true; return "{\"state\":\"changed\"}"; }
            if (mode=="undo") {
                if (previous==null || !model.CanUndo || Stopped(id)) return "{\"state\":\"denied\"}";
                return Restore(previous,"undone","[]");
            }
            previous=null;
            model.Begin();
            var rows = new List<string>();
            string reason = "preview";
            try {
                foreach (var step in steps) {
                    if (Stopped(id)) { reason="stopped"; break; }
                    if (!model.Selected) throw new InvalidOperationException();
                    attempts++;
                    rows.Add(model.Add(step));
                }
                if (Stopped(id)) reason="stopped";
                if (!model.Selected) throw new InvalidOperationException();
                if (mode=="keep" && reason!="stopped") {
                    string after = model.Snapshot();
                    if (!Stopped(id)) {
                        string receipt=Result("completed","["+String.Join(",",rows)+"]");
                        previous=expected;
                        expected=after;
                        return receipt;
                    }
                    reason="stopped";
                }
            } catch (Exception ex) { reason="failed_"+ex.GetType().Name; }
            return Restore(expected,reason,"["+String.Join(",",rows)+"]");
        }
        string Restore(string target,string reason,string rows) {
            previous=null;
            try {
                if (!model.Selected) throw new InvalidOperationException();
                model.Rollback();
                if (model.Selected && model.Snapshot()==target) {
                    expected=target;
                    return Result(reason=="undone" ? reason : "rolled_back_"+reason,rows);
                }
            } catch {}
            locked=true;
            return "{\"state\":\"rollback_uncertain\",\"locked\":true,\"manual_review\":true}";
        }
        string Result(string state,string rows) {
            return "{\"state\":\""+state+"\",\"bodies\":"+model.Count+",\"steps\":"+rows+"}";
        }
    }
}
