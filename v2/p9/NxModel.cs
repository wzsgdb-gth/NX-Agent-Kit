using System;
using System.Collections.Generic;
using System.Linq;
using System.Globalization;
using NXOpen;
using NXOpen.UF;

namespace Nxak.P9 {
    public sealed class NxModel : IModel {
        readonly Session s;
        readonly Part p;
        readonly UFModl uf;
        readonly string path;
        Session.UndoMarkId mark;
        public NxModel(string target) {
            path=target;
            s=Session.GetSession();
            uf=UFSession.GetUFSession().Modl;
            p=s.Parts.NewDisplay(target,Part.Units.Millimeters);
        }
        public string Tag { get { return p.Tag.ToString(); } }
        public bool Selected { get {
            return s.Parts.Work==p && s.Parts.Display==p && p.PartUnits==BasePart.Units.Millimeters
                && String.Equals(path,p.FullPath,StringComparison.OrdinalIgnoreCase);
        } }
        Body[] Bodies() { return p.Bodies.ToArray(); }
        public int Count { get { return Bodies().Length; } }
        public int Features { get { return p.Features.ToArray().Length; } }
        public void Begin() { mark=s.SetUndoMark(Session.MarkVisibility.Visible,"NXAK P9 batch"); }
        public bool CanUndo { get {
            return s.DoesUndoMarkExist(mark,null) && s.GetNewestUndoMark(Session.MarkVisibility.Visible).Equals(mark);
        } }
        public void Rollback() { s.UndoToMark(mark,null); s.DeleteUndoMark(mark,null); }
        static string F(double x) { return x.ToString("R",CultureInfo.InvariantCulture); }
        double[] Measure(Body body) {
            var bounds=new double[6];
            uf.AskBoundingBox(body.Tag,bounds);
            var settings=new double[11]; settings[0]=0.99999;
            var mass=new double[47];
            uf.AskMassProps3d(new[]{body.Tag},1,1,3,1.0,1,settings,mass,new double[13]);
            double[] data=bounds.Concat(new[]{mass[1]*1000.0}).ToArray();
            if (!body.IsSolidBody || data.Any(v=>Double.IsNaN(v)||Double.IsInfinity(v)) || data[6]<=0)
                throw new InvalidOperationException("bad measurement");
            return data;
        }
        public string Snapshot() {
            if (!Selected) throw new InvalidOperationException("wrong part");
            var features=String.Join(",",p.Features.ToArray().Select(f=>f.Tag.ToString()));
            // Repeated NX mass measurements vary in the final bits. Normalize only
            // snapshot volume, retaining exact bounds, tags and raw receipt values.
            return features+"|"+String.Join(";",Bodies().Select(b=>{
                var values=Measure(b);
                values[6]=Math.Round(values[6],7);
                return b.Tag+":"+String.Join(",",values.Select(F));
            }));
        }
        Body Added(Body[] old) {
            Body[] now=Bodies();
            if (now.Length!=old.Length+1 || old.Except(now).Any()) throw new InvalidOperationException("body count");
            return now.Except(old).Single();
        }
        void Cylinder(FeatureSigns sign, NXOpen.Tag target,double[] pos,string height,string diameter,double[] dir) {
            NXOpen.Tag feature;
            uf.CreateCylinder(sign,target,pos,height,diameter,dir,out feature);
        }
        public string Add(Step step) {
            var old=Bodies();
            double x=120.0*old.Length;
            double[] origin={x,0,0}, along={1,0,0}, up={0,0,1};
            double[] expected;
            if(step.Shape=="box") {
                NXOpen.Tag feature;
                uf.CreateBlock1(FeatureSigns.Nullsign,origin,new[]{F(step.L),F(step.W),F(step.H)},out feature);
                expected=new[]{x,0,0,x+step.L,step.W,step.H,step.L*step.W*step.H};
            } else if(step.Shape=="shaft") {
                Cylinder(FeatureSigns.Nullsign,NXOpen.Tag.Null,origin,"10","20",along);
                Cylinder(FeatureSigns.Positive,Added(old).Tag,new[]{x+10,0,0},"20","12",along);
                expected=new[]{x,-10,-10,x+30,10,10,1720*Math.PI};
            } else if(step.Shape=="flange") {
                Cylinder(FeatureSigns.Nullsign,NXOpen.Tag.Null,origin,"10","80",up);
                foreach(var offset in new[]{new[]{0,0},new[]{30,0},new[]{0,30},new[]{-30,0},new[]{0,-30}}) {
                    Cylinder(FeatureSigns.Negative,Added(old).Tag,new[]{x+offset[0],offset[1],-1.0},"12",
                        offset[0]==0 && offset[1]==0 ? "30":"8",up);
                }
                expected=new[]{x-40,-40,0,x+40,40,10,13110*Math.PI};
            } else throw new InvalidOperationException();
            Body body=Added(old);
            var data=Measure(body);
            for(int i=0;i<7;i++)
                if(Math.Abs(data[i]-expected[i])>(i==6 ? expected[i]*0.001 : 0.001))
                    throw new InvalidOperationException("dimensions");
            if(step.Shape=="flange" && body.GetFaces().Length!=8) throw new InvalidOperationException("flange faces");
            return "{\"shape\":\""+step.Shape+"\",\"tag\":\""+body.Tag+"\",\"bounds_mm\":["+
                String.Join(",",data.Take(6).Select(F))+"],\"volume_mm3\":"+F(data[6])+"}";
        }
    }
}
