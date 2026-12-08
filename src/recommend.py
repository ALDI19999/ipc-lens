#!/usr/bin/env python3
"""src/recommend.py — patch recommender: AI drafting + rule-based offline fallback.

Design (DESAIN-IPCLENS.md §4.2/§6 + README "What's next"):
- The deterministic detector is the ONLY source of findings. The drafter
  never changes a finding; it only writes the finding's `recommendation`
  (action + optional patch_diff). `verification_status` stays
  "unverified" until the before/after trace-diff gate runs.
- `RuleBasedDrafter` returns the offline templates already shipped in
  report.py (source "rule_based_offline").
- `OpenAIDrafter` calls any OpenAI-compatible chat-completions endpoint
  (env IPCLENS_LLM_BASE_URL / IPCLENS_LLM_API_KEY / IPCLENS_LLM_MODEL,
  or the --drafter-* CLI flags). The model receives ONLY the finding's
  structured evidence and must answer with a single JSON object
  {"action": ..., "patch_diff": ... | null}. On any failure (no endpoint,
  timeout, HTTP error, malformed JSON, failed validation) the caller falls
  back to the rule-based template and labels the recommendation
  "ai_drafted_fallback_rule_based" — the fallback is explicit, never silent.
- No API key is ever printed or logged. No redirects are followed.
  The key travels only as a Bearer header to the configured endpoint.
"""

import json
import os
import urllib.error
import urllib.request

RULE_BASED_SOURCE = "rule_based_offline"
AI_SOURCE = "ai_drafted"
AI_FALLBACK_SOURCE = "ai_drafted_fallback_rule_based"

DEFAULT_TIMEOUT = 60
DEFAULT_MAX_TOKENS = 1024


class DrafterError(Exception):
    """The AI drafter could not produce a recommendation."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise DrafterError("redirect refused, verify the endpoint")


SYSTEM_PROMPT = (
    "You draft a minimal source-code patch recommendation for a QNX 8.0 "
    "real-time system, from kernel-trace evidence found by a deterministic "
    "analyzer. Answer with ONE JSON object only, no other text: "
    '{"action": "<one or two sentences: what to change and why>", '
    '"patch_diff": "<unified diff of the minimal change, or null>"} '
    "Rules: propose ONLY a change the evidence supports; the patch must "
    "touch the server process named in the evidence, never the kernel. "
    "If the evidence does not identify a concrete code location, set "
    "patch_diff to null and say so in the action. Never invent file "
    "names, function names, line numbers, or measured values. Never "
    "claim the fix is verified: verification happens separately by "
    "re-capturing a trace."
)


def build_draft_prompt(finding):
    """Build the (system, user) prompt for one finding's evidence."""
    rec = finding.get("recommendation", {})
    evidence = {
        "kind": finding.get("kind"),
        "severity": finding.get("severity"),
        "confidence": finding.get("confidence"),
        "suspected_root_cause": finding.get("suspected_root_cause"),
        "causal_chain": finding.get("causal_chain"),
        "participants": finding.get("participants"),
        "time_window": finding.get("time_window"),
        "fixed_priority_suspect": finding.get("fixed_priority_suspect"),
        "client_priority": finding.get("client_priority"),
        "server_base_priority": finding.get("server_base_priority"),
        "server_max_priority_running": finding.get(
            "server_max_priority_running"),
        "inheritance_observed": finding.get("inheritance_observed"),
        "rule_based_action": rec.get("action"),
        "rule_based_patch_diff": rec.get("patch_diff"),
    }
    user = (
        "Draft a patch recommendation for this finding. The rule-based "
        "offline template is included for reference; improve on it only "
        "where the evidence justifies a more precise change.\n\n"
        "Detector note: when fixed_priority_suspect is true, the detector "
        "observed the documented _NTO_CHF_FIXED_PRIORITY signature "
        "(design §4.2): the server's maximum running priority never "
        "exceeded its base priority while a higher-priority client waited "
        "and medium-priority threads preempted it. The canonical fix for "
        "that signature is removing the flag from ChannelCreate(); confirm "
        "it fits this finding's evidence before prescribing it.\n\n"
        + json.dumps(evidence, indent=2, default=str)
    )
    return SYSTEM_PROMPT, user


