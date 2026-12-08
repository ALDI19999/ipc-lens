# AI-drafter live demo — run record

Recorded by the demo driver; the API key never appears here (surrogate-only credential flow).

```json
{
  "started_utc": "2026-12-07T21:30:18.876826+00:00",
  "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
  "endpoint_host": "integrate.api.nvidia.com",
  "trace": "traces/bench/deadlock.kev",
  "finding_id": "IPCLENS-DL-001",
  "finding_kind": "ipc_deadlock",
  "recommendation_source": "ai_drafted",
  "recommendation_action": "The trace reveals a cyclic IPC wait between tmp/bench_deadlock PID 1249304 (REPLY-blocked) and PID 1249305 (SEND-blocked); breaking this requires the server process to restructure its IPC path using timed sends or global message-ordering so no leg blocks indefinitely, though the trace does not resolve to specific source files, functions, or line numbers.",
  "recommendation_patch_diff": null,
  "usage": {
    "prompt_tokens": 917,
    "completion_tokens": 2368,
    "total_tokens": 3285
  },
  "drafter_stats": {
    "ai_drafted": 1,
    "fallback": 0,
    "rule_based": 0
  }
}
```
