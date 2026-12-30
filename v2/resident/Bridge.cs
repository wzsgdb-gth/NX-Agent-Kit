// Standalone .NET Framework transport. No NXOpen calls from the socket thread.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

namespace Nxak.Resident
{
    public sealed class Bridge : IDisposable
    {
        private readonly int owner = Thread.CurrentThread.ManagedThreadId;
        private readonly TcpListener listener = new TcpListener(IPAddress.Loopback, 0);
        private readonly byte[] key = RandomBytes();
        private readonly object gate = new object();
        private readonly Stopwatch grant = Stopwatch.StartNew();
        private readonly HashSet<string> seen = new HashSet<string>();
        private readonly Timer expiry;
        private volatile bool closed;
        private Pending pending;
        private readonly string file;
        public readonly string Profile;
        public bool Closed { get { return closed; } }

        private sealed class Pending
        {
            internal string Method;
            internal readonly Stopwatch Age = Stopwatch.StartNew();
            internal readonly TaskCompletionSource<string> Answer = new TaskCompletionSource<string>();
        }

#if NXAK_SHAFT_PREVIEW
        // Only the automatic builder embeds this immutable recipe identifier.
        private static readonly string PreviewKey = ReadPreviewKey();
        private static string ReadPreviewKey()
        {
            using (Stream input = typeof(Bridge).Assembly.GetManifestResourceStream("nxak.preview.key"))
            {
                if (input == null || input.Length != 64) return null;
                using (var reader = new StreamReader(input, Encoding.ASCII))
                {
                    string value = reader.ReadToEnd();
                    return Regex.IsMatch(value, @"\A[a-f0-9]{64}\z") ? value : null;
                }
            }
        }
#endif

        private static byte[] RandomBytes()
        {
            byte[] data = new byte[32];
            using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(data);
            return data;
        }

        private static string Hex(byte[] data)
        {
            return BitConverter.ToString(data).Replace("-", "").ToLowerInvariant();
        }

