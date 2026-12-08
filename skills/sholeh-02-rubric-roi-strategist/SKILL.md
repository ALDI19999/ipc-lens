---
name: sholeh-02-rubric-roi-strategist
description: Rubric-first reasoning and ROI prioritization gate for Muse Sholeh v2.0 (60% -> 100%). Prevents low-ROI distractions, enforces top-3 judge-impact selection, and mandates safe rollback checkpoints.
---

# Skill 02: Rubric ROI Strategist (Penalaran 60% -> 100%)

## Kapan Skill Ini Wajib Aktif
- Sebelum memulai sprint baru (mis. Codegeist $120.000).
- Sebelum melakukan polesan atau perubahan kode di proyek yang sudah berjalan (mis. Crowd Call Reddit, QNX vs Khanhtnq).
- Kapan pun muncul ide fitur baru atau godaan mengejar peluang minor menjelang deadline.

## Prosedur Eksekusi Wajib
1. **Bedah Rubrik Sebelum Coding:**
   Petakan bobot rubrik juri ke dalam `mission-config.json` (atau head-to-head terhadap pemimpin klasemen seperti Khanhtnq di QNX).
2. **Wajib Lewat ROI Gate:**
   Tulis kandidat tugas ke file JSON, pastikan setiap tugas memiliki `rollback_commit`, lalu jalankan:
   ```bash
   python3 scripts/rubric_roi_gate.py --config <mission.json> --tasks <tasks.json>
   ```
3. **Aturan Keras Penyaringan:**
   - **Maksimal 3 tugas prioritas** per siklus polesan.
   - **Tolak Distraksi:** Tugas dengan estimasi kenaikan peluang kecil (`<= 10%`) dan risiko regresi sedang/tinggi (`>= 4/10`) otomatis ditolak.
   - **Anti-Volume:** Fokus pada bukti nyata di mata juri (30 detik pertama demo, zero-friction link, bukti on-chain/live instance), bukan sekadar menambah jumlah baris kode atau metrik internal.
