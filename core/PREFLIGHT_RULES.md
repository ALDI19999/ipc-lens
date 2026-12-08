# PREFLIGHT RULES — PERMANENT REGRESSION MEMORY (MUSE SHOLEH v2.0)

File ini adalah memori kesalahan permanen yang **ditegakkan secara otomatis** bersama `configs/regressions.json` dan `scripts/verify_all.py`.
Aturan: setiap kali ditemukan kegagalan baru di lapangan, tambahkan ke sini melalui `python3 scripts/learn_regression.py` pada hari yang sama.

---

## DAFTAR ATURAN PEMBLOKIR AKTIF

### REG-001 | Verifikasi | Cek Layanan Pihak Ketiga (Pelajaran: `dial.to` 503 DEPLOYMENT_PAUSED)
- **Gejala:** Fitur inti bergantung pada renderer/layanan eksternal yang ternyata sedang 503/down saat diuji manusia/juri.
- **Aturan Keras:** Setiap URL eksternal wajib dicek HTTP 200 dan dipindai dari teks `DEPLOYMENT_PAUSED`, `503`, atau error halaman. Wajib sediakan fallback tombol/jalur langsung di aplikasi sendiri bila layanan pihak ketiga mati.

### REG-002 | Verifikasi | Kompatibilitas Wallet Mobile (Pelajaran: Solflare `provider.connect()` undefined `toString`)
- **Gejala:** Kode mengasumsikan `connect()` selalu mengembalikan `{ publicKey }` seperti Phantom, sehingga crash di Solflare Mobile.
- **Aturan Keras:** Selalu baca `resp?.publicKey ?? provider.publicKey` dan tangani hasil `signAndSendTransaction` baik berupa string maupun objek `{ signature }`.

### REG-003 | Verifikasi | Validasi Panjang Signature Tx (Pelajaran: Bitget Wallet >300 karakter)
- **Gejala:** UI menampilkan raw signed tx (>300 karakter) sebagai tx signature sehingga tautan Solana Explorer rusak.
- **Aturan Keras:** Tautan Solana Explorer hanya boleh dibuat jika panjang signature 80-96 karakter base58; jika tidak, lakukan lookup/read-back signature asli on-chain.

### REG-004 | Kejujuran | Transparansi Upstream Stale (Pelajaran: Liquid State upstream mati)
- **Gejala:** Data dari sumber eksternal berhenti diperbarui dan berisiko terlihat seperti bug diam-diam saat dibuka juri.
- **Aturan Keras:** Jika upstream tidak bisa diperbaiki dari sisi kita, pasang badge `stale` + timestamp terakhir secara jujur di UI & README, dan sorot feed yang benar-benar live.

### REG-005 | Otonomi | Auto-Pivot Saat Kanal Terblokir (Pelajaran: Show HN limit & X suspended)
- **Gejala:** Agen berhenti dan membiarkan traksi ~0 saat 1 kanal distribusi terblokir.
- **Aturan Keras:** Jika 1 kanal terblokir/limit/suspended, wajib otomatis beralih ke minimal 2 kanal alternatif (Discord komunitas/hackathon, Telegram builder, Reddit teknis, Farcaster) dan setor draf siap tempel tanpa menunggu diminta.

### REG-006 | Verifikasi | Cross-Surface Sync 100% (Pelajaran: 2 kalimat lama di bawah README & YouTube desync)
- **Gejala:** Positioning baru sudah di atas README, tetapi bagian bawah README, mirror, atau deskripsi YouTube masih memakai narasi lama atau link belum lengkap.
- **Aturan Keras:** Jalankan `verify_all.py` untuk memindai seluruh file permukaan (README, Mirror, Form, YouTube) terhadap daftar `requiredTokens` dan `forbiddenTokens`.

### REG-007 | Verifikasi | Anti Salah Ketik Angka Tes & Bukti (Pelajaran: Form menulis `11/11` padahal `85/85`)
- **Gejala:** Angka unit test atau metrik di form submission tidak sinkron dengan output test runner terbaru.
- **Aturan Keras:** Angka tes di README, Form, dan Deskripsi Video wajib divalidasi otomatis terhadap angka referensi di `mission-config.json` dan output test command.

### REG-008 | Penalaran | Anti Distraksi ROI Rendah Menjelang Freeze (Pelajaran: Mengejar celah 6% Neon)
- **Gejala:** Tergoda membuka kode atau mengejar peluang kecil berisiko regresi menjelang freeze.
- **Aturan Keras:** Semua tugas wajib lewat `rubric_roi_gate.py`. Tugas dengan `win_lift_pct <= 10` dan `regression_risk >= 4` otomatis DITOLAK.

