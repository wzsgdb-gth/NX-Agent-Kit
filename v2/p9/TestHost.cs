using System;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Threading;
using Nxak.P9;

// Standalone acceptance process only. No existing NX session or loaded user part.
class TestHost {
    // The standalone process alone can pause at a deterministic checkpoint.
    // The plugin DLL never contains this test hook.
    sealed class Checkpoint : IModel {
        readonly NxModel inner;
        readonly string action;
        public Writer Owner;
        public NxModel Other;
        public Checkpoint(NxModel model,string name){inner=model; action=name;}
        public string Tag { get{return inner.Tag;} }
        public bool Selected { get{return inner.Selected;} }
        public int Count { get{return inner.Count;} }
        public int Features { get{return inner.Features;} }
        public bool CanUndo { get{return inner.CanUndo;} }
        public string Snapshot(){return inner.Snapshot();}
        public void Begin(){inner.Begin();}
        public void Rollback(){inner.Rollback();}
        public string Add(Step step){
            var row=inner.Add(step);
            if (action=="fail") throw new InvalidOperationException("injected after real NX write");
            if (action=="switch") {
                Other=new NxModel(Path.Combine(Environment.CurrentDirectory,Guid.NewGuid().ToString("N")+".prt"));
                return row;
            }
            if (action=="expiry") {
                // Accelerate the real expiry callback in this isolated process only.
                var flags=BindingFlags.NonPublic|BindingFlags.Instance;
                var bridge=typeof(Writer).GetField("bridge",flags).GetValue(Owner);
                var timer=(Timer)bridge.GetType().GetField("expiry",flags).GetValue(bridge);
                timer.Change(100,Timeout.Infinite);
                for(int i=0;i<300 && !Owner.Closed;i++) Thread.Sleep(10);
                if(!Owner.Closed) throw new TimeoutException();
                return row;
            }
            File.WriteAllText("started",inner.Count.ToString());
            for(int i=0;i<500 && !File.Exists("continue");i++) Thread.Sleep(20);
            if(!File.Exists("continue")) throw new TimeoutException();
            return row;
        }
    }

    public static void Main() {
        AppDomain.CurrentDomain.AssemblyResolve+=(obj,args)=>{
            var name=new AssemblyName(args.Name).Name;
            if(!name.StartsWith("NXOpen")) return null;
            var path=Path.Combine(Environment.GetEnvironmentVariable("UGII_BASE_DIR"),"NXBIN","managed",name+".dll");
            return File.Exists(path)? Assembly.LoadFrom(path):null;
        };
        try { Run(); } catch(Exception ex){Console.Error.WriteLine(ex);Environment.ExitCode=1;}
    }
    [MethodImpl(MethodImplOptions.NoInlining)]
    static void Run(){
        var dir=Environment.CurrentDirectory;
        var m=new NxModel(Path.Combine(dir,Guid.NewGuid().ToString("N")+".prt"));
        string mode=Environment.GetEnvironmentVariable("NXAK_P9_TEST");
        if(mode=="stability") {
            for(int i=0;i<15;i++){
                m.Begin();
                foreach(string spec in new[]{"box 40 30 20","shaft","flange"}) m.Add(Step.Parse(spec));
                var first=m.Snapshot();
                for(int j=0;j<20;j++)
                    if(first!=m.Snapshot()) throw new InvalidOperationException("unstable");
                m.Add(Step.Parse("box 10 10 10"));
                if(first==m.Snapshot()) throw new InvalidOperationException("missed edit");
                m.Rollback();
            }
            Console.WriteLine("stable bodies="+m.Count+" features="+m.Features);
            return;
        }
        IModel target=m;
        if(mode=="fail" || mode=="pause" || mode=="switch" || mode=="expiry") target=new Checkpoint(m,mode);
        using(var w=new Writer(dir,Environment.GetEnvironmentVariable("UGII_BASE_DIR"),target)){
            var checkpoint=target as Checkpoint;
            if(checkpoint!=null) checkpoint.Owner=w;
            File.WriteAllText(Path.Combine(dir,"profile.txt"),w.Profile);
            var start=DateTime.UtcNow;
            while(!w.Closed && (DateTime.UtcNow-start).TotalSeconds<180){ w.Tick(); Thread.Sleep(25); }
            if(mode=="switch") Console.WriteLine("otherSelected="+checkpoint.Other.Selected+
                " otherBodies="+checkpoint.Other.Count+" otherFeatures="+checkpoint.Other.Features);
            Console.WriteLine("closed="+w.Closed+" bodies="+m.Count+" features="+m.Features);
        }
    }
}
