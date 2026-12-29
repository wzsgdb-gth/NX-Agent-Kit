#include "version.h"
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <bcrypt.h>
#include <boost/json.hpp>
#include <chrono>
#include <condition_variable>
#include <cwctype>
#include <map>
#include <memory>
#include <mutex>
#include <queue>
#include <set>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace j = boost::json;
using namespace std;
using Clock = chrono::steady_clock;
using Line = string;
using JObject = j::object;
using Val = j::value;
const Val emptyVal;
const Val &field(const Val &v, const char *key) {
    if (v.is_object()) {
        auto f = v.as_object().if_contains(key);
        if (f)
            return *f;
    }
    return emptyVal;
}
string str(const Val &v) {
    return v.is_string() ? string(v.as_string().data(), v.as_string().size()) : "";
}
string utf(const wstring &s) {
    int n = WideCharToMultiByte(CP_UTF8, 0, s.data(), int(s.size()), nullptr, 0, nullptr, nullptr);
    string t(n, 0);
    WideCharToMultiByte(CP_UTF8, 0, s.data(), int(s.size()), t.data(), n, nullptr, nullptr);
    return t;
}
void closeh(HANDLE &h) {
    if (h && h != INVALID_HANDLE_VALUE)
        CloseHandle(h);
    h = nullptr;
}
bool sendline(HANDLE out, const Line &s) {
    DWORD n = 0;
    size_t k = 0;
    while (k < s.size()) {
        if (!WriteFile(out, s.data() + k, DWORD(min(size_t(65536), s.size() - k)), &n, 0) || !n)
            return false;
        k += n;
    }
    return WriteFile(out, "\n", 1, &n, 0) && n;
}
string readlocal(wstring path) {
    HANDLE f = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_DELETE, 0,
                           OPEN_EXISTING, 0, 0);
    if (f == INVALID_HANDLE_VALUE)
        throw runtime_error("missing data");
    DWORD n = GetFileSize(f, 0), rd = 0;
    if (n > 16 * 1024 * 1024) {
        closeh(f);
        throw runtime_error("oversize");
    }
    string s(n, 0);
    bool ok = ReadFile(f, s.data(), n, &rd, nullptr);
    closeh(f);
    if (!ok || rd != n)
        throw runtime_error("read");
    return s;
}
Val parseJson(const string &s) {
    j::parse_options opt;
    opt.max_depth = 256;
    return j::parse(s, {}, opt);
}
struct Packet {
    int generation;
    bool eof;
    Line line;
};
struct PipeQueue {
    mutex m;
    condition_variable cv;
    queue<Packet> items;
    void put(Packet p) {
        lock_guard<mutex> lk(m);
        items.push(move(p));
        cv.notify_one();
    }
    bool get(Packet &p, Clock::time_point deadline) {
        unique_lock<mutex> lk(m);
        if (deadline == Clock::time_point::max())
            cv.wait(lk, [&] { return !items.empty(); });
        else if (!cv.wait_until(lk, deadline, [&] { return !items.empty(); }))
            return false;
        p = move(items.front());
        items.pop();
        return true;
    }
};
void reader(shared_ptr<PipeQueue> q, HANDLE h, int gen) {
    string pending;
    char b[16384];
    DWORD n;
    while (ReadFile(h, b, sizeof b, &n, 0) && n) {
        size_t start = 0;
        for (size_t i = 0; i < n; i++)
            if (b[i] == '\n') {
                pending.append(b + start, i - start);
                if (!pending.empty() && pending.back() == '\r')
                    pending.pop_back();
                if (!pending.empty())
                    q->put({gen, false, move(pending)});
                pending.clear();
                start = i + 1;
            }
        pending.append(b + start, n - start);
    }
    if (!pending.empty())
        q->put({gen, false, move(pending)});
    if (gen)
        CloseHandle(h);
    q->put({gen, true, {}});
}

