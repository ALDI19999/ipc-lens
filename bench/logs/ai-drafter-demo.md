# AI-drafter live demo — run record

Recorded by the demo driver; the API key never appears here (surrogate-only credential flow).

```json
{
  "started_utc": "2026-12-07T21:31:12.416473+00:00",
  "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
  "endpoint_host": "integrate.api.nvidia.com",
  "trace": "traces/bench/inversion-fixed.kev",
  "finding_id": "IPCLENS-PI-001",
  "finding_kind": "priority_inversion",
  "recommendation_source": "ai_drafted",
  "recommendation_action": "The kernel-trace evidence shows the server (pid 1429530) running at its base priority of 10 while a higher-priority client (30) waited, with medium-priority threads preempting it \u2014 the signature of disabled priority inheritance. However, QNX channel creation flags are not recorded in the trace stream, so the presence of _NTO_CHF_FIXED_PRIORITY cannot be confirmed from this evidence alone; the server process tmp/bench_inversion should be reviewed to remove the flag from its ChannelCreate() call, or to bound medium-priority work, to restore priority inheritance.",
  "recommendation_patch_diff": null,
  "usage": {
    "prompt_tokens": 1578,
    "completion_tokens": 2581,
    "total_tokens": 4159
  },
  "drafter_stats": {
    "ai_drafted": 1,
    "fallback": 0,
    "rule_based": 0
  }
}
```
