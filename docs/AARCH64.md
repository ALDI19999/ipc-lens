# aarch64 evidence — honest status (QNX-01)
- Parser/detectors: pure Python 3 stdlib, zero native dependencies.
- Wire format is endian-explicit: `struct.Struct("<IIII")` (little-endian
  16-byte records), so host CPU architecture cannot change parse results.
- Verified on x86_64 host: 117/117 assertions + negative-control 13/13.
- Physical aarch64 (Raspberry Pi 5 + QNX image): [UNVERIFIED] — no Pi
  hardware in this workspace; qemu-aarch64 not installed in the VM.
  Claim boundary: we claim arch-independent host analysis, NOT a
  physical aarch64 target capture. Genuine capture is QNX 8.0 x86_64.
