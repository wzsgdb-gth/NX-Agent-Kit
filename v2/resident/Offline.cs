// Test fixture for Windows CI, never included in the NX DLL.
using System;
using System.Diagnostics;
using System.Threading;

namespace Nxak.Resident
{
    public static class Offline
    {
        public static int Main(string[] args)
        {
            int mainThread = Thread.CurrentThread.ManagedThreadId;
            using (var bridge = new Bridge(args[0], args[1]))
            {
                Console.WriteLine(bridge.Profile);
                var deadline = Stopwatch.StartNew();
                while (!bridge.Closed && deadline.Elapsed.TotalSeconds < 15)
                {
                    bridge.Tick(delegate(string method)
                    {
                        if (Thread.CurrentThread.ManagedThreadId != mainThread)
                            throw new InvalidOperationException();
                        return method == "nx_status"
                            ? "{\"connected\":true,\"work_part\":true,\"work_part_tag\":\"42\",\"session_pid\":"
                                + Process.GetCurrentProcess().Id + "}" : "{\"body_count\":7}";
                    });
                    Thread.Sleep(10);
                }
                return bridge.Closed ? 0 : 1;
            }
        }
    }
}
