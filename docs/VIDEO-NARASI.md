# Video narration script — IPC Lens demo (superseded cut)

The published demo is the narrated v3 video:
https://youtu.be/ffTMYV-NOTY (timestamp guide in `README.md`).
The script below is the earlier v2 narration (`docs/demo-v2.mp4`,
1:42), kept as a record of the numbers used; the v3 cut follows the
same segment order with the bench-gate segment added.

## 0:00–0:05 — Title
"IPC Lens. Deterministic deadlock and priority-inversion analysis for
genuine QNX 8.0 kernel traces."

## 0:05–0:16 — Terminal: make test-host
"Every claim in this submission is a command you can run. `make
test-host` replays the genuine captures and checks one hundred and
seventeen assertions — no license, no SDP, no API key. All green."

## 0:16–0:36 — Report scroll
"This is the report on the bench inversion trace. One finding: a
priority inversion on the labelled edge. The detector proves it from
the kernel's own records — the server never inherits priority while a
higher-priority client waits."

## 0:36–0:48 — AI drafter card
"The patch recommendation can now be drafted by a real model, called
live through the CLI. The drafter only writes the recommendation — the
deterministic detector stays the only source of findings."

## 0:48–1:37 — Gallery (7 images, ~7 s each)
1. (0:48) "Every trace in the repository is a genuine tracelogger
   capture — the header is the kernel's own, and the SHA-256 is
   published."
2. (0:55) "On the reference capture: a hundred and fifty-five of a
   hundred and fifty-five server threads resolved, zero findings."
3. (1:02) "The bench verdicts are re-derived from the committed
   captures by a permanent regression gate — not a screenshot."
4. (1:09) "The deadlock finding, labelled at process level where the
   trace cannot resolve the leg to a thread."
5. (1:16) "The swimlane: the deadlock pair, visible at a glance."
6. (1:23) "Our on-target agent stamps scenario markers into the trace
   stream, and the SDP's own traceprinter reads them back."
7. (1:30) "And the security policy is enforced, not just compiled — a
   restricted process is refused by the kernel itself."

## 1:37–1:42 — Close
"Verify everything yourself: `make test-host`. One hundred and
seventeen of one hundred and seventeen."

