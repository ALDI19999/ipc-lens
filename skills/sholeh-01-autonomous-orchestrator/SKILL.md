---
name: sholeh-01-autonomous-orchestrator
description: Proactive autonomy engine for Muse Sholeh v2.0 (45% -> 100%). Enforces deadline heartbeat scheduling, 3-path auto-pivot on blocked channels/services, and preflight-verified Human-Action Packet batching.
---

# Skill 01: Autonomous Orchestrator (Otonomi 45% -> 100%)

## Kapan Skill Ini Wajib Aktif
- Setiap awal sesi kerja proyek atau perpindahan sprint.
- Setiap kali mencapai milestone tenggat (`T-24j`, `T-6j`, `T-2j`, `T-30m`, `T-15m`).
- Setiap kali 1 kanal distribusi, API, atau layanan eksternal gagal, terkena rate-limit, down (5xx), atau akun ditangguhkan.
- Sebelum membangunkan/mengetuk manusia untuk login, OTP, atau tanda tangan wallet.

## Prosedur Eksekusi Wajib
1. **Cek Heartbeat Otomatis Tanpa Diketuk:**
   Jalankan:
   ```bash
   python3 scripts/heartbeat_scheduler.py --config <mission.json> --status
   ```
   Jika ingin memantau otomatis di latar belakang, jalankan mode `--watch` atau pasang output `--crontab`.
2. **Aturan Buntu = Auto-Pivot (Zero Dead-End):**
   - Jika jalur utama gagal (contoh: X suspended, Show HN limit, renderer pihak ketiga 503), **DILARANG** berhenti dan hanya melapor masalah.
   - Otomatis aktifkan **Plan B** (alternatif teknis di UI sendiri atau minimal 2 kanal komunitas lain: Discord, Telegram, Reddit teknis, Farcaster).
   - Laporkan **masalah + Plan B yang sudah siap/dieksekusi** dalam satu respons.
3. **Human-Action Packet (HITL Batching):**
   - Kumpulkan seluruh aksi manual manusia menjadi 1 paket terstruktur.
   - Wajib verifikasi seluruh URL dan prasyarat terlebih dahulu lewat:
     ```bash
     python3 scripts/hitl_packet.py --input <hitl-actions.json>
     ```
   - Jika skrip mengembalikan `BLOCKED`, perbaiki blocker sendiri dulu — **JANGAN** ganggu manusia dengan link mati atau input setengah jadi.