// Quote each argument for the Windows CRT. Do not introduce a shell.
wstring quoted(const wstring &arg) {
    wstring out = L"\"";
    size_t count = 0;
    for (wchar_t ch : arg) {
        if (ch == L'\\') {
            ++count;
            continue;
        }
        if (ch == L'"')
            out.append(count + 1, L'\\');
        out.append(count, L'\\');
        count = 0;
        out += ch;
    }
    out.append(count * 2, L'\\');
    return out + L"\"";
}
struct Options {
    wstring exe, cmd, cache;
    vector<wstring> watch;
    set<string> pins, releases;
    chrono::seconds idle{180};
};
Options parseArgs(int argc, wchar_t **argv) {
    Options o;
    int i = 1;
    while (i < argc && wstring(argv[i]) != L"--") {
        wstring k = argv[i++];
        if (i >= argc)
            throw runtime_error("Missing option value. Run --help.");
        wstring a = argv[i++];
        if (a.empty())
            throw runtime_error("Empty option value.");
        if (k == L"--idle") {
            if (a.size() > 8 || a.find_first_not_of(L"0123456789") != wstring::npos)
                throw runtime_error("Expected --idle 0..99999999 seconds.");
            o.idle = chrono::seconds(stoi(a));
        } else if (k == L"--catalog") {
            const wstring suffix = L".enggate.json";
            if (a.size() <= suffix.size() || a.substr(a.size() - suffix.size()) != suffix)
                throw runtime_error("Use a dedicated *.enggate.json file.");
            o.cache = a;
        } else if (k == L"--watch")
            o.watch.push_back(a);
        else if (k == L"--pin")
            o.pins.insert(utf(a));
        else if (k == L"--release")
            o.releases.insert(utf(a));
        else
            throw runtime_error("Unknown option. Run --help.");
    }
    if (!o.releases.empty() && o.pins.empty())
        throw runtime_error("--release requires --pin.");
    for (auto &n : o.pins)
        if (o.releases.count(n))
            throw runtime_error("Pin and release tools must be distinct.");
    if (++i >= argc || !argv[i][0])
        throw runtime_error("Expected -- program.exe [args].");
    wchar_t buf[32768];
    DWORD n = SearchPathW(nullptr, argv[i], L".exe", 32768, buf, nullptr);
    if (!n || n >= 32768 || n < 4 || _wcsicmp(buf + n - 4, L".exe"))
        throw runtime_error("Backend .exe not found. Specify its full path.");
    o.exe = buf;
    o.cmd = quoted(o.exe);
    for (++i; i < argc; i++)
        o.cmd += L" " + quoted(argv[i]);
    o.watch.push_back(o.exe);
    return o;
}

