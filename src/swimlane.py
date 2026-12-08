#!/usr/bin/env python3
"""swimlane.py — thread-state swimlane timeline for IPC Lens (design §8.1).

Renders, from the same wait-for model the detectors use (src/waitfor.py):

  * one lane per thread, segmented by the thread's kernel-recorded state
    (RUNNING / READY / SEND-blocked / RECEIVE-blocked / REPLY-blocked / …),
  * one pseudo-lane per server *process* whose serving thread stayed
    unresolved (the process-level edge targets of design §4.1),
  * IPC dependency arrows from each wait-for edge: drawn at the edge's
    opening record index, from the blocked client's lane to the server
    thread/process lane, labelled with the block kind.

The horizontal axis is the tracelogger record index — the causal order
the model is built on (design §3). Per-CPU cycle timestamps can skew
across CPUs, so index space is the honest axis; cycle durations are
printed next to arrows only where WaitForEdge.duration_reliable holds.

Outputs: a text rendering (terminal-friendly, run-length lanes) and a
static HTML file (inline SVG, no JavaScript, no external assets).

Usage:
    python3 src/swimlane.py TRACE.kev [--html out.html] [--out out.txt]
                                      [--max-lanes N] [--focus]

--focus runs the detectors first and floats every thread that takes
part in a finding (deadlock cycle members, inversion client/server/
medium threads) to the top of the lane order.
"""

from __future__ import annotations

import html
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
sys.path.insert(0, os.path.dirname(__file__))

import kevparse  # noqa: E402
from waitfor import build_model  # noqa: E402

# State -> (text glyph, svg colour). States not listed fall back to the
# first letter of the state name and a neutral grey.
STATE_STYLE = {
    "RUNNING": ("R", "#2e9e5b"),
    "READY": (".", "#bcd8c4"),
    "SEND": ("S", "#e8a13a"),
    "RECEIVE": ("V", "#7f9fb8"),
    "REPLY": ("P", "#d95f4b"),
    "DEAD": ("x", "#444444"),
}
FALLBACK_STYLE = ("?", "#c9c9c9")
PROCESS_STYLE = ("=", "#e4e0f0")


def _segments_for(model, thread):
    """State segments for one thread: [{index_start, index_end, state,
    state_name}] covering [first transition, trace end] contiguously."""
    trans = model.transitions_of(thread)
    segs = []
    for i, t in enumerate(trans):
        end = trans[i + 1].index if i + 1 < len(trans) else model.trace_end_index + 1
        segs.append({
            "index_start": t.index,
            "index_end": end,
            "state": t.state,
            "state_name": t.state_name,
        })
    return segs


def _blocked_records(model, thread):
    """Total record span a thread spent in SEND/RECEIVE/REPLY states."""
    total = 0
    for s in _segments_for(model, thread):
        if s["state_name"] in ("SEND", "RECEIVE", "REPLY"):
            total += s["index_end"] - s["index_start"]
    return total


def build_swimlane(model, max_lanes=32, focus_threads=()):
    """Build the swimlane structure from a waitfor.Model.

    Returns a dict: {lanes, arrows, threads_total, lanes_omitted,
    index_min, index_max}. Each lane: {node, label, process_level,
    segments}. Each arrow mirrors one WaitForEdge.
    """
    threads = model.threads()
    focus = [tuple(t) for t in focus_threads]

    def sort_key(th):
        return (th not in focus,
                -_blocked_records(model, th),
                -len(model.transitions_of(th)),
                th)

    ordered = sorted(threads, key=sort_key)
    kept = ordered[:max_lanes]
    omitted = len(ordered) - len(kept)

    # Process pseudo-lanes for unresolved server targets of kept clients
    # (and for any edge whose target process lane a reader needs).
    proc_nodes = []
    for e in model.edges:
        node = e.server_node
        if node[1] is None and node not in proc_nodes:
            proc_nodes.append(node)

    lanes = []
    for th in kept:
        name = model.name_of(th)
        label = f"{th[0]}:{th[1]}" + (f" {name}" if name else "")
        lanes.append({
            "node": th,
            "label": label,
            "process_level": False,
            "segments": _segments_for(model, th),
        })
    for node in sorted(proc_nodes):
        name = model.proc_names.get(node[0])
        label = f"{node[0]}:*" + (f" {name}" if name else "") + " (process)"
        lanes.append({
            "node": node,
            "label": label,
            "process_level": True,
            "segments": [{
                "index_start": 0,
                "index_end": model.trace_end_index + 1,
                "state": -1,
                "state_name": "PROCESS",
            }],
        })

    arrows = []
    for e in model.edges:
        dur = e.duration_cycles(model.trace_end_cycles)
        arrows.append({
            "client": e.client,
            "target": e.server_node,
            "kind": e.kind,
            "start_index": e.start_index,
            "end_index": e.end_index,
            "rcvid": e.rcvid,
            "duration_cycles": dur,
            "open_at_eof": e.t_end is None,
        })

    idx_min = min((t.index for t in model.transitions), default=0)
    return {
        "lanes": lanes,
        "arrows": arrows,
        "threads_total": len(threads),
        "lanes_omitted": omitted,
        "index_min": idx_min,
        "index_max": model.trace_end_index,
    }