def _parse_draft_reply(text):
    """Parse the model's reply into (action, patch_diff); raise DrafterError."""
    raw = (text or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise DrafterError(f"model reply is not JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise DrafterError("model reply is not a JSON object")
    action = obj.get("action")
    patch_diff = obj.get("patch_diff")
    if not isinstance(action, str) or not action.strip():
        raise DrafterError("model reply has no usable 'action' string")
    if patch_diff is not None and not isinstance(patch_diff, str):
        raise DrafterError("model reply 'patch_diff' is not a string or null")
    return action.strip(), patch_diff


class OpenAIDrafter:
    """AI drafter over any OpenAI-compatible chat-completions endpoint."""

    def __init__(self, base_url, api_key, model, timeout=DEFAULT_TIMEOUT,
                 max_tokens=DEFAULT_MAX_TOKENS):
        if not base_url or not str(base_url).strip():
            raise DrafterError(
                "no LLM endpoint: set IPCLENS_LLM_BASE_URL or "
                "--drafter-endpoint")
        if not api_key or not str(api_key).strip():
            raise DrafterError(
                "no LLM API key: set IPCLENS_LLM_API_KEY")
        if not model or not str(model).strip():
            raise DrafterError(
                "no LLM model: set IPCLENS_LLM_MODEL or --drafter-model")
        self.base_url = str(base_url).rstrip("/")
        self.api_key = api_key  # never logged; Bearer header only
        self.model = str(model)
        self.timeout = timeout
        self.max_tokens = max_tokens

    def draft(self, finding):
        system, user = build_draft_prompt(finding)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,
            "max_tokens": self.max_tokens,
        }
        url = self.base_url + "/chat/completions"
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + str(self.api_key)},
            method="POST")
        try:
            with urllib.request.build_opener(_NoRedirect()).open(
                    request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise DrafterError(f"LLM endpoint HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise DrafterError(f"LLM endpoint unreachable: {exc}") from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise DrafterError(f"LLM endpoint bad response: {exc}") from exc
        try:
            text = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise DrafterError("LLM response has no choices[0].message.content") from exc
        action, patch_diff = _parse_draft_reply(text)
        out = {
            "source": AI_SOURCE,
            "action": action,
            "patch_diff": patch_diff,
            "verification_status": "unverified",
            "model": self.model,
        }
        usage = body.get("usage")
        if isinstance(usage, dict):
            out["usage"] = {
                k: usage[k] for k in
                ("prompt_tokens", "completion_tokens", "total_tokens")
                if isinstance(usage.get(k), int)
            }
        return out


def resolve_drafter(mode, endpoint=None, model=None, api_key=None,
                    timeout=DEFAULT_TIMEOUT):
    """Resolve a drafter from mode + flags/env.

    mode "rule_based" -> None (offline templates only).
    mode "ai"         -> OpenAIDrafter, or raise DrafterError if unconfigured.
    mode "auto"       -> OpenAIDrafter if endpoint+key are set, else None.
    """
    if mode in (None, "rule_based"):
        return None
    if mode not in ("ai", "auto"):
        raise DrafterError(f"unknown drafter mode: {mode!r}")
    base_url = endpoint or os.environ.get("IPCLENS_LLM_BASE_URL")
    key = api_key or os.environ.get("IPCLENS_LLM_API_KEY")
    name = model or os.environ.get("IPCLENS_LLM_MODEL")
    try:
        max_tokens = int(os.environ.get("IPCLENS_LLM_MAX_TOKENS", "") or 0)
    except ValueError:
        max_tokens = 0
    kwargs = {"timeout": timeout}
    if max_tokens > 0:
        kwargs["max_tokens"] = max_tokens
    if mode == "ai":
        return OpenAIDrafter(base_url, key, name, **kwargs)
    if base_url and key and name:
        return OpenAIDrafter(base_url, key, name, **kwargs)
    return None


def draft_recommendations(report, drafter):
    """Apply a drafter to every finding's recommendation in place.

    Returns {"ai_drafted": n, "fallback": n, "rule_based": n}.
    Findings themselves are never touched; only `recommendation` changes,
    and a failed AI draft keeps the rule-based text with the fallback
    source label so the downgrade is explicit.
    """
    stats = {"ai_drafted": 0, "fallback": 0, "rule_based": 0}
    if drafter is None:
        for f in report.get("findings", []):
            if "recommendation" in f:
                stats["rule_based"] += 1
        return stats
    for f in report.get("findings", []):
        rec = f.get("recommendation")
        if rec is None:
            continue
        try:
            f["recommendation"] = drafter.draft(f)
            stats["ai_drafted"] += 1
        except DrafterError:
            rec["source"] = AI_FALLBACK_SOURCE
            stats["fallback"] += 1
    return stats
