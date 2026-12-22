/**
 * Home with made-up people and days, to look at its graph by hand. Nothing
 * here is anyone's data, and neither a backend nor a key is needed.
 *
 *   node e2e/sample_home.mjs          many people, most days in touch
 *   node e2e/sample_home.mjs few      two people, a day here and there
 *   node e2e/sample_home.mjs one      a single day
 *   node e2e/sample_home.mjs none     somebody added, nothing kept yet
 *
 * Then open http://localhost:3210/hub. Add --api-only to leave out the web app.
 */
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const WEB_PORT = 3210;
const API_PORT = 7214;
const TONES = ["strained", "needs_care", "steady", "flourishing"];
const NAMES = ["Juniper", "Marlow", "Tamsin", "Orrin", "Wren", "Isolde", "Caspian", "Linnea", "Bram"];

const args = process.argv.slice(2);
const amount = args.find((arg) => !arg.startsWith("--")) ?? "many";
const count = { many: 9, few: 2, one: 1, none: 1 }[amount];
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
const partners = NAMES.slice(0, count).map((name, i) => ({
  id: `sample-${i}`,
  name,
  relationship_context: "",
  talk_count: 0,
  health: health(["steady", "flourishing", "needs_care", "strained", "too_early"][i % 5]),
  you_remember: false,
  remembered_talks: 0,
  unread_follow_ups: 0,
  tags: [["Family", "Friend", "Professional"][i % 3]],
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
  "/people/changes": { stamp: "sample" },
  "/me/recording-deletions": { waiting: 0, not_found: 0 },
  "/auth/me": { signed_in: true, name: "Sample Person", email: null, sign_in_available: true },
};

createServer((request, response) => {
  const { pathname } = new URL(request.url, "http://localhost");
  const answer = ANSWERS[pathname];
  response.writeHead(request.method === "OPTIONS" ? 204 : answer ? 200 : 404, {
    "Access-Control-Allow-Origin": request.headers.origin ?? "*",
    "Access-Control-Allow-Credentials": "true",
    "Access-Control-Allow-Headers": "content-type",
    "Access-Control-Allow-Methods": "GET, POST, PATCH, PUT, DELETE",
    "Content-Type": "application/json",
  });
  response.end(
    request.method === "OPTIONS" ? "" : JSON.stringify(answer ?? { detail: "Not in the sample" }),
  );
}).listen(API_PORT, "127.0.0.1");

if (!args.includes("--api-only")) {
  const web = join(dirname(fileURLToPath(import.meta.url)), "..", "web");
  console.log(`\n  Sample data (${amount}): open http://localhost:${WEB_PORT}/hub\n`);
  const next = join(web, "node_modules", "next", "dist", "bin", "next");
  spawn(process.execPath, [next, "dev", "-p", String(WEB_PORT)], {
    cwd: web,
    stdio: "inherit",
    env: { ...process.env, NEXT_PUBLIC_API_URL: `http://127.0.0.1:${API_PORT}` },
  }).on("exit", (code) => process.exit(code ?? 0));
}