string fingerprint(const Options &o, const Val &params) {
    // Do not put process arguments, filesystem paths or client capabilities in the catalog.
    wchar_t cwd[32768];
    DWORD n = GetCurrentDirectoryW(32768, cwd);
    if (!n || n >= 32768)
        throw runtime_error("Working directory unavailable.");
    string input = utf(cwd) + '\0' + utf(o.cmd) + '\0' + j::serialize(params);
    for (auto &file : o.watch) {
        WIN32_FILE_ATTRIBUTE_DATA f = {};
        if (!GetFileAttributesExW(file.c_str(), GetFileExInfoStandard, &f) ||
            (f.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY))
            throw runtime_error("Cannot stat executable or --watch file.");
        input += '\0' + utf(file) + '\0';
        input.append((char *)&f.ftLastWriteTime, sizeof(FILETIME));
        input.append((char *)&f.nFileSizeHigh, sizeof(DWORD));
        input.append((char *)&f.nFileSizeLow, sizeof(DWORD));
    }
    BCRYPT_ALG_HANDLE alg = nullptr;
    unsigned char digest[32];
    if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0)
        throw runtime_error("SHA256 unavailable.");
    auto status = BCryptHash(alg, nullptr, 0, (PUCHAR)input.data(), (ULONG)input.size(), digest,
                             sizeof(digest));
    BCryptCloseAlgorithmProvider(alg, 0);
    if (status < 0)
        throw runtime_error("SHA256 failed.");
    string hex;
    for (auto b : digest) {
        const char *chars = "0123456789abcdef";
        hex += chars[b >> 4];
        hex += chars[b & 15];
    }
    return hex;
}
void warn(const string &s) { sendline(GetStdHandle(STD_ERROR_HANDLE), "EngGate: " + s); }
struct Catalog {
    wstring path;
    string key;
    Val init, tools;
    bool existing = false, disabled = false;
    void load(const Options &o, const Val &params) {
        if (o.cache.empty())
            return;
        path = o.cache;
        key = fingerprint(o, params);
        if (GetFileAttributesW(path.c_str()) == INVALID_FILE_ATTRIBUTES &&
            GetLastError() == ERROR_FILE_NOT_FOUND)
            return;
        try {
            Val doc = parseJson(readlocal(path));
            if (field(doc, "format") != "enggate-1")
                throw runtime_error("Unknown format.");
            existing = true;
            if (str(field(doc, "fingerprint")) == key && field(doc, "initialize").is_object() &&
                field(field(doc, "tools/list"), "tools").is_array()) {
                init = field(doc, "initialize");
                tools = field(doc, "tools/list");
            }
        } catch (...) {
            throw runtime_error(
                "Unreadable or invalid catalog. Back it up and choose a new catalog filename.");
        }
    }
    void save(bool invalid = false) {
        if (path.empty() || disabled)
            return;
        if (invalid) {
            disabled = true;
            if (!existing)
                return;
        }
        JObject data{{"format", "enggate-1"}};
        if (!invalid) {
            if (!init.is_object() || !tools.is_object())
                return;
            data["fingerprint"] = key;
            data["initialize"] = init;
            data["tools/list"] = tools;
        }
        auto payload = j::serialize(data);
        if (payload.size() >= 16 * 1024 * 1024) {
            warn("Catalog too large. Skipping save.");
            return;
        }
        auto tmp = path + L".tmp." + to_wstring(GetCurrentProcessId());
        HANDLE f = CreateFileW(tmp.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                               FILE_ATTRIBUTE_NORMAL, nullptr);
        if (f == INVALID_HANDLE_VALUE) {
            warn("Cannot create catalog temporary file.");
            return;
        }
        bool ok = sendline(f, payload);
        closeh(f);
        if (!ok ||
            !MoveFileExW(tmp.c_str(), path.c_str(), existing ? MOVEFILE_REPLACE_EXISTING : 0)) {
            DeleteFileW(tmp.c_str());
            warn("Catalog save failed. Refresh manually before reusing.");
        } else
            existing = true;
    }
};
struct Worker {
    HANDLE process = nullptr, in = nullptr;
    int gen = 0;
    void launch(const Options &o, shared_ptr<PipeQueue> q) {
        wstring cmd = o.cmd;
        SECURITY_ATTRIBUTES sa = {sizeof(sa), nullptr, TRUE};
        HANDLE cIn = nullptr, cOut = nullptr, out = nullptr, err = nullptr;
        if (!CreatePipe(&cIn, &in, &sa, 0) || !CreatePipe(&out, &cOut, &sa, 0))
            throw runtime_error("pipe");
        if (!SetHandleInformation(in, HANDLE_FLAG_INHERIT, 0) ||
            !SetHandleInformation(out, HANDLE_FLAG_INHERIT, 0))
            throw runtime_error("pipe mode");
        if (!DuplicateHandle(GetCurrentProcess(), GetStdHandle(STD_ERROR_HANDLE),
                             GetCurrentProcess(), &err, 0, TRUE, DUPLICATE_SAME_ACCESS))
            err = CreateFileW(L"NUL", GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa,
                              OPEN_EXISTING, 0, 0);
        STARTUPINFOW si = {};
        si.cb = sizeof(si);
        si.dwFlags = STARTF_USESTDHANDLES;
        si.hStdInput = cIn;
        si.hStdOutput = cOut;
        si.hStdError = err;
        PROCESS_INFORMATION pi = {};
        BOOL ok = CreateProcessW(o.exe.c_str(), cmd.data(), nullptr, nullptr, TRUE,
                                 CREATE_NO_WINDOW, nullptr, nullptr, &si, &pi);
        closeh(cIn);
        closeh(cOut);
        closeh(err);
        if (!ok) {
            closeh(in);
            closeh(out);
            throw runtime_error("start");
        }
        CloseHandle(pi.hThread);
        process = pi.hProcess;
        gen++;
        thread(reader, q, out, gen).detach();
    }

