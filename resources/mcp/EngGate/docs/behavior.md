# Running EngGate

[English quick start](../README.md) · [中文快速上手](../README.zh-CN.md)

## Client configuration

For a client that accepts an `mcpServers` JSON object, adapt this entry to your extracted directory and Python executable. Use a trusted working directory, an absolute executable path and a writable private cache folder. The folder must already exist. Run one gateway per backend and keep one catalog per configuration.

```json
{
  "mcpServers": {
    "enggate-demo": {
      "command": "C:/Tools/EngGate/EngGate.exe",
      "args": [
        "--idle", "15",
        "--catalog", "C:/Tools/EngGate/demo.enggate.json",
        "--watch", "C:/Tools/EngGate/examples/server.py",
        "--pin", "bind",
        "--release", "release",
        "--", "C:/Python312/python.exe", "-u", "C:/Tools/EngGate/examples/server.py"
      ]
    }
  }
}
```

If your client takes TOML, use the same arguments in its server entry.

```toml
[mcp_servers.enggate_demo]
command = "C:/Tools/EngGate/EngGate.exe"
args = [
  "--idle", "15",
  "--catalog", "C:/Tools/EngGate/demo.enggate.json",
  "--watch", "C:/Tools/EngGate/examples/server.py",
  "--pin", "bind", "--release", "release",
  "--", "C:/Python312/python.exe", "-u", "C:/Tools/EngGate/examples/server.py"
]
```

Try `identity`, then `bind`. Wait longer than the idle limit and call `identity` again. The PID and bound status should match the binding. Call `release`, wait again and call `identity`. The new worker should report an unbound session. Windows can reuse PIDs, so the automated demo also counts the child process starts.

To remove the wrapper, restore your original client command and arguments. Once the gateway is stopped, delete only the dedicated catalog file you created. EngGate installs no service and edits no client configurations.

## Catalog lifecycle

1. On a cold connection the client sends `initialize`, `notifications/initialized` and `tools/list`. EngGate forwards these messages. A successful single-page list with absent or empty parameters can populate the catalog. The file contains server-provided initialization metadata and tool definitions, a format marker and a fingerprint.
2. On the next connection the gateway compares the working directory, resolved command and arguments, serialized initialization parameters, executable and watched file paths, sizes and modification times. Matching entries can answer discovery locally. A different client version or parameter order may cause a cache miss. Other requests such as `resources/list` start a real worker.
3. On wake, the gateway repeats initialization and checks the negotiated protocol version, capabilities and server identity before forwarding queued requests. A mismatch invalidates the catalog and blocks the session. A change notification invalidates the catalog and keeps the current worker alive.
4. To refresh manually, stop clients using this file and move the catalog aside before reconnecting. A malformed catalog or unreadable watch file is an error. A save failure goes to stderr. The catalog size limit is 16 MiB.

**Privacy and trust.** Treat the catalog as trusted local input. Keep it outside shared or synchronized folders. Backend descriptions, schemas or initialization instructions can contain sensitive data. Environment variables, account identities, remote changes and the contents of unwatched files are outside the fingerprint. Omit `--catalog` for dynamic, private or user-dependent discovery. If the backend also changes tools during a connection, keep it alive with `--idle 0`. Never pass secrets on the command line.

## Session rules

- The gateway remains connected to the client. It closes only its worker's stdin when eligible for idle retirement. It waits up to five seconds for that process to exit. A worker still present after the grace period blocks automatic replacement in this gateway session. EngGate sends no forced termination commands. Choose backends whose own EOF handling is safe.
- The idle clock waits for active requests, in-flight callbacks and initialization. Routine `ping` and `tools/list` traffic does not refresh it. Task requests, returned task handles, subscriptions, pagination, logging changes and list-change notifications keep the worker for the rest of the connection.
- All configured `--pin` and `--release` names refer to one shared binding. A pin applies before forwarding the call, including when the call ultimately fails. A release needs a result with a content array and no protocol or tool error. Serialize binding changes. If your server hides failure inside a success message, uses one tool to set and clear a target, or tracks multiple independent targets, omit `--release` or use `--idle 0`.
- Only initialization is repeated automatically. EngGate never retries an in-flight tool call. A disconnect can mean a mutation already happened. Check the application before deciding whether to retry. A lost protected worker blocks further operations in the same session. After an unprotected disconnect, a new request can start a fresh worker.
- Client EOF ends the gateway session, including a pinned one. Close the client only after pending work completes. The gateway cannot infer a CAD binding, a background job or database transaction that has no matching protocol signals. Pins and the timer protect against idle retirement only.

## Scope

Windows x64, one trusted local executable per gateway, UTF-8 newline-delimited JSON-RPC over stdio and the MCP `initialize` handshake. Keep backend logs on stderr. The gateway inherits the working directory and environment. It has no HTTP transport, server pool, sandbox, authentication layer or hung-process watchdog. Standalone notifications received while the worker sleeps are discarded, except for the initialization notification used to wake it.

The [regression suite](../tests/regression.py) uses local, synthetic subprocesses. Its slow-EOF test deliberately produces one stderr warning. Results cover these fixtures and do not certify any particular CAD server.
