# src/ — analyzer core

Modules (design: `../../DESAIN-IPCLENS.md`):

- `waitfor.py` — **built** (7 Des): wait-for model from COMM + PR_TH
  events (client → server edges with SEND/REPLY block kind, rcvid tid
  cross-check, per-thread state timeline with priorities, process/thread
  names). See the module docstring for the correlation rules and the
  index-order vs per-CPU clock-skew policy.
- `detect.py` — **built** (7 Des): deterministic detectors — Tarjan SCC
  deadlock over time-overlapping edges (§4.1, incl. the process-level
  closure for structurally unresolvable legs, labelled
  `level: process`), priority inversion incl. the
  `_NTO_CHF_FIXED_PRIORITY` observable signature (§4.2), APS
  evaluation (§4.3, measured: census of the APS event family —
  APS_BNKR events are findings, an all-zero census is a measured
  `not_present`, never an unevaluated skip).
- `report.py` — **built** (7 Des): text + JSON findings (design §5) and
  SARIF 2.1.0 export; deadlock findings carry `cycle_level`
  (thread/process) with confidence stated accordingly.
- `swimlane.py` — **built** (7 Des): thread-state swimlane timeline
  (design §8.1) from the same model — per-thread state segments +
  process pseudo-lanes + IPC dependency arrows; text rendering and a
  static HTML/SVG page; `--focus` floats finding participants to the
  top lanes.
- `recommend.py` — **built** (8 Des): patch recommender: AI drafting via
  any OpenAI-compatible chat-completions endpoint (`--drafter ai|auto`,
  env `IPCLENS_LLM_BASE_URL` / `IPCLENS_LLM_API_KEY` /
  `IPCLENS_LLM_MODEL`) + rule-based offline fallback. The drafter only
  rewrites a finding's `recommendation`; findings and the deterministic
  verification gate are untouched. A failed AI draft keeps the rule-based
  text with source `ai_drafted_fallback_rule_based` (explicit, never
  silent). See `tests/test_recommend.py` (stub-server unit tests) and the
  recorded live run in `bench/logs/ai-drafter-demo.log`.

The on-target companion (design §8.2/§8.3) lives in `../agent/`:
the `/dev/ipcctl` marker agent, the procmgr_ability() negative test,
and the compiled secpol policy.

The parser lives in `tools/kevparse.py` (now with KERCALL name/flag
decode, combined-event merging, and PR_TH process/thread-name decode)
and everything is verified against a genuine capture plus the SDP host
traceprinter (`make test-host`).
