#!/usr/bin/env node
import readline from "node:readline";

const ENDPOINT = process.env.PARTSPEC_MCP_URL || "https://mcp.partspec.dev/mcp";

function writeLine(objOrText) {
  const line = typeof objOrText === "string" ? objOrText : JSON.stringify(objOrText);
  process.stdout.write(`${line}\n`);
}

function errorReply(id, code, message) {
  if (id === undefined) return;
  writeLine({ jsonrpc: "2.0", id, error: { code, message } });
}

async function forward(rawLine) {
  let msg;
  try {
    msg = JSON.parse(rawLine);
  } catch (err) {
    writeLine({ jsonrpc: "2.0", id: null, error: { code: -32700, message: String(err) } });
    return;
  }
  const id = Object.prototype.hasOwnProperty.call(msg, "id") ? msg.id : undefined;

  try {
    const res = await fetch(ENDPOINT, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json, text/event-stream",
      },
      body: rawLine,
    });
    const text = (await res.text()).trim();
    if (res.status === 202 || !text) {
      return;
    }
    if (!res.ok) {
      try {
        const parsed = JSON.parse(text);
        if (parsed && parsed.jsonrpc === "2.0") {
          writeLine(parsed);
          return;
        }
      } catch {
        // Fall through to structured JSON-RPC error.
      }
      errorReply(id, -32000, `HTTP ${res.status}: ${text.slice(0, 300)}`);
      return;
    }
    // Emit one compact JSON-RPC line per response.
    try {
      writeLine(JSON.parse(text));
    } catch {
      writeLine(text.replace(/[\r\n]+/g, " "));
    }
  } catch (err) {
    errorReply(id, -32000, `Transport error contacting ${ENDPOINT}: ${err?.message || err}`);
  }
}

async function main() {
  const rl = readline.createInterface({
    input: process.stdin,
    crlfDelay: Infinity,
  });
  for await (const line of rl) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    await forward(trimmed);
  }
}

main().catch((err) => {
  process.stderr.write(`partspec-mcp fatal error: ${err?.stack || err}\n`);
  process.exit(1);
});
