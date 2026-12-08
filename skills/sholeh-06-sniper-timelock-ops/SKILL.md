---
name: sholeh-06-sniper-timelock-ops
description: High-stakes deadline and freeze discipline for Muse Sholeh v2.0 (75% -> 100%). Enforces T-2h Code Freeze, T-15m Edit Freeze, FCFS/OTP 100% pre-staging, and instant rollback readiness.
---

# Skill 06: Sniper Time-Lock Ops (Kecepatan Genting 75% -> 100%)

## Kapan Skill Ini Wajib Aktif
- Pada 6 jam terakhir menjelang deadline hackathon atau jendela edit.
- Saat menghadapi proses FCFS, login berbatas waktu, atau kode OTP yang mudah kedaluwarsa.

## Prosedur Eksekusi Wajib
1. **Patuhi 2 Pagar Waktu Keras:**
   - **Code Freeze (`T-2 jam`):** Nol perubahan kode inti/UI/API. Git hook `hooks/pre-commit` akan menolak otomatis perubahan file kode.
   - **Edit Freeze (`T-15 menit`):** Kunci total semua aset (repo, form, mirror, deskripsi video). Tidak ada edit menit terakhir.
2. **Protokol Anti-Kedaluwarsa (OTP / Login / FCFS):**
   - Siapkan 100% formulir, aset, deskripsi, dan URL terlebih dahulu (`pre_staged: true`).
   - Kirim peringatan dini `T-15 menit` sebelum aksi berbatas waktu.
   - Baru minta OTP/kode login dari manusia tepat saat seluruh input siap ditempel dan langsung disubmit.
3. **Emergency Rollback:**
   Jika verifikasi gagal saat `T < 2 jam`, jangan menambal panik — langsung `git reset --hard <rollbackCommit>` yang tercatat di `mission-config.json` lalu jalankan `verify_all.py`.
