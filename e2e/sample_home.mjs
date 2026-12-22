/**
 * Home and People with made-up people and days, to look at the leaves by hand.
 * Nothing here is anyone's data, and neither a backend nor a key is needed.
 *
 *   node e2e/sample_home.mjs          many people, most days in touch
 *   node e2e/sample_home.mjs few      two people, a day here and there
 *   node e2e/sample_home.mjs one      a single day
 *   node e2e/sample_home.mjs none     somebody added, nothing kept yet
 *
 * Then open http://localhost:3210. A bar at the foot of the page, which only
 * this sample has, goes between Home and People and between ways for the
 * leaves to move (web/src/components/leaves/breeze.ts).
 *
 * --built serves the last `npm run build` made with NEXT_PUBLIC_API_URL=/api,
 * to measure speed.
 */
import { spawn } from "node:child_process";
import { createServer, request as forward } from "node:http";
import { connect } from "node:net";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const PORT = 3210;
/** The web app itself, behind this script. */
const WEB_PORT = 3211;
const TONES = ["strained", "needs_care", "steady", "flourishing"];
/** Name, kind of relationship, and how it stands: everyone here is made up. */
const PEOPLE = [
  ["Juniper", "Life Partner", "flourishing"],
  ["Marlow", "Family", "needs_care"],
  ["Tamsin", "Friend", "steady"],
  ["Orrin", "Professional", "strained"],
  ["Wren", "Co-Parent", "steady"],
  ["Isolde", "Family", "steady"],
  ["Caspian", "Friend", "flourishing"],
  ["Linnea", "Professional", "steady"],
  ["Bram", "Family", "flourishing"],
  ["Odette", "Friend", "too_early"],
  ["Fenn", "Professional", "steady"],
  ["Sorrel", "Family", "strained"],
  ["Alder", "Friend", "needs_care"],
  ["Maeve", "Professional", "too_early"],
];

const args = process.argv.slice(2);
const amount = args.find((arg) => !arg.startsWith("--")) ?? "many";
const count = { many: PEOPLE.length, few: 2, one: 1, none: 1 }[amount];
if (!count) {
  console.error(`Not one of many, few, one, none: ${amount}`);
  process.exit(1);
}

/** The same numbers every time, so pictures can be compared. */
let state = 20261;
const random = () => {
  state = Math.imul(state ^ (state >>> 15), 1 | state);
  state = (state + Math.imul(state ^ (state >>> 7), 61 | state)) ^ state;
  return ((state ^ (state >>> 14)) >>> 0) / 4294967296;
};

const two = (n) => String(n).padStart(2, "0");
function dayAgo(ago) {
  const now = new Date();
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ago);
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

function sampleDays() {
  const chance = { many: 0.86, few: 0.24, one: 0, none: 0 }[amount];
  const days = [];
  for (let ago = 89; ago >= 0; ago--) {
    const inTouch = random() < chance || (amount === "one" && ago === 3);
    const [much, how, who, call, photo] = [random(), random(), random(), random(), random()];
    if (!inTouch) continue;
    // A slow swell from a hard patch to a good one and back to steady.
    const mood = 1.75 + 1.3 * Math.sin((89 - ago) / 13 - 1.4) + (how - 0.5) * 1.8;
    const tone = how > 0.94 ? null : TONES[Math.max(0, Math.min(3, Math.round(mood)))];
    const people = tone ? 1 + Math.floor(who * Math.min(count, 4)) : 0;
    days.push({
      date: dayAgo(ago),
      messages: 1 + Math.floor(much * much * 60),
      media: photo > 0.75 ? { image: 1 + Math.floor(photo * 3) } : {},
      reactions: photo > 0.5 ? 2 : 0,
      calls: call > 0.88 ? 1 : 0,
      tone,
      standing: tone ? { [tone]: people } : {},
    });
  }
  return days;
}

const health = (status) => ({
  status,
  label: status,
  trend: "steady",
  reasons: [],
  talks_considered: 0,
  signals: {},
  private: true,
});
const partners = PEOPLE.slice(0, count).map(([name, tag, status], i) => ({
  id: `sample-${i}`,
  name,
  relationship_context: "",
  talk_count: 0,
  health: health(status),
  you_remember: false,
  remembered_talks: 0,
  unread_follow_ups: 0,
  tags: [tag],
  source: "manual",
  has_photo: false,
  relationship_suggested: false,
}));
const comingUp = partners.slice(0, 3).map((partner, i) => ({
  id: `item-${i}`,
  type: "date",
  partner_id: partner.id,
  partner_name: partner.name,
  has_photo: false,
  can_write: true,
  title: ["Birthday", "Garden lunch", "Moving day"][i],
  date: dayAgo(-2 - i * 4),
  yearly: i === 0,
}));

const ANSWERS = {
  "/activity": { days: sampleDays() },
  "/partners": { partners, total: partners.length },
  "/talks": { talks: [], total: 0 },
  "/coming-up": { items: comingUp },
  "/chats/glances": { people: [] },
  "/people/changes": { stamp: "sample" },
  "/me/recording-deletions": { waiting: 0, not_found: 0 },
  "/auth/me": { signed_in: true, name: "Sample Person", email: null, sign_in_available: true },
};

