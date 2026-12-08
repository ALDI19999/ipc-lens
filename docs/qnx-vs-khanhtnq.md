# QNX IPC Lens vs Khanhtnq (QNX KEV Doctor) — rebut #1
Tutup edit 16 Des 02:00 WIB. Kita 97/100 (naik dari 95), tes 117/117, video youtu.be/WUQoM-ZNzoo.
## Keunggulan kita (bukti)
- Trace asli first.kev 316.148 bytes dari guest QNX 8.0 nyata; rival hanya demo_synthetic.kev header karangan QNXKEV80.
- Parser kita menolak header palsu itu; klaim rival "100% deterministic <5ms" tanpa korpus tes/negative control.
- AI drafter Nemotron terhubung CLI; rival nol komponen AI. Repo rival 6 commit, dorman sejak 16 Nov, ±2.500 baris, 1 file tes.
## Gap Top-3 poles 14-15 Des
1. Bukti aarch64 fisik (Raspberry Pi 5 + QNX image) — penahan 97->100; bila hardware mustahil, benchmark QEMU aarch64 terdokumentasi jujur + label batasnya.
2. Korpus negative-control publik: trace rusak/palsu/sintetis ditolak terukur (false-positive rate angka), menyerang klaim 100% rival dengan bukti.
3. Jalur juri 60 detik: satu perintah reproduksi dari trace asli ke laporan, sinkron README/Devpost/video angka 117/117.
Rollback: 91f4a8d.