# ---------------------------------------------------------------------------
# Text rendering
# ---------------------------------------------------------------------------

def _glyph(state_name):
    return STATE_STYLE.get(state_name, (state_name[:1] or "?", ""))[0]


def render_text(sw, trace_name, cycles_per_sec=0, width=100):
    lines = []
    lines.append(f"IPC Lens swimlane — {trace_name}")
    lines.append(
        f"records {sw['index_min']}..{sw['index_max']}  "
        f"lanes {len(sw['lanes'])} of {sw['threads_total']} threads"
        + (f" (+{sw['lanes_omitted']} omitted, busiest kept)"
           if sw["lanes_omitted"] else "")
        + f"  arrows {len(sw['arrows'])}")
    lines.append("legend: R=RUNNING .=READY S=SEND-blocked V=RECEIVE-blocked "
                 "P=REPLY-blocked ==process lane, other states: first letter")
    lines.append("")
    span = max(1, sw["index_max"] - sw["index_min"] + 1)
    label_w = max((len(l["label"]) for l in sw["lanes"]), default=8)
    for lane in sw["lanes"]:
        chars = [" "] * width
        for s in lane["segments"]:
            a = int((s["index_start"] - sw["index_min"]) / span * width)
            b = int((s["index_end"] - sw["index_min"]) / span * width)
            g = PROCESS_STYLE[0] if lane["process_level"] else _glyph(s["state_name"])
            for x in range(max(0, a), min(width, max(b, a + 1))):
                chars[x] = g
        lines.append(f"{lane['label']:<{label_w}} |{''.join(chars)}|")
    lines.append("")
    lines.append("IPC dependency arrows (at opening record index):")
    for a in sw["arrows"]:
        dur = ""
        if a["duration_cycles"] is not None and cycles_per_sec:
            dur = f" blocked {a['duration_cycles'] / cycles_per_sec * 1000:.3f} ms"
        elif a["open_at_eof"]:
            dur = " still blocked at EOF"
        tgt = f"{a['target'][0]}:{a['target'][1] if a['target'][1] is not None else '*'}"
        lines.append(
            f"  @{a['start_index']:>7}  {a['client'][0]}:{a['client'][1]} "
            f"--{a['kind']}--> {tgt}{dur}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# HTML/SVG rendering
# ---------------------------------------------------------------------------

def render_html(sw, trace_name, cycles_per_sec=0):
    W, LH, PAD_L, PAD_T = 1120, 20, 210, 46
    plot_w = W - PAD_L - 16
    n = len(sw["lanes"])
    H = PAD_T + n * LH + 30
    span = max(1, sw["index_max"] - sw["index_min"] + 1)

    def x(idx):
        return PAD_L + (idx - sw["index_min"]) / span * plot_w

    lane_y = {lane["node"]: PAD_T + i * LH for i, lane in enumerate(sw["lanes"])}
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f"<title>IPC Lens swimlane — {html.escape(trace_name)}</title>",
        "<style>body{font-family:ui-monospace,Menlo,Consolas,monospace;"
        "background:#fff;color:#222}text{font-size:10px}</style></head><body>",
        f"<h3>IPC Lens swimlane — {html.escape(trace_name)}</h3>",
        f"<p>records {sw['index_min']}..{sw['index_max']} &middot; "
        f"{len(sw['lanes'])} of {sw['threads_total']} thread lanes"
        + (f" (+{sw['lanes_omitted']} omitted, busiest kept)"
           if sw["lanes_omitted"] else "")
        + f" &middot; {len(sw['arrows'])} IPC arrows. "
        "X axis = tracelogger record index (causal order).</p>",
        f'<svg width="{W}" height="{H}" xmlns="http://www.w3.org/2000/svg">',
    ]
    # axis ticks: 5 divisions in index space
    for k in range(6):
        idx = sw["index_min"] + span * k // 5
        parts.append(
            f'<line x1="{x(idx):.1f}" y1="{PAD_T - 6}" x2="{x(idx):.1f}" '
            f'y2="{PAD_T + n * LH}" stroke="#ddd"/>'
            f'<text x="{x(idx):.1f}" y="{PAD_T - 10}">{idx}</text>')
    for lane in sw["lanes"]:
        y = lane_y[lane["node"]]
        parts.append(
            f'<text x="4" y="{y + LH - 6}">{html.escape(lane["label"])}</text>')
        for s in lane["segments"]:
            if lane["process_level"]:
                colour = PROCESS_STYLE[1]
            else:
                colour = STATE_STYLE.get(s["state_name"], FALLBACK_STYLE)[1]
            parts.append(
                f'<rect x="{x(s["index_start"]):.1f}" y="{y + 2}" '
                f'width="{max(1.0, x(s["index_end"]) - x(s["index_start"])):.1f}" '
                f'height="{LH - 5}" fill="{colour}" stroke="#999" '
                f'stroke-width="0.3"><title>{html.escape(lane["label"])} '
                f'{html.escape(s["state_name"])} '
                f'[{s["index_start"]}..{s["index_end"]})</title></rect>')
    for a in sw["arrows"]:
        if a["client"] not in lane_y or a["target"] not in lane_y:
            continue
        xa = x(a["start_index"])
        y1 = lane_y[a["client"]] + LH // 2
        y2 = lane_y[a["target"]] + LH // 2
        parts.append(
            f'<line x1="{xa:.1f}" y1="{y1}" x2="{xa:.1f}" y2="{y2}" '
            f'stroke="#c0392b" stroke-width="1"/>'
            f'<polygon points="{xa - 3:.1f},{y2 - 4 if y2 > y1 else y2 + 4} '
            f'{xa + 3:.1f},{y2 - 4 if y2 > y1 else y2 + 4} {xa:.1f},{y2}" '
            f'fill="#c0392b"/>')
    parts.append("</svg>")
    legend = " ".join(
        f'<span style="background:{c};padding:1px 6px">{name}</span>'
        for name, (_, c) in STATE_STYLE.items())
    parts.append(f"<p>{legend} "
                 '<span style="background:#e4e0f0;padding:1px 6px">PROCESS'
                 "</span> red arrow = IPC block (SEND/REPLY)</p>")
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def focus_threads_for(kf):
    """Threads taking part in any detector finding (for --focus)."""
    import detect
    analysis = detect.analyze(kf)
    focus = []
    for d in analysis["deadlocks"]:
        focus.extend(tuple(t) for t in d["threads"])
    for v in analysis["inversions"]:
        focus.append(tuple(v["client"]))
        focus.append(tuple(v["server"]))
        focus.extend(tuple(m["thread"]) for m in v["mediums"])
    return focus


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    opts = {}
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--focus":
            opts["focus"] = True
        elif a.startswith("--") and i + 1 < len(argv):
            opts[a[2:]] = argv[i + 1]
            i += 1
        i += 1
    if not args:
        print(__doc__)
        return 2
    path = args[0]
    kf = kevparse.parse(path)
    model = build_model(kf)
    focus = focus_threads_for(kf) if "focus" in opts else ()
    sw = build_swimlane(model,
                        max_lanes=int(opts.get("max-lanes", 32)),
                        focus_threads=focus)
    name = os.path.basename(path)
    text = render_text(sw, name, model.cycles_per_sec)
    if "out" in opts:
        with open(opts["out"], "w") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    if "html" in opts:
        with open(opts["html"], "w") as fh:
            fh.write(render_html(sw, name, model.cycles_per_sec))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
