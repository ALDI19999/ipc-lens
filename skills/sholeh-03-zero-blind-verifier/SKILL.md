---
name: sholeh-03-zero-blind-verifier
description: End-to-end verification and cross-surface sync engine for Muse Sholeh v2.0 (60% -> 100%). Eliminates blind submits, broken third-party links, text desync across README/Form/YouTube, and timezone mistakes.
---

# Skill 03: Zero-Blind Verifier (Verifikasi 60% -> 100%)

## Kapan Skill Ini Wajib Aktif
- Sebelum setiap checkpoint `GO / NO-GO`.
- Sebelum `git push` final atau klik tombol Submit/Update Form.
- Setelah menyentuh README, Mirror, Form Submission, atau Deskripsi Video.

## Prosedur Eksekusi Wajib
1. **Jalankan Master Verification Engine:**
   ```bash
   python3 scripts/verify_all.py --config <mission.json>
   ```
   *(Alternatif Node.js 18+: `node scripts/verify-all.mjs --config <mission.json>`)*
2. **Syarat Mutlak Status `GO`:**
   - Seluruh URL publik & dependensi pihak ketiga merespons `HTTP 200` tanpa body error (`DEPLOYMENT_PAUSED`, 503, 404, rate-limit).
   - Seluruh permukaan (`README`, `Mirror`, `Form`, `YouTube`) 100% memuat `requiredTokens` dan bersih dari `forbiddenTokens` (nol kalimat lama/typo angka tes).
   - Panjang teks form berada di bawah batas platform (mis. `<= 5000` karakter).
   - Format bukti valid (mis. Solana tx signature 80-96 karakter base58).
   - Seluruh aturan di `configs/regressions.json` dan `testCommand` lulus 100%.
   - Deadline terverifikasi ganda dalam UTC dan WIB.
3. **Bukti Wajib Disimpan:**
   Skrip otomatis mencetak `receipts/last-verify-receipt.json` beserta `receipt_sha256` yang menjadi syarat keras bagi git `pre-push` hook.
