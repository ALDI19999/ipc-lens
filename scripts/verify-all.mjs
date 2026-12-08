#!/usr/bin/env node
/**
 * Muse Sholeh v2.0 — Node.js 18+ Zero-Dependency Parity Verifier
 * Use when running inside pure Node/JS/TS workspaces without Python.
 */
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { execSync } from "node:child_process";

const args = process.argv.slice(2);
const getArg = (flag, fallback = null) => {
  const i = args.indexOf(flag);
  return i >= 0 && args[i + 1] ? args[i + 1] : fallback;
};
const offline = args.includes("--offline");
const cfgPath = getArg("--config", "configs/mission-crowd-call-reddit.json");
const regPath = getArg("--regressions", "configs/regressions.json");
const outPath = getArg("--out", "receipts/last-verify-receipt.json");

const BASE58_RE = /^[1-9A-HJ-NP-Za-km-z]{80,96}$/;
const BAD_SIGNATURES = [
  "DEPLOYMENT_PAUSED",
  "503 Service Unavailable",
  "Application error: a client-side exception",
  "This page could not be found",
];

function parseUtc(iso) {
  if (!iso || !iso.endsWith("Z")) throw new Error(`Timestamp wajib UTC berakhiran Z: ${iso}`);
  return new Date(iso);
}

function fmtWib(date) {
  const d = new Date(date.getTime() + 7 * 3600 * 1000);
  return d.toISOString().replace("T", " ").slice(0, 19) + " WIB";
}

function gitHead() {
  try {
    return execSync("git rev-parse --short HEAD", { stdio: ["ignore", "pipe", "ignore"] })
      .toString()
      .trim();
  } catch {
    return "NO_GIT";
  }
}

async function checkUrl(item) {
  const expected = item.expectedStatus ?? 200;
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 12000);
    const res = await fetch(item.url, {
      headers: { "User-Agent": "MuseSholeh-Verifier/2.0", "Cache-Control": "no-cache" },
      signal: ctrl.signal,
    });
    clearTimeout(timer);
    const body = (await res.text()).slice(0, 32768);
    const badHits = BAD_SIGNATURES.filter((s) => body.toLowerCase().includes(s.toLowerCase()));
    const ok = res.status === expected && badHits.length === 0;
    return {
      name: `URL:${item.name || item.url}`,
      ok,
      detail: `HTTP ${res.status}${badHits.length ? " | BAD_BODY: " + badHits.join(", ") : ""}`,
    };
  } catch (err) {
    return { name: `URL:${item.name || item.url}`, ok: false, detail: `ERROR: ${err.message}` };
  }
}

async function main() {
  const cfg = JSON.parse(fs.readFileSync(cfgPath, "utf8"));
  const reg = fs.existsSync(regPath) ? JSON.parse(fs.readFileSync(regPath, "utf8")) : { rules: [] };
  const now = new Date();
  const checks = [];
  const warnings = [];

  const deadline = parseUtc(cfg.deadlineUtc);
  const codeFreeze = parseUtc(cfg.codeFreezeUtc || new Date(deadline - 2 * 3600e3).toISOString());
  const editFreeze = parseUtc(cfg.editFreezeUtc || new Date(deadline - 15 * 60e3).toISOString());
  const minsLeft = Math.floor((deadline - now) / 60000);
  const phase =
    now >= deadline ? "CLOSED" : now >= editFreeze ? "EDIT_FREEZE" : now >= codeFreeze ? "CODE_FREEZE" : "BUILD";

  checks.push({
    name: "DEADLINE_DUAL_TZ",
    ok: codeFreeze < editFreeze && editFreeze <= deadline,
    detail: `phase=${phase} | sisa=${minsLeft}m | deadline=${fmtWib(deadline)} (${cfg.deadlineUtc})`,
  });

  const rollback = String(cfg.rollbackCommit || "").trim();
  checks.push({
    name: "ROLLBACK_COMMIT_LOCKED",
    ok: Boolean(rollback) && !rollback.startsWith("TODO"),
    detail: `rollbackCommit=${rollback || "MISSING"}`,
  });

  if (offline) {
    warnings.push(`[UNVERIFIED] Offline mode: ${(cfg.urls || []).length} URL dilewati.`);
  } else {
    for (const item of cfg.urls || []) {
      checks.push(await checkUrl(item));
    }
  }

  const reqTokens = cfg.sync?.requiredTokens || [];
  const forbidTokens = cfg.sync?.forbiddenTokens || [];
  for (const surf of cfg.sync?.surfaces || []) {
    if (!fs.existsSync(surf.path)) {
      if (surf.optional) warnings.push(`[UNVERIFIED] Surface opsional hilang: ${surf.path}`);
      else checks.push({ name: `SURFACE:${surf.name || surf.path}`, ok: false, detail: `File hilang: ${surf.path}` });
      continue;
    }
    const text = fs.readFileSync(surf.path, "utf8");
    const missing = [...reqTokens, ...(surf.requiredTokens || [])].filter((t) => !text.includes(t));
    const bad = forbidTokens.filter((reStr) => new RegExp(reStr, "i").test(text));
    for (const r of reg.rules || []) {
      if (r.enabled !== false && r.forbidRegex && new RegExp(r.forbidRegex, "i").test(text)) {
        bad.push(`${r.id}:${r.forbidRegex}`);
      }
    }
    const overMax = surf.maxChars && text.length > surf.maxChars ? `len=${text.length}>max=${surf.maxChars}` : null;
    checks.push({
      name: `SURFACE:${surf.name || surf.path}`,
      ok: missing.length === 0 && bad.length === 0 && !overMax,
      detail: `chars=${text.length}${missing.length ? " | MISSING=" + JSON.stringify(missing) : ""}${bad.length ? " | FORBIDDEN=" + JSON.stringify(bad) : ""}${overMax ? " | " + overMax : ""}`,
    });
  }

  for (const p of cfg.proofs || []) {
    const val = String(p.value || "").trim();
    const ok =
      Boolean(val) &&
      !val.startsWith("TODO") &&
      (p.type === "solana_tx" ? BASE58_RE.test(val) : p.type === "url" ? val.startsWith("https://") : true);
    checks.push({ name: `PROOF:${p.name || p.type}`, ok, detail: `type=${p.type} len=${val.length} valid=${ok}` });
  }

  const passed = checks.filter((c) => c.ok).length;
  const failed = checks.length - passed;
  const verdict = failed === 0 ? "GO" : "NO-GO";
  const payload = {
    mission: cfg.missionName || path.basename(cfgPath),
    timestamp_utc_iso: now.toISOString(),
    timestamp_wib: fmtWib(now),
    phase,
    git_head: gitHead(),
    summary: { total: checks.length, passed, failed },
    verdict,
    warnings,
    checks,
  };
  payload.receipt_sha256 = crypto.createHash("sha256").update(JSON.stringify(payload)).digest("hex").slice(0, 16);

  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, JSON.stringify(payload, null, 2) + "\n");

  console.log(`MUSE SHOLEH v2.0 (Node) | ${payload.mission} | Receipt: ${payload.receipt_sha256}`);
  for (const c of checks) console.log(`[${c.ok ? "PASS" : "FAIL"}] ${c.name}: ${c.detail}`);
  for (const w of warnings) console.log(`[WARN] ${w}`);
  console.log(`STATUS AKHIR: ${verdict} (${passed}/${checks.length} lulus)`);
  process.exit(verdict === "GO" ? 0 : 1);
}

main();
