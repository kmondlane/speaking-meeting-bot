/**
 * The web app must not send two calls to the backend over one connection.
 *
 * The backend closes a connection that has been idle for a few seconds. A call
 * sent on it at that moment fails, and the browser gets a 500 (see
 * web/src/instrumentation-node.ts). That is rare and down to timing, so this
 * stand-in backend makes it certain: it drops any connection used twice.
 *
 * Needs a built web app with DIADI_BACKEND_URL=http://localhost:7014, and
 * ports 7014 and 3000 free:
 *
 *   node e2e/forwarding.mjs
 */

import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { dirname, join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { fileURLToPath } from "node:url";

const WEB = join(dirname(fileURLToPath(import.meta.url)), "..", "web");
const CALLS = 10;

// So that nothing here can hang a check.
const limit = () => AbortSignal.timeout(10_000);

const used = new WeakSet();
let answered = 0;
let shared = 0;
const backend = createServer((request, response) => {
  if (used.has(request.socket)) {
    shared += 1;
    return request.socket.destroy();
  }
  used.add(request.socket);
  answered += 1;
  request.resume();
  response.setHeader("Content-Type", "application/json");
  response.end("{}");
});
await new Promise((resolve, reject) => {
  backend.once("error", reject);
  backend.listen(7014, resolve);
});

const web = spawn(
  process.execPath,
  [join(WEB, "node_modules/next/dist/bin/next"), "start", "-p", "3000"],
  { cwd: WEB, stdio: "inherit" },
);

const hubIsUp = () =>
  fetch("http://localhost:3000/hub", { signal: limit() }).then((r) => r.ok, () => false);

const statuses = [];
try {
  for (let i = 0; ; i++) {
    if (web.exitCode !== null) throw new Error("The web app didn't start.");
    if (i === 60) throw new Error("The web app isn't answering.");
    if (await hubIsUp()) break;
    await sleep(500);
  }
  for (let i = 0; i < CALLS; i++) {
    const method = i % 2 ? "POST" : "GET";
    const response = await fetch("http://localhost:3000/api/health", { method, signal: limit() });
    await response.text();
    statuses.push(`${method} ${response.status}`);
  }
} finally {
  web.kill();
  backend.closeAllConnections();
  backend.close();
}

if (answered < CALLS || statuses.some((s) => !s.endsWith(" 200"))) {
  console.error(
    `[FAIL] ${answered} of ${CALLS} calls reached the backend on a connection of their own, ` +
      `${shared} shared one. The browser got: ${statuses.join(", ")}`,
  );
  process.exit(1);
}
console.log(`[PASS] ${CALLS} forwarded calls, each on its own connection`);
