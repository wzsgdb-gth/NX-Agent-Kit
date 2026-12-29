# EngGate · On-demand MCP servers for Windows

Designed and maintained by [TKSBG](https://github.com/TKSBG) · [Contributors](AUTHORS.md) · [Citation](CITATION.cff)

**List tools before the worker starts. Keep the same worker while a drawing is bound. Let it exit when the work is done.** EngGate is a Windows x64 executable that sits between an MCP client and one local stdio server. Once it learns a stable tool catalog, later sessions can browse those tools without launching the server.

[简体中文](README.zh-CN.md) · [Download for Windows x64](https://github.com/TKSBG/EngGate/releases/latest) · [JSON and TOML config](docs/behavior.md#client-configuration) · [Session rules](docs/behavior.md#session-rules) · [16 regression tests](tests/regression.py)

[![The demo discovers three cached tools without starting a worker. Worker A stays bound beyond its timeout. After release and idle EOF, the next call starts worker B.](docs/demo.svg)](examples/demo.py)

## See a worker survive its idle timeout

Imagine a CAD bridge that remembers the active drawing in process memory. Starting the bridge just to list its tools costs resources. Closing it while the user reviews a drawing can lose the target. EngGate decides separately **when a catalog is reusable** and **when a worker can exit**. The gateway stays connected to the client while the worker comes and goes.

Extract the [release ZIP](https://github.com/TKSBG/EngGate/releases/latest) and run this in PowerShell from the extracted folder. The demo uses Python 3.10+, its standard library and a [local test server](examples/server.py). It runs real child processes in a temporary directory and leaves client settings alone.

```powershell
python examples/demo.py
```

| Action | What the demo checks |
|---|---|
| Connect once | Learn `identity`, `bind` and `release` from a live server. The worker sees EOF when the client disconnects. |
| Connect again and list tools | `3 cached tools, 0 new worker starts`. EngGate answers discovery locally. |
| Call `bind` and wait 1.5 seconds | The idle limit is one second. `identity` still reports the same PID and binding. |
| Call `release` and wait | EngGate closes the worker's stdin. The worker sees EOF and exits on its own. |
| Call `identity` again | A fresh worker initializes and reports an unbound session. |

Windows can reuse process IDs, so the demo also counts starts and EOF events. These observations cover the synthetic worker. Memory savings and first-call latency depend on your own backend.

## Wrap a server

Set the client command to `EngGate.exe`. Move the original executable and its arguments after `--`. Run one gateway per backend. The prebuilt gateway runs without Python. Your backend retains its original dependencies.

```powershell
.\EngGate.exe --idle 180 --catalog demo.enggate.json --watch examples/server.py --pin bind --release release -- python.exe -u examples/server.py
```

This starts a stdio endpoint that waits for JSON-RPC input. For a desktop client, copy the [complete JSON or TOML example](docs/behavior.md#client-configuration), use absolute paths and replace `bind` and `release` with the actual tool names. Start with read-only calls and verify that the intended document stays selected across an idle interval.

| Your backend | Suggested starting point |
|---|---|
| Stateless queries and stable tool definitions | Enable `--catalog` and use `--watch` for scripts and configuration files. The first live request after each start pays the initialization cost. |
| Separate tools to bind and release a document | Set `--pin` and `--release`. Serialize changes to the binding. |
| One tool both sets and clears a target | Use `--pin` alone to protect the worker until disconnect. |
| Multiple independent targets, implicit transactions or hidden background jobs | Start with `--idle 0`. The gateway cannot infer this state. |
| Tools vary by account, permissions or remote configuration | Omit `--catalog`. If tools change during a session, consider `--idle 0` too. |

<details>
<summary>All five command-line options</summary>

| Option | Behavior |
|---|---|
| `--idle N` | Seconds before idle retirement. Default 180. Accepts 0 through 99999999. Zero disables idle retirement. |
| `--catalog FILE.enggate.json` | Opt in to disk caching across connections. Use one file per configuration in an existing private, writable directory. |
| `--watch FILE` | Include a file's path, size and modification time in the cache key. Repeat as needed. The backend executable is included automatically. |
| `--pin TOOL` | Protect the worker before forwarding the named call, even if the call fails. Repeat for additional names. |
| `--release TOOL` | Clear the binding on a valid successful result. Requires `--pin` and a distinct tool name. Repeat for additional names. |

All names share one binding flag. If your backend signals failure through text inside a successful result, omit `--release`.

</details>

## How it works

### 1. Learn once and check the catalog on each connection

A cold connection forwards `initialize`, `notifications/initialized` and `tools/list`. EngGate can save the initialization result and a complete, single-page tool list. The list request must have absent or empty parameters. A pagination cursor belongs to the worker that issued it.

On the next connection, EngGate computes a SHA-256 fingerprint from the working directory, resolved command and arguments, serialized initialization parameters, and the paths, sizes and modification times of the executable and watched files. A matching catalog can answer initialization and tool discovery locally. A sleeping worker also stays asleep for `ping`. Requests such as `tools/call` and `resources/list` start a worker.

### 2. Verify the new worker before forwarding queued requests

EngGate launches the executable directly with Windows `CreateProcessW`. It queues incoming requests, repeats initialization and compares the negotiated protocol version, capabilities and `serverInfo`. On a match it forwards the ready notification, then drains the queue in order. A changed handshake or a detected change to watched inputs during sleep invalidates the catalog and blocks the session. Review the change and reconnect.

### 3. Retire only when the session allows it

The gateway tracks client requests and server callbacks separately. Initialization, unfinished requests, unanswered callbacks and protected state all prevent idle retirement. Routine `ping` and `tools/list` traffic leaves the idle clock unchanged.

- **Explicit protection** starts before a configured binding call. A release must return a `content` array with no protocol or tool error. A later binding supersedes an older pending release.
- **Protocol state** keeps the worker alive for the rest of the connection. Triggers include task requests and handles, subscriptions, pagination, logging-level changes and list-change notifications for tools, resources or prompts. List changes also invalidate the catalog.
- **Idle shutdown** closes worker stdin and waits up to five seconds. If the worker remains alive, EngGate blocks replacement for this session. It sends no forced termination command. Check how your server handles EOF before relying on this behavior.

### 4. Handle a lost write reply without repeating the write

A worker can save an edit and crash before replying. EngGate reports an unknown outcome and **never retries a tool call**. Inspect the actual drawing or application before deciding what to do. Losing a protected worker requires a new connection. After an ordinary unprotected disconnect, a later request can start a fresh worker. Client EOF ends the gateway session, including a pinned one.

## Compatibility and troubleshooting

- Use one trusted local Windows x64 `.exe` speaking UTF-8, newline-delimited JSON-RPC over stdio. Reserve stdout for protocol messages and put logs on stderr. Workers inherit the gateway's working directory and environment. There is no HTTP transport, sandbox, authentication layer or process pool.
- The catalog limit is 16 MiB. Initialization metadata, instructions and tool definitions are stored in plain JSON. Keep secrets off the command line. The fingerprint excludes environment variables, account identity, remote state and file contents. If the catalog is invalid, stop clients using it, back it up and choose a fresh filename.
- **Worker still running?** Check bindings, active tasks, subscriptions and callbacks. A client that lists resources can also wake a worker. Standalone notifications arriving during sleep are discarded, except for the initialization notification.
- To remove the wrapper, restore the original client command and arguments. EngGate installs no system service and edits no client configuration.

## Build and verify

The source uses C++17, MinGW-w64 GCC with POSIX threads and Boost.JSON. Point `-BoostInclude` at the directory containing `boost/json/src.hpp`. The release build used GCC 13.2 and Boost 1.82. [Windows CI](.github/workflows/windows.yml) uses MSYS2 UCRT64.

```powershell
.\build.ps1 -BoostInclude C:\deps\boost_1_82_0
.\.build\EngGate.exe --version
.\.build\EngGate.exe --help
python examples/demo.py .build/EngGate.exe
python tests/regression.py .build/EngGate.exe
```

The [16 regression scenarios](tests/regression.py) cover long calls, callbacks, queued calls, failed releases, disconnects after a simulated write, handshake mismatch, cache invalidation, pagination and slow shutdown. Expect one five-second warning from the delayed EOF test. From the prebuilt ZIP, run `python tests/regression.py` directly.

## See it in a drawing workflow

An agent can use [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills) for STEP projections and process planning, then request DXF checks from [ZWCAD Mechanical MCP](https://github.com/TKSBG/zwcad-mechanical-mcp). EngGate can manage a compatible local stdio server. It neither adds CAD commands nor shuts down the desktop CAD application. Keep any connector with untracked session state running until its owner has released that state.

[Gateway source](src/gate.cpp) · [Detailed behavior](docs/behavior.md) · [Apache-2.0](LICENSE) · [Dependency notices](third-party/README.md) · [DimSift for CAD drawing review](https://github.com/TKSBG/DimSift)
