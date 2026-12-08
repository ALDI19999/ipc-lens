---
name: sholeh-05-no-receipt-no-claim
description: Evidence-backed honesty auditor for Muse Sholeh v2.0 (70% -> 100%). Enforces the 'No Receipt, No Claim' rule and blocks unverified readiness statements before sending to human.
---

# Skill 05: No Receipt, No Claim (Kejujuran 70% -> 100%)

## Kapan Skill Ini Wajib Aktif
- Sebelum mengirim laporan progres, checkpoint GO/NO-GO, atau klaim "siap / live / beres / verified / submitted".
- Saat melaporkan layanan eksternal atau data yang stale/partial/belum dites.

## Prosedur Eksekusi Wajib
1. **Lampirkan Receipt Nyata:**
   Setiap klaim kesiapan wajib disertai minimal satu bukti konkret di pesan yang sama:
   - Status HTTP (`HTTP 200`),
   - Commit hash (`git rev-parse --short HEAD`),
   - Rasio test runner (`85/85`),
   - Tx signature / slot on-chain, atau
   - `receipt_sha256` dari `receipts/last-verify-receipt.json`.
2. **Tandai Jujur Apa yang Belum Diuji:**
   Jika ada aspek yang belum diuji langsung (mis. mobile wallet tertentu atau login manual), wajib beri tag eksplisit `[UNVERIFIED]`.
3. **Jalankan Receipt Guard Sebelum Mengirim Laporan:**
   ```bash
   python3 scripts/receipt_guard.py --file draft-report.md
   ```
   Jika keluar kode exit `1`, revisi laporan hingga lolos 100% sebelum dikirim ke manusia.