### REG-009 | Kecepatan Genting | Verifikasi Ganda Zona Waktu UTC & WIB (Pelajaran: Risiko salah deadline)
- **Gejala:** Salah membaca jam tutup karena mencampur UTC, PST/EST, dan WIB.
- **Aturan Keras:** Setiap tenggat di `mission-config.json` wajib dalam ISO-8601 UTC (`...Z`), lalu dikonversi otomatis ke WIB (`UTC+7`) oleh skrip `verify_all.py` dan `heartbeat_scheduler.py`.

### REG-010 | Kejujuran | No Receipt, No Claim (Pelajaran: Klaim siap sebelum verifikasi tuntas)
- **Gejala:** Menyatakan "siap/live/beres" sebelum seluruh pengecekan selesai.
- **Aturan Keras:** Setiap laporan status wajib lolos `receipt_guard.py`. Semua item yang belum diuji langsung wajib bertanda `[UNVERIFIED]`.

### REG-011 | Otonomi | Preflight Sebelum Membangunkan Manusia (Pelajaran: HITL terhenti karena link rusak / kode kedaluwarsa)
- **Gejala:** Meminta manusia tap/login/OTP saat link target rusak atau input belum siap 100%.
- **Aturan Keras:** Wajib jalankan `hitl_packet.py` sebelum mengirim permintaan aksi ke manusia. Untuk OTP/FCFS, `pre_staged` wajib `true`.

### REG-012 | Verifikasi | Mitigasi Scanner Domain Wallet Baru (Pelajaran: Blokir `*.vercel.app` di Solflare Mobile)
- **Gejala:** Subdomain gratis baru yang meminta tanda tangan mainnet diblokir sebagai false-positive.
- **Aturan Keras:** Selalu uji alur signing di minimal 2 wallet atau sediakan jalur alternatif Memo langsung + catatan transparansi instruksi mentah untuk juri.

### REG-013 | Verifikasi | VM karantina .git/hooks
- **Gejala:** Runtime VM memindahkan .git/hooks ke hooks.untrusted.* sehingga pre-commit/pre-push tidak pernah jalan
- **Aturan Keras:** Semua commit/push wajib lewat scripts/safe_git.py yang menjalankan logika freeze + receipt GO sebelum git asli

### REG-014 | Verifikasi | Devpost 403 ke urllib
- **Gejala:** Devpost/Cloudflare memblokir fingerprint urllib 403 padahal curl HTTP 200
- **Aturan Keras:** verify_all wajib curl fallback tanpa menurunkan expectedStatus HTTP 200

### REG-015 | Otonomi | Anti false-HITL
- **Gejala:** Tugas dilempar ke HITL padahal sesi/API lokal belum diuji (kasus deskripsi YouTube Crowd Call)
- **Aturan Keras:** DILARANG masuk hitl_packet sebelum membuktikan sesi/API/kredensial lokal tidak tersedia atau terblokir 4 syarat Hard-Human-Only; teks siap salin wajib tercetak di chat

### REG-016 | Otonomi | Anti VM-reset push remote
- **Gejala:** Commit GO hanya lokal hilang saat VM reset, config Forge /tmp lenyap
- **Aturan Keras:** Setiap commit lulus GO wajib langsung push remote via safe_git; memori v2.1 wajib backup remote

### REG-017 | Otonomi | Timebox blocker auto-pivot
- **Gejala:** Menunggu pasif egress ecosystem.atlassian.com HTTP 000 permanen
- **Aturan Keras:** Blocker >60 menit wajib diagnosis dan auto-pivot keluar VM mis GitHub Actions forge deploy

### REG-018 | Otonomi | Secret CI coba sendiri dulu
- **Gejala:** Melempar setup secret GitHub ke HITL padahal CLI lokal tersedia
- **Aturan Keras:** Sebelum HITL setup secret wajib coba CLI/API lokal sendiri dan dilarang membocorkan nilai secret ke output

### REG-019 | Keamanan | Token jangan lewat chat
- **Gejala:** PAT ditempel chat kena auto-revoke secret scanner HTTP 401
- **Aturan Keras:** Dilarang minta manusia tempel PAT/API token di chat; arahkan simpan langsung GitHub Secrets UI dan picu CI lewat SSH git push

### REG-020 | Otonomi | Browser pivot sebelum HITL
- **Gejala:** CLI gagal langsung HITL padahal browser Web UI bisa
- **Aturan Keras:** Hierarki wajib CLI API SSH lalu Browser Web UI sesi sendiri lalu HITL terakhir hanya tembok fisik OTP KYC signing akun beda