/** The bar at the foot of the page. It runs in the browser, on the sample only. */
function bar() {
  const WAYS = [
    ["through", "Through the leaves", "They part around you, bend over, and close behind."],
    ["wind", "Wind", "A wide, soft gust follows where you went."],
    ["pond", "Pond", "Ripples travel out from you across everything."],
  ];
  const kept = () => localStorage.getItem("sample-leaves") ?? "through";
  const root = document.createElement("div");
  root.id = "sample-bar";
  root.innerHTML = `<style>
    #sample-bar{position:fixed;z-index:90;left:50%;bottom:16px;transform:translateX(-50%);display:flex;gap:4px;
      align-items:center;padding:6px;border-radius:999px;background:#2B2D2F;color:#fff;
      font:600 13px/1 system-ui,sans-serif;box-shadow:0 8px 24px rgb(0 0 0/.25);white-space:nowrap}
    #sample-bar a,#sample-bar button{all:unset;cursor:pointer;padding:10px 13px;border-radius:999px}
    #sample-bar :is(a,button):hover{background:#ffffff1f}
    #sample-bar :is(a,button):focus-visible{outline:2px solid #fff}
    #sample-bar [aria-current],#sample-bar [aria-pressed=true]{background:#fff;color:#2B2D2F}
    #sample-bar i{width:1px;height:20px;margin:0 4px;background:#ffffff40}
    @media(max-width:767px){#sample-bar{bottom:96px;flex-wrap:wrap;justify-content:center;border-radius:22px;
      width:max-content;max-width:calc(100vw - 24px);font-size:12px}#sample-bar i{display:none}
      #sample-bar :is(a,button){padding:9px 10px}}
  </style>`;
  for (const [path, name] of [["/hub", "Home"], ["/partners", "People"]]) {
    const link = Object.assign(document.createElement("a"), { href: path, textContent: name });
    if (location.pathname === path) link.setAttribute("aria-current", "page");
    root.append(link);
  }
  root.append(document.createElement("i"));
  const buttons = WAYS.map(([way, name, title]) => {
    const button = Object.assign(document.createElement("button"), { textContent: name, title });
    button.onclick = () => choose(way);
    root.append(button);
    return button;
  });
  function choose(way) {
    localStorage.setItem("sample-leaves", way);
    document.documentElement.dataset.leaves = way;
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(WAYS[i][0] === way)));
  }
  choose(kept());
  document.documentElement.append(root);
}

/**
 * Both pages are made before anyone sees one: a browser that asks while the
 * first is still being made can be left waiting for half a script.
 */
let ready = false;
async function warm() {
  for (const path of ["/hub", "/partners", "/hub"]) {
    for (;;) {
      try {
        const page = await fetch(`http://localhost:${WEB_PORT}${path}`);
        await page.text();
        if (page.ok) break;
      } catch {
        // Not up yet.
      }
      await new Promise((again) => setTimeout(again, 300));
    }
  }
  ready = true;
  console.log(`  Ready: http://localhost:${PORT}\n`);
}
const starting = (response) => {
  response.writeHead(503, { "Content-Type": "text/html", Refresh: "1" });
  response.end("Starting\u2026");
};

const server = createServer((request, response) => {
  const { pathname } = new URL(request.url, "http://localhost");
  if (pathname === "/") return response.writeHead(302, { Location: "/hub" }).end();
  if (pathname.startsWith("/api/")) {
    const answer = ANSWERS[pathname.slice(4)];
    response.writeHead(answer ? 200 : 404, { "Content-Type": "application/json" });
    return response.end(JSON.stringify(answer ?? { detail: "Not in the sample" }));
  }
  if (!ready) return starting(response);
  const headers = { ...request.headers, "accept-encoding": "identity" };
  const asked = forward(
    { port: WEB_PORT, host: "localhost", method: request.method, path: request.url, headers },
    (answer) => {
      const page = answer.headers["content-type"]?.startsWith("text/html");
      if (page) delete answer.headers["content-length"];
      response.writeHead(answer.statusCode, answer.headers);
      answer.on("error", () => response.destroy());
      answer.pipe(response, { end: !page });
      // After React has the page, so the bar is no part of it.
      if (page) {
        answer.on("end", () =>
          response.end(`<script>addEventListener("load",()=>setTimeout(${bar},300))</script>`),
        );
      }
    },
  );
  asked.on("error", () => (response.headersSent ? response.destroy() : starting(response)));
  request.pipe(asked);
});
// The web app's own live reload.
server.on("upgrade", (request, socket, head) => {
  const web = connect(WEB_PORT, "localhost", () => {
    const lines = Object.entries(request.headers).map(([name, value]) => `${name}: ${value}`);
    web.write(`${request.method} ${request.url} HTTP/1.1\r\n${lines.join("\r\n")}\r\n\r\n`);
    web.write(head);
    web.pipe(socket).pipe(web);
  });
  web.on("error", () => socket.destroy());
  socket.on("error", () => web.destroy());
});
server.on("error", (error) => {
  console.error(
    error.code === "EADDRINUSE"
      ? `Port ${PORT} is in use. Is the sample already running? Try http://localhost:${PORT}`
      : error.message,
  );
  process.exit(1);
});

server.listen(PORT, "127.0.0.1", () => {
  const web = join(dirname(fileURLToPath(import.meta.url)), "..", "web");
  const next = join(web, "node_modules", "next", "dist", "bin", "next");
  const how = args.includes("--built") ? "start" : "dev";
  const child = spawn(process.execPath, [next, how, "-p", String(WEB_PORT)], {
    cwd: web,
    stdio: ["ignore", "ignore", "inherit"],
    env: { ...process.env, NEXT_PUBLIC_API_URL: "/api", DIADI_BACKEND_URL: "" },
  });
  child.on("exit", (code) => process.exit(code ?? 0));
  process.on("exit", () => child.kill());
  for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => process.exit(0));
  console.log(`\n  Sample data (${amount}). Getting both pages ready. Ctrl+C stops it.`);
  warm();
});
