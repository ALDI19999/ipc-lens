---
name: sholeh-04-regression-learner
description: Permanent anti-repeat learning loop for Muse Sholeh v2.0 (55% -> 100%). Converts every bug, missed check, or human correction into both a PREFLIGHT_RULES.md rule and an automated check on the same day.
---

# Skill 04: Permanent Regression Learner (Belajar 55% -> 100%)

## Kapan Skill Ini Wajib Aktif
- Setiap kali manusia menegur kelalaian yang sama atau menemukan bug di lapangan.
- Setiap kali terjadi insiden produksi, salah deadline, salah klaim, atau ketidaksinkronan teks lintas platform.

## Prosedur Eksekusi Wajib
1. **Patch Saja Tidak Cukup:**
   Menutup bug tanpa menambah pagar otomatis dianggap **BELUM SELESAI**.
2. **Kunci Permanen di Hari yang Sama:**
   Jalankan CLI pembelajaran regresi:
   ```bash
   python3 scripts/learn_regression.py      --id REG-013      --category Verifikasi      --title "Judul singkat insiden"      --symptom "Gejala yang terjadi"      --rule "Aturan keras pencegah terulang"      --forbid "regex_terlarang_opsional"
   ```
3. **Verifikasi Guard Baru Langsung Jalan:**
   Jalankan `python3 scripts/verify_all.py --config <mission.json> --offline` untuk memastikan aturan baru aktif terbaca dan tidak merusak skema JSON.