    bool retire() {
        closeh(in);
        bool stopped = !process || WaitForSingleObject(process, 5000) == WAIT_OBJECT_0;
        closeh(process);
        return stopped;
    }
    ~Worker() { retire(); }
};
struct Request {
    Val id;
    string method;
    bool list = false;
    unsigned release = 0;
    bool busy = false;
    bool pin = false;
};
struct Gate {
    shared_ptr<PipeQueue> q = make_shared<PipeQueue>();
    HANDLE stdoutH = GetStdHandle(STD_OUTPUT_HANDLE);
    Options opts;
    Worker child;
    Catalog catalog;
    bool priming = false, initOk = false, bound = false, sticky = false, blocked = false;
    unsigned epoch = 0;
    string initRaw, readyRaw, primeId;
    map<string, Request> active;
    set<string> callbacks;
    deque<Line> waiting;
    Clock::time_point last = Clock::now();
    void emit(const Line &l) {
        if (!sendline(stdoutH, l))
            throw runtime_error("Client disconnected.");
    }
    void error(const Val &id, const string &reason, int code = -32603) {
        emit(j::serialize(JObject{{"jsonrpc", "2.0"},
                                  {"id", id},
                                  {"error", JObject{{"code", code}, {"message", reason}}}}));
    }
    void result(const Val &id, const Val &value) {
        emit(j::serialize(JObject{{"jsonrpc", "2.0"}, {"id", id}, {"result", value}}));
    }
    bool pinned() const { return bound || sticky; }
    void retire() {
        if (!child.retire()) {
            blocked = true;
            warn("Backend ignored EOF for 5 seconds. No replacement will be started in this "
                 "session.");
        }
    }
    void broken() {
        if (pinned() || priming || !initOk)
            blocked = true;
        retire();
        priming = false;
        callbacks.clear();
        for (auto &it : active)
            error(it.second.id, "Backend disconnected. Operation outcome unknown. Inspect state "
                                "before retrying. No request was replayed.");
        active.clear();
        waiting.clear();
    }
    void writeChild(const string &s) {
        if (!sendline(child.in, s))
            broken();
    }
    void fromClient(const string &s) {
        Val v = parseJson(s);
        const auto &id = field(v, "id");
        bool request = !id.is_null();
        auto m = str(field(v, "method"));
        auto key = j::serialize(id);
        auto &params = field(v, "params");
        if (m.empty()) {
            if (child.process && callbacks.erase(key)) {
                last = Clock::now();
                writeChild(s);
            }
            return;
        }
        if (m == "server/discover" && !child.process) {
            if (request)
                error(id, "Method not found", -32601);
            return;
        }
        if (blocked) {
            if (request)
                error(id, "Session lost. Check backend state, then reconnect.");
            return;
        }
        if (request && active.count(key)) {
            error(id, "Duplicate in-flight id", -32600);
            return;
        }
        if (m == "initialize" && request) {
            if (!initRaw.empty()) {
                error(id, "Already initialized", -32600);
                return;
            }
            initRaw = s;
            primeId = key;
            catalog.load(opts, params);
            if (catalog.init.is_object()) {
                result(id, catalog.init);
                initOk = true;
                return;
            }
        }
        if (m == "notifications/initialized")
            readyRaw = s;
        if (m == "ping" && request && !child.process) {
            result(id, JObject{});
            return;
        }
        if (!child.process && !request)
            return;
        if (!child.process && m != "initialize" && (!initOk || readyRaw.empty())) {
            error(id, "Initialize first", -32600);
            return;
        }
        bool list = m == "tools/list" &&
                    (params.is_null() || (params.is_object() && params.as_object().empty()));
        if (!child.process && list && catalog.tools.is_object() && !catalog.disabled) {
            result(id, catalog.tools);
            return;
        }
        if (request) {
            Request req{id, m, list};
            if (m == "tools/call") {
                auto name = str(field(params, "name"));
                if (opts.pins.count(name)) {
                    req.pin = true;
                    bound = true;
                    ++epoch;
                }
                if (opts.releases.count(name) && bound &&
                    none_of(active.begin(), active.end(),
                            [](const auto &a) { return a.second.pin; }))
                    req.release = epoch;
            }
            if (!field(params, "task").is_null() || m == "resources/subscribe" ||
                m.rfind("tasks/", 0) == 0 || m == "logging/setLevel" ||
                !field(params, "cursor").is_null())
                sticky = true;
            req.busy = m != "ping" && m != "tools/list";
            if (req.busy)
                last = Clock::now();
            active.emplace(key, move(req));
        }
        if (!child.process) {
            try {
                if (!catalog.path.empty() &&
                    fingerprint(opts, field(parseJson(initRaw), "params")) != catalog.key) {
                    catalog.save(true);
                    blocked = true;
                    broken();
                    return;
                }
                child.launch(opts, q);
            } catch (...) {
                broken();
                return;
            }
            last = Clock::now();
            if (m != "initialize") {
                priming = true;
                waiting.push_back(s);
                writeChild(initRaw);
                return;
            }
        }
        if (priming) {
            waiting.push_back(s);
            return;
        }
        writeChild(s);
    }
    void fromChild(const string &s) {
        auto v = parseJson(s);
        auto &id = field(v, "id");
        auto key = j::serialize(id);
        auto m = str(field(v, "method"));
        if (!m.empty()) {
            if (!id.is_null())
                callbacks.insert(key);
            if (m == "notifications/tools/list_changed" ||
                m == "notifications/resources/list_changed" ||
                m == "notifications/prompts/list_changed") {
                sticky = true;
                catalog.save(true);
            }
            emit(s);
            return;
        }
        auto &value = field(v, "result");
        if (priming && key == primeId) {
            // Never send queued calls to a backend that negotiated a different session.
            if (!value.is_object() ||
                field(value, "protocolVersion") != field(catalog.init, "protocolVersion") ||
                field(value, "capabilities") != field(catalog.init, "capabilities") ||
                field(value, "serverInfo") != field(catalog.init, "serverInfo")) {
                catalog.save(true);
                broken();
                return;
            }
            priming = false;
            writeChild(readyRaw);
            while (child.process && !waiting.empty()) {
                auto next = move(waiting.front());
                waiting.pop_front();
                writeChild(next);
            }
            return;
        }
        auto it = active.find(key);
        if (it != active.end()) {
            auto &r = it->second;
            if (r.method == "initialize" && value.is_object()) {
                initOk = true;
                catalog.init = value;
            }
            if (r.list && field(value, "tools").is_array()) {
                if (field(value, "nextCursor").is_null()) {
                    catalog.tools = value;
                    catalog.save();
                } else {
                    // A cursor is only meaningful for the backend that issued it.
                    sticky = true;
                    catalog.save(true);
                }
            }
            if (r.release && r.release == epoch && field(value, "content").is_array() &&
                field(v, "error").is_null() &&
                (field(value, "isError").is_null() || field(value, "isError") == false))
                bound = false;
            if (r.busy)
                last = Clock::now();
            if (value.is_object() &&
                (value.as_object().contains("task") || value.as_object().contains("nextCursor")))
                sticky = true;
            active.erase(it);
        }
        emit(s);
    }
    void run(Options o) {
        opts = move(o);
        for (HANDLE h : {GetStdHandle(STD_INPUT_HANDLE), stdoutH, GetStdHandle(STD_ERROR_HANDLE)})
            SetHandleInformation(h, HANDLE_FLAG_INHERIT, 0);
        thread(reader, q, GetStdHandle(STD_INPUT_HANDLE), 0).detach();
        for (;;) {
            bool eligible = opts.idle.count() > 0 && child.process && !priming && active.empty() &&
                            callbacks.empty() && !pinned() && !readyRaw.empty();
            Packet p;
            if (!q->get(p, eligible ? last + opts.idle : Clock::time_point::max())) {
                retire();
                continue;
            }
            if (p.generation == 0) {
                if (p.eof)
                    break;
                fromClient(p.line);
            } else if (p.generation == child.gen && child.process) {
                if (p.eof)
                    broken();
                else
                    fromChild(p.line);
            }
        }
    }
};
int wmain(int argc, wchar_t **argv) {
    if (argc == 2 && wstring(argv[1]) == L"--version") {
        sendline(GetStdHandle(STD_OUTPUT_HANDLE), "EngGate " ENGGATE_VERSION " | " ENGGATE_MAINTAINER " | " ENGGATE_HOME);
        return 0;
    }
    if (argc == 1 || (argc == 2 && wstring(argv[1]) == L"--help")) {
        sendline(GetStdHandle(STD_OUTPUT_HANDLE), "EngGate " ENGGATE_VERSION " | " ENGGATE_MAINTAINER R"( | Windows stdio MCP gateway
Usage: EngGate.exe [options] -- program.exe [arguments...]
       EngGate.exe --version

  --idle N           Seconds before closing idle stdin (default 180, 0 disables)
  --catalog FILE     Opt in to discovery caching in a private *.enggate.json
  --watch FILE       Include a script or configuration timestamp in the key
  --pin TOOL         Protect session on this tool call, even if it fails
  --release TOOL     Unpin on a successful release tool result

Options may repeat for multiple watch files or pin/release names.
Example: EngGate.exe --catalog demo.enggate.json --idle 2 -- python server.py)");
        return argc == 1 ? 2 : 0;
    }
    try {
        Gate gate;
        gate.run(parseArgs(argc, argv));
        return 0;
    } catch (const runtime_error &e) {
        warn(e.what());
        return 1;
    } catch (...) {
        warn("Invalid JSON or transport failure.");
        return 1;
    }
}