        public Bridge(string home, string root)
        {
            if (String.IsNullOrWhiteSpace(root) || !Path.IsPathRooted(root))
                throw new InvalidOperationException("Missing NX installation");
            string normalized = Path.GetFullPath(root).TrimEnd('\\', '/').ToLowerInvariant();
            string installation;
            using (var sha = SHA256.Create())
                installation = Hex(sha.ComputeHash(Encoding.UTF8.GetBytes(normalized))).Substring(0, 16);
            using (var sha = SHA256.Create())
                Profile = "res" + Hex(sha.ComputeHash(key)).Substring(0, 24);
            string directory = Path.Combine(home, ".nxak-v2");
            if ((Directory.CreateDirectory(directory).Attributes & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Redirected state directory");
            file = Path.Combine(directory, "live-" + Profile + ".json");
            bool created = false;
            try
            {
                listener.Start(3);
                int port = ((IPEndPoint)listener.LocalEndpoint).Port;
                string record = "{\"protocol\":2,\"pid\":" + Process.GetCurrentProcess().Id
                    + ",\"port\":" + port + ",\"secret\":\"" + Hex(key)
                    + "\",\"installation_id\":\"" + installation + "\"}";
                var acl = new FileSecurity();
                acl.SetAccessRuleProtection(true, false);
                using (var user = WindowsIdentity.GetCurrent())
                    acl.AddAccessRule(new FileSystemAccessRule(user.User,
                        FileSystemRights.FullControl, AccessControlType.Allow));
                using (var stream = new FileStream(file, FileMode.CreateNew, FileSystemRights.Write,
                    FileShare.None, 4096, FileOptions.None, acl))
                {
                    created = true;
                    byte[] raw = Encoding.UTF8.GetBytes(record);
                    stream.Write(raw, 0, raw.Length);
                }
                expiry = new Timer(delegate(object unused) { Dispose(); }, null, 900000, Timeout.Infinite);
                new Thread(Listen) { IsBackground = true }.Start();
            }
            catch
            {
                if (expiry != null) expiry.Dispose();
                listener.Stop();
                if (created) File.Delete(file);
                throw;
            }
        }

        // Called only by the NX UI timer. A busy UI drops stale reads.
        public void Tick(Func<string, string> inspect)
        {
            if (Thread.CurrentThread.ManagedThreadId != owner)
                throw new InvalidOperationException("Not the owner thread");
            if (grant.Elapsed.TotalMinutes >= 15) { Dispose(); return; }
            Pending item;
            lock (gate) { item = pending; pending = null; }
            if (closed || item == null || item.Age.ElapsedMilliseconds >= 1500) return;
            try { item.Answer.TrySetResult(inspect(item.Method)); }
            catch (Exception) { item.Answer.TrySetResult(null); }
        }

        private string Dispatch(string method)
        {
            if (method != "nx_status" && method != "nx_part_info") return null;
            var item = new Pending { Method = method };
            lock (gate)
            {
                if (closed || pending != null) return null;
                pending = item;
            }
            try
            {
                return item.Answer.Task.Wait(1500) && !closed ? item.Answer.Task.Result : null;
            }
            finally { lock (gate) { if (pending == item) pending = null; } }
        }

        private void Listen()
        {
            try
            {
                while (!closed)
                {
                    try
                    {
                        using (var client = listener.AcceptTcpClient())
                        {
                            client.SendTimeout = 1000;
                            client.NoDelay = true;
                            if (grant.Elapsed.TotalMinutes >= 15) return;
                            Serve(client.GetStream());
                        }
                    }
                    catch (IOException) { }
                    catch (SocketException) { if (!closed) Thread.Sleep(50); }
                    catch (ObjectDisposedException) { return; }
                    catch (InvalidOperationException) { return; }
                }
            }
            finally { Dispose(); }
        }

        private static byte[] Take(NetworkStream stream, int size, Stopwatch clock)
        {
            var bytes = new byte[size];
            int offset = 0;
            while (offset < size)
            {
                int left = 1200 - (int)clock.ElapsedMilliseconds;
                if (left <= 0) throw new IOException("Timeout");
                stream.ReadTimeout = left;
                int n = stream.Read(bytes, offset, size - offset);
                if (n == 0) throw new EndOfStreamException();
                offset += n;
            }
            return bytes;
        }

        private byte[] Mac(string label, byte[] nonce, string id, byte[] raw)
        {
            using (var buffer = new MemoryStream())
            using (var hmac = new HMACSHA256(key))
            {
                foreach (byte[] b in new[] { Encoding.ASCII.GetBytes(label), nonce,
                    Encoding.ASCII.GetBytes(id), raw })
                    buffer.Write(b, 0, b.Length);
                return hmac.ComputeHash(buffer.ToArray());
            }
        }

        private void Serve(NetworkStream stream)
        {
            byte[] nonce = RandomBytes();
            stream.Write(nonce, 0, nonce.Length);
            var clock = Stopwatch.StartNew();
            int length = IPAddress.NetworkToHostOrder(BitConverter.ToInt32(Take(stream, 4, clock), 0));
            if (length < 1 || length > 256) return;
            byte[] stamp = Take(stream, 32, clock);
            byte[] raw = Take(stream, length, clock);
            byte[] expected = Mac("query", nonce, "", raw);
            int mismatch = 0;
            for (int i = 0; i < 32; i++) mismatch |= expected[i] ^ stamp[i];
            if (mismatch != 0 || closed) return;
            // Only the canonical compact JSON emitted by channel.query is accepted.
            Match input = Regex.Match(Encoding.ASCII.GetString(raw),
                @"\A\{""id"":""([a-f0-9]{32})"",""method"":""([a-z_]{1,64})""\}\z");
            if (!input.Success) return;
            string id = input.Groups[1].Value, method = input.Groups[2].Value;
            if (closed || grant.Elapsed.TotalMinutes >= 15) return;
            // One authenticated request ID can be dispatched only once per grant.
            // The socket loop is serial. Keep a bounded set until this grant ends.
            if (seen.Count >= 16384) { Dispose(); return; }
            if (!seen.Add(id)) return;
            bool release = method == "nx_release";
            string result = release ? "{\"release_requested\":true,\"model_modified\":false}" : Dispatch(method);
            string reply = "{\"profile\":\"" + Profile + "\",\"id\":\"" + id + "\"," + (result == null
                ? "\"error\":\"UnavailableOrDenied\"" : "\"result\":" + result) + "}";
#if NXAK_SHAFT_PREVIEW
            if (method == "nx_status" && PreviewKey != null)
                reply = "{\"preview_key\":\"" + PreviewKey + "\"," + reply.Substring(1);
#endif
            byte[] body = Encoding.UTF8.GetBytes(reply);
            byte[] signature = Mac("reply", nonce, id, body);
            byte[] header = BitConverter.GetBytes(IPAddress.HostToNetworkOrder(body.Length));
            try
            {
                stream.Write(header, 0, header.Length);
                stream.Write(signature, 0, signature.Length);
                stream.Write(body, 0, body.Length);
            }
            finally { if (release) Dispose(); }
        }

        public void Dispose()
        {
            lock (gate)
            {
                if (closed) return;
                closed = true;
                if (pending != null) pending.Answer.TrySetResult(null);
                pending = null;
                if (expiry != null) expiry.Dispose();
                listener.Stop();
                try { File.Delete(file); }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
            }
        }
    }
}
