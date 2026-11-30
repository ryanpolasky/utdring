#!/usr/bin/env node
// Checks only the sites a PR adds to the ring and writes a PR comment body.

import { appendFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { checkSite, formatUrl, parseWebringData } from "./check-webring.mjs";

const argv = process.argv.slice(2);
const arg = (name) => {
  const i = argv.indexOf(name);
  return i === -1 ? null : argv[i + 1];
};

const basePath = arg("--base") ?? "index.html";
const headPath = arg("--head");
const outPath = arg("--out");
if (!headPath || !outPath) {
  console.error("usage: node scripts/check-pr-embed.mjs --base index.html --head pr-index.html --out comment.md");
  process.exit(2);
}

const output = (name, value) => {
  if (process.env.GITHUB_OUTPUT) appendFileSync(process.env.GITHUB_OUTPUT, `${name}=${value}\n`);
};

const esc = (value) => String(value ?? "").replace(/\|/g, "\\|");
const key = (url) => formatUrl(url ?? "").toLowerCase();
const ICON = { ok: "✅", warn: "⚠️", fail: "❌" };

function writeComment(lines, state) {
  mkdirSync(path.dirname(outPath), { recursive: true });
  writeFileSync(outPath, lines.join("\n") + "\n");
  output("state", state);
  console.log(`embed check: ${state}`);
}

const baseHtml = readFileSync(basePath, "utf8");
const headHtml = readFileSync(headPath, "utf8");
const baseSites = parseWebringData(baseHtml);

let headSites;
try {
  headSites = parseWebringData(headHtml);
} catch (err) {
  writeComment([
    "<!-- utdring-embed-check -->",
    "hey we don't see it, can you specify where it is?",
    "",
    `❌ also, the updated \`webringData\` in \`index.html\` couldn't be parsed: ${err.message}`,
  ], "missing");
  process.exit(0);
}

const baseUrls = new Set(baseSites.map((site) => key(site.website)));
const added = headSites.filter((site) => site.website && !baseUrls.has(key(site.website)));

if (!added.length) {
  output("state", "skipped");
  console.log("embed check: no newly added sites");
  process.exit(0);
}

const ring = [...baseSites, ...headSites];
const results = await Promise.all(added.map(async (site) => ({ site, ...(await checkSite(site, ring)) })));
const allOk = results.every((result) => result.level === "ok");

const lines = [
  "<!-- utdring-embed-check -->",
  allOk ? "hey we see it! lgtm! ✅" : "hey we don't see it, can you specify where it is?",
  "",
];

for (const result of results) {
  const detail = result.level === "ok" ? "widget verified" : result.note ?? "couldn't verify the widget";
  const status = result.status ? ` (HTTP ${result.status})` : "";
  lines.push(`- ${ICON[result.level]} **${esc(result.site.name)}** — [${esc(formatUrl(result.site.website))}](${result.site.website}): ${esc(detail)}${status}`);
}

if (!allOk) {
  lines.push("", "if it lives somewhere other than the homepage html/js bundle, drop the path here and we'll re-check it.");
}

writeComment(lines, allOk ? "ok" : "missing");
