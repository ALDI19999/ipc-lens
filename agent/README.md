# agent/ — /dev/ipcctl target agent, ability tests, secpol policy

Design §8.2 (agent) and §8.3 (least privilege). Everything below was
run on the live QNX 8.0 QEMU guest on 7 Dec 2026; transcripts are in
`logs/`.

## /dev/ipcctl (ipcctl.c) — PROVEN end-to-end in the guest

A resource manager exposing `/dev/ipcctl` (mode 0600, root). Writing a
text command stamps a user string trace event into the same kernel
trace stream `tracelogger` records:

```
echo "BEGIN ipcctl-demo"   > /dev/ipcctl
echo "CHID 5 bench_server" > /dev/ipcctl
echo "MARK midpoint"       > /dev/ipcctl
echo "END ipcctl-demo"     > /dev/ipcctl
cat /dev/ipcctl            # status: counts + channel-id registry
```

Evidence (`logs/ipcctl-run.log`, capture in `../traces/agent/ipcctl.kev`,
78,554 events walked by our parser):

- agent status after the run: `marks=2 begins=1 ends=1 chids=1 bad=0
  abilities_locked=1`, registry `chid 5 bench_server`;
- our parser counts **14 USER-class records** in the capture;
- the SDP's own `traceprinter -f` reads them back as ground truth
  (`logs/ipcctl-traceprinter.txt`):

```
USREVENT :EVENT:513  STR:"IPCLENS BEGIN ipcctl-demo"
USREVENT :EVENT:515  STR:"IPCLENS CHID 5 bench_server"
USREVENT :EVENT:512  STR:"IPCLENS MARK midpoint"
USREVENT :EVENT:514  STR:"IPCLENS END ipcctl-demo"
```

## Least privilege — procmgr_ability() (ability_neg.c) — PROVEN

The agent denies + locks the abilities it does not need (spawn, fork,
reboot, clockset, setuid/setgid + spawn variants, both domains) right
after attaching the device, and reports `abilities_locked=1` in its
status. `ability_neg.c` proves the mechanism on the live target
(`logs/ability_neg.log`):

```
NEGTEST baseline spawn=OK fork=OK
NEGTEST restrict rc=0/0
NEGTEST restricted spawn=Operation not permitted(1) fork=Operation not permitted(1)
NEGTEST reallow rc=0 errno=Operation not permitted(1) post_reallow_spawn=Operation not permitted(1)
NEGTEST lock_semantics=one-way (re-allow ineffective)
NEGTEST verdict=PASS
```

Note the subtlety the first run caught: after DENY+LOCK, a re-allow
call *returns* 0 — but behaviourally nothing changes (spawn still
EPERM). The lock is one-way in effect, not in return codes; the test
asserts behaviour, and the agent's header comments say exactly this.

## secpol (ipcctl.secpol / ipcctl.bin) — ENFORCED (maximization stage)

The policy declares three types — `ipcctl_t` (agent: PATHSPACE
grant + the policy's only `allow_attach` rule, for `/dev/ipcctl`),
`bench_t` (clients: CHANNEL_CONNECT to `ipcctl_t`), `restricted_t`
(negative-test subject: a defined type with no attach, no
pathspace, no connect grant). It compiles cleanly with the SDP 8.0
`secpolcompile` (which validates every type, class, permission and
ability name — it caught our deliberate bogus ability during
development), and the guest's own tool validates the blob,
including the attach-rules section the `allow_attach` rule
generates:

```
SECPOL_BLOB_TYPE_MAP: OK
SECPOL_BLOB_PMR: OK
SECPOL_BLOB_PMA_RULES: OK
```

The stock image shipped **no policy and no way to load one** (`on
-T` answered "Unable to open policy file /proc/boot/secpol.bin";
`secpolpush` was absent). The maximization stage rebuilt the guest
IFS (`sdp/work/qnx-target/ifs-secpol.build` → `output/ifs-secpol.bin`;
the stock `ifs.bin` is untouched) with the compiled policy at
`/proc/boot/secpol.bin` and `secpolpush` alongside it. Two measured
details from the climb: a policy without any `allow_attach` rule
cannot be pushed at all ("policy has no pathmgr attach rules
blob"), and a type with no `allow` rule at all cannot be
transitioned to ("Security type invalid") — `restricted_t`
therefore carries one deliberately useless rule (`fork`) so it
exists as a normal defined type that simply holds no relevant
grant.

Enforcement run (`../bench/logs/secpol-enforced.log`, driver
`host_secpol.py`, script `guest_run_secpol.sh`), after
`secpolpush` returned 0:

```
agent under restricted_t:  ipcctl: resmgr_attach /dev/ipcctl:
                           Operation not permitted   (exits 1)
agent under ipcctl_t:      serving, abilities_locked=1
client under bench_t:      connect=OK write=OK read=OK
client under restricted_t: connect=FAIL errno=1
                           (Operation not permitted)
markers under policy:      BEGIN/MARK/END stamped via bench_t;
                           capture read back by traceprinter
                           (3 USREVENT lines) and by our parser
                           (12 USER-class records)
```

The client runs as root and the device is root-owned 0600 — file
permissions alone would *allow* the restricted client; only the
policy denies it. One observed side effect, recorded for honesty:
after the push, sshd could no longer set up *fresh* login sessions
(pre-existing sessions were unaffected), so the host driver runs
all transfers over one ssh connection opened before the push
(ControlMaster). The `procmgr_ability()` layer above remains
independent and is proven separately.

## Files

- `ipcctl.c` — the agent (resmgr + TraceEvent markers + lock-down)
- `ability_neg.c` — procmgr_ability() negative test (self-spawning)
- `ipcctl_client.c` — secpol test client (open/write/read + verdict)
- `ipcctl.secpol` / `ipcctl.bin` — secpol policy source + compiled blob
- `build.sh` — qcc build (SDP env), output `bin/`
- `guest_run_ipcctl.sh` — in-guest scenario (agent + tracelogger)
- `host_run.py` — host driver: boots the guest with the bench
  machinery, runs the negative test + the marker scenario, fetches
  `traces/agent/ipcctl.kev`, inventories secpol tooling
- `guest_run_secpol.sh` / `host_secpol.py` — the secpol enforcement
  test: boots the rebuilt IFS, pushes the policy, runs the
  attach/connect negative tests, fetches the evidence
- `logs/` — verbatim transcripts of every run cited above
