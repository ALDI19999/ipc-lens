# Dokumen Desain Teknis: IPC Lens

- **Proyek**: IPC Lens — QNX 8.0 Host-Side IPC Trace Analyzer & Verified Patch Loop
- **Kompetisi**: QNX Global Hackathon (Devpost) — Kategori *Developer Tooling & Host Tools*
- **Kriteria Penilaian (masing-masing 25%)**: *Technological Implementation*, *Design*, *Potential Impact*, *Innovation & AI Creativity* (juri mencakup *QNX engineers*)
- **Target Submit**: 15 Des sebelum 12:00 WIB
- **Jangkar Korpus (*Corpus Anchor*)**: `sdp/evidence/first.kev` — tangkapan `tracelogger` asli dari QNX 8.0.0 `x86_64` QEMU *guest* (`316,148` byte)

---

## 1. Ringkasan & Posisi vs Rival

**IPC Lens** adalah *host-side analyzer* untuk kernel trace QNX 8.0 asli (berkas `.kev` hasil `tracelogger`). Alih-alih berhenti pada statistik mentah atau sekadar *dump* event, IPC Lens merekonstruksi semantik IPC (*who-blocks-on-whom*), mendeteksi **IPC deadlock**, **priority inversion**, dan **anomali APS (*Adaptive Partitioning Scheduler*)**, lalu menutup siklus perbaikan secara terverifikasi:

```text
.kev asli (tracelogger)
  -> Parser deterministik (verifikasi invariant BUFFER)
  -> Rekonstruksi state thread / IPC / wait-for graph
  -> Detektor deterministik (SATU-SATUNYA sumber temuan)
  -> Patch Recommender (AI atau rule-based 100% offline)
  -> Apply patch & capture trace baru (after.kev)
  -> Diff before/after deterministik (VERIFIED hanya jika metrik blokir turun)
```

### Mengapa Trace Asli Menang vs Rival

Rival terkuat di kategori ini (**QNX KEV Doctor**) terbukti memakai format berkas buatan sendiri dengan *magic* `"QNXKEV80"`. Sebaliknya, berkas `.kev` asli keluaran `tracelogger` QNX 8.0 selalu diawali header ASCII `"TRACE_HEADER_BEGIN::TRACE_DATE::..."` diikuti *binary syspage* dan *event stream* 16-byte. Di hadapan juri yang mencakup *QNX engineers*, keaslian format adalah pembeda mendasar.

| Dimensi | Rival (mis. QNX KEV Doctor) | IPC Lens |
| :--- | :--- | :--- |
| Format input `.kev` | Format sintetis (*magic* `"QNXKEV80"`) | `.kev` asli `tracelogger` QNX 8.0, diverifikasi byte-demi-byte terhadap SDP 8.0 & `traceprinter` |
| Evaluasi & kejujuran | Tanpa benchmark *ground-truth* terbuka | Korpus 4 kelas + kontrol negatif, mempublikasikan *false positive* & kasus meleset (*missed case*) |
| Siklus perbaikan | Analisis satu arah / saran teks bebas | *Closed-loop* AI -> *patch* -> *before/after trace diff* deterministik + *fallback* *rule-based* 100% offline |
| Verifikasi juri | Sulit direproduksi tanpa lingkungan khusus | `make test-host` memutar ulang trace asli di Linux biasa (tanpa SDP, lisensi, atau API key) dalam ~2 menit |

Tiga pembeda utama IPC Lens — **(1) keaslian trace nyata**, **(2) benchmark *ground-truth* yang jujur terhadap FP/FN**, dan **(3) loop patch AI terverifikasi secara deterministik** — tidak dimiliki oleh rival mana pun.

---

## 2. Arsitektur Parser `.kev`

Desain parser diverifikasi byte-demi-byte terhadap header SDP 8.0 (`sys/trace.h` dan `sys/traceparser.h`) serta dicocokkan langsung dengan keluaran `traceprinter` (`19,747` baris) pada `sdp/evidence/first.kev`.

### 2.1 Tata Letak Berkas & Grammar Header ASCII

```text
+---------------------------------------------------------------+ offset 0
| ASCII Text Header                                             |
| "TRACE_HEADER_BEGIN::"                                        |
|   KEY::VALUE ...                                              |
| "TRACE_HEADER_END::"                                          |
+---------------------------------------------------------------+ offset H (516 pada first.kev)
| Binary Syspage Blob (panjang = TRACE_SYSPAGE_LEN byte)        |
+---------------------------------------------------------------+ offset H + S (516 + 2384 = 2900)
| Fixed 16-Byte Event Records [0 .. N-1] hingga EOF             |
+---------------------------------------------------------------+ EOF (316,148 pada first.kev)
```

Header ASCII diawali persis oleh `"TRACE_HEADER_BEGIN::"` dan diakhiri `"TRACE_HEADER_END::"`, berisi pasangan `KEY::VALUE` berikut (nilai terverifikasi pada `first.kev`):

- Identitas & format: `TRACE_VER_MAJOR=2`, `TRACE_VER_MINOR=01`, `TRACE_LITTLE_ENDIAN=TRUE`, `TRACE_ENCODING="16 byte events"`
- Waktu & CPU: `TRACE_DATE`, `TRACE_BOOT_DATE`, `TRACE_CYCLES_PER_SEC=1493160108`, `TRACE_CPU_NUM=2`
- Target OS & mesin: `TRACE_SYSNAME=QNX`, `TRACE_SYS_RELEASE=8.0.0`, `TRACE_MACHINE=x86pc`, `TRACE_KERNEL_VERSION=2.8.0`
- Layout & konteks capture: `TRACE_SYSPAGE_LEN=2384`, `TRACE_FILE_NAME`, `TRACE_TRACELOGGER_ARGS`

Setelah token `"TRACE_HEADER_END::"`, parser melompati (*skip*) tepat `TRACE_SYSPAGE_LEN` byte (*binary syspage blob*) untuk mencapai awal *event stream* (`516 + 2384 = 2900` pada `first.kev`). Parser bersifat *fail-fast*: jika *magic* header tidak cocok, *endianness* bukan *little-endian*, atau `TRACE_ENCODING` bukan `"16 byte events"`, parser menolak berkas secara eksplisit.

### 2.2 Tata Letak Record 16-Byte & Pemetaan Kelas Event

Setiap record berukuran tepat 16 byte (`little-endian`):

```text
Byte  0..3  : u32 header
Byte  4..7  : u32 time      (32 bit rendah / LSB dari CPU cycle counter)
Byte  8..11 : u32 data[0]
Byte 12..15 : u32 data[1]
```

Dekode bitfield `header` sesuai `sys/trace.h`:
- `event = header & 0x3ff` (10 bit)
- `class = (header >> 10) & 0x1f` (5 bit)
- `cpu   = (header >> 24) & 0x3f` (6 bit)

Peta kelas terverifikasi secara empiris terhadap `traceprinter`:

| Class ID | Nama Kelas | Event Penting & Payload yang Diverifikasi |
| :---: | :--- | :--- |
| `1` | `CONTROL` | `ev1=TIME` (`data[0..1]` = timestamp cycle 64-bit terpisah `msb`/`lsb`); `ev2=BUFFER` (`data` = `sequence`, `num_events`); `ev4=BUFFER_END` |
| `2` | `KERCALL` | Kernel call masuk/keluar (`MsgSend`, `MsgReceive`, `MsgReplyV`, dll.) |
| `3` | `INT` | Event interupsi (*interrupt*) |
| `4` | `THREAD` | Transisi state thread (`THRUNNING`, `READY`, `SEND-blocked`, `REPLY-blocked`, dll.; `data[0]=pid`, `data[1]=tid`) |
| `5` | `SYSTEM` | Event tingkat sistem (termasuk informasi penjadwalan / partisi APS) |
| `7` | `COMM` | Message passing: `SND_MESSAGE`, `REC_MESSAGE`, `REC_PULSE`, `REPLY_MESSAGE`, `SND_PULSE`, `MSG_ERROR`, `SND_PULSE_EXE`, `SND_PULSE_DIS` (jumlah cocok **8/8 persis** dengan `traceprinter`) |

### 2.3 Rekonstruksi Timestamp 64-Bit per CPU

Setiap record hanya menyimpan 32 bit rendah (`time`) dari *cycle counter* CPU. Parser memelihara state `current_msb[cpu]` dan `last_lsb[cpu]` per inti CPU:
1. Saat menerima `CONTROL:TIME` pada CPU `c`, parser memperbarui `current_msb[c]` (dan menyinkronkan `lsb`) dari pasangan `msb`/`lsb` pada `data[0..1]`.
2. Untuk event berikutnya pada CPU `c`, timestamp penuh dihitung sebagai `ts64 = (current_msb[c] << 32) | record.time`. Jika terdeteksi *wraparound* 32-bit sebelum `CONTROL:TIME` berikutnya, bit tinggi dikoreksi secara deterministik dan dicatat sebagai flag diagnostik.
3. Konversi durasi ke satuan waktu hanya dilakukan melalui `delta_cycles / TRACE_CYCLES_PER_SEC`.

### 2.4 Invariant Validasi Parser

Setiap berkas `.kev` wajib lolos pemeriksaan integritas berikut sebelum analisis dijalankan (terbukti pada `first.kev`):
- **Penyelarasan EOF**: `(file_size - event_start_offset) % 16 == 0`. Pada `first.kev`: dari offset `2900` hingga `316,148` menghasilkan tepat `19,578` record dan berhenti tepat di EOF.
- **Cross-check `CONTROL:BUFFER` `num_events`**: penjumlahan seluruh `num_events` dari event `CONTROL:BUFFER` harus sama persis dengan jumlah record yang dipindai. Pada `first.kev`: `sum(BUFFER.num_events) == 19,578` (cocok 100%).
- **Validitas rentang kelas**: tidak ada record dengan `class > 21`. Pada `first.kev`: `0` record melanggar, dengan `100` pasangan `(class, event)` unik yang valid.

---

## 3. Model Data Internal

Parser menghasilkan aliran `RawEvent` bertimestamp 64-bit yang kemudian diproses oleh *State Reconstruction Engine* secara berurutan menurut timestamp menjadi model semantik IPC.

```text
RawEvent Stream (sorted by ts64)
  ├──> ThreadTable[(pid, tid)]   : state terkini, cpu, prioritas teramati, partisi APS, ts transisi
  ├──> ChannelMap[(pid, chid)]   : pemilik server, antrean pengirim, indikator flag/warisan prioritas
  ├──> ActiveBlockEdges          : sisi berarah (client -> server, tipe SEND/REPLY, ts_mulai, bukti event)
  └──> TimelineSegments          : daftar interval (pid, tid, state, cpu, ts_start, ts_end)
```

### Entitas & Aturan Rekonstruksi

1. **Thread State Machine (`ThreadTable`)**:
   - Diindeks dengan kunci `(pid, tid)` dari payload event `THREAD` (`data[0]=pid`, `data[1]=tid`).
   - Melacak status penjadwalan utama (`RUNNING`, `READY`, `SEND-blocked`, `REPLY-blocked`, serta state blokir lain) beserta timestamp masuk-keluar untuk membentuk *timeline segment* tanpa celah.
   - Menyimpan prioritas efektif/dasar bila tersedia dari event kernel serta `partition_id` untuk analisis APS.
2. **Korelasi IPC (`COMM` + `KERCALL` + `THREAD`)**:
   - Event `COMM` (`SND_MESSAGE`, `REC_MESSAGE`, `REPLY_MESSAGE`, `MSG_ERROR`) dipasangkan dengan transisi state `THREAD` (`SEND-blocked` saat pengirim menunggu server memanggil `MsgReceive`, `REPLY-blocked` setelah pesan diterima server hingga `MsgReplyV`/`REPLY_MESSAGE`) dan `KERCALL` terkait (`MsgSend`, `MsgReceive`, `MsgReplyV`).
   - Saat klien `u` terikat menunggu server `v`, mesin menambahkan sisi berarah `u -> v` ke `ActiveBlockEdges` beserta indeks event pemicu dan `ts_start`. Sisi dihapus ketika `REPLY_MESSAGE`, `MSG_ERROR`, atau transisi *unblock* yang sesuai terjadi, lalu durasi `ts_end - ts_start` dicatat.
3. **Batas Informasi Trace Parsial**:
   - Jika trace dimulai di tengah sesi (*mid-session*) sehingga awal `ChannelCreate` atau pembuatan thread tidak terekam, entitas dibuat secara *lazy* dengan status `origin="inferred"` dan tingkat kepercayaan disesuaikan secara jujur (dapat diperkaya oleh marker `TraceEvent()` dari `/dev/ipcctl`).

---

## 4. Desain Detektor

Seluruh detektor bersifat **100% deterministik** dan bekerja langsung di atas model data internal dari Bagian 3.

### 4.1 Detektor IPC Deadlock (Wait-for Graph + Tarjan SCC)

- **Konstruksi Graf**: Graf berarah `G = (V, E)` dengan simpul `V` berupa thread `(pid, tid)` dan sisi `u -> v` untuk setiap relasi aktif di mana `u` berada dalam state `SEND-blocked` atau `REPLY-blocked` menunggu `v` (hasil korelasi `COMM`, `THREAD`, dan `KERCALL` `MsgSend`/`MsgReceive`/`MsgReplyV`).
- **Algoritma**: Setiap kali sisi baru `u -> v` ditambahkan (atau pada *checkpoint* periodik saat graf berubah), detektor menjalankan **Tarjan Strongly Connected Components (SCC)** dalam kompleksitas `O(|V| + |E|)`.
- **Kriteria Temuan**:
  - Ditemukan SCC dengan `|SCC| > 1` (siklus multi-thread `T1 -> T2 -> ... -> T1`), **atau**
  - Ditemukan *self-loop* (`u -> u`, thread memblokir menunggu dirinya sendiri).
- **Penyaring Transien**: Untuk mencegah *false positive* akibat variasi urutan antar-CPU pada satu jendela kecil, siklus baru dilaporkan sebagai temuan *deadlock* jika sisi pembentuknya tumpang tindih secara nyata pada sumbu waktu 64-bit dan tidak terselesaikan hingga ambang durasi konfigurasi atau hingga akhir trace.
- **Bukti Kausal**: Daftar anggota SCC berurutan sesuai arah tunggu, tipe blokir (`SEND`/`REPLY`), indeks event pembentuk tiap sisi, serta total durasi siklus dalam *cycles* dan detik estimasi.

### 4.2 Detektor Priority Inversion

- **Definisi Klasik (*Unbounded Priority Inversion*)**:
  1. Thread berprioritas tinggi `H` berada dalam state `REPLY-blocked` atau `SEND-blocked` menunggu server thread `S`.
  2. Server thread `S` sedang tidak berjalan (atau berjalan pada prioritas efektif yang lebih rendah dari `H`), padahal `H` bergantung pada `S`.
  3. Pada jendela waktu yang sama, satu atau lebih thread berprioritas menengah `M` (`prio(S_base) < prio(M) < prio(H)`) berstatus `READY`/`RUNNING`, menyela (*preempt*) `S` sehingga menunda penyelesaian permintaan `H` secara tidak terbatas.
- **Kasus Khusus QNX — `_NTO_CHF_FIXED_PRIORITY` (Fault A pada Bench)**:
  - Secara baku di QNX, mekanisme *priority inheritance* mengangkat prioritas efektif server `S` setara `H` ketika `S` menangani pesan dari `H`.
  - Jika channel dibuat dengan flag `_NTO_CHF_FIXED_PRIORITY` pada `ChannelCreate()`, *priority inheritance* dinonaktifkan secara sengaja (mekanisme terdokumentasi QNX). Akibatnya, saat *low-priority flooder* membanjiri server dan *medium-priority CPU hog* berjalan, `S` tetap di prioritas rendah dan `H` tertahan lama.
  - Perbaikan kanonik cukup **satu baris**: menghapus flag `_NTO_CHF_FIXED_PRIORITY` dari `ChannelCreate()`.
- **Bukti Kausal & Metrik**: Detektor merekam jendela blokir `[t_start, t_end]` milik `H`, identitas `(H, S, M[])`, rasio waktu di mana `M` memegang CPU sementara `H` menunggu `S`, serta total *blocking cycles* (`delta_cycles / TRACE_CYCLES_PER_SEC`) sebagai dasar verifikasi *before/after*.

### 4.3 Detektor Anomali APS (Design-Level untuk v1 → Evaluasi Terukur, 7 Des)

- **Lingkup v1**: Dirancang pada level arsitektur untuk v1 agar fokus implementasi inti tetap tajam pada *deadlock* dan *priority inversion*, sambil menjaga keselarasan skema laporan.
- **Mekanisme**: Menggunakan event `SYSTEM` dan `THREAD` untuk memetakan tiap segmen `RUNNING`/`READY` ke partisi APS dan mengelompokkannya per jendela anggaran (*CPU budget window*).
- **Kondisi Anomali**:
  - *Budget Overrun*: konsumsi cycle CPU suatu partisi melampaui anggaran jendela yang ditetapkan (atau memicu perilaku *bankruptcy* partisi).
  - *Partition Starvation*: thread dalam suatu partisi berada dalam state `READY` secara persisten tanpa memperoleh alokasi CPU sesuai jatah pada jendela anggaran terkait.
- **Status implementasi (maksimasi 7 Des 2026 — menggantikan status design-level)**: evaluasi APS kini TERUKUR di `src/detect.py:evaluate_aps`. Detektor menyensus seluruh keluarga event APS kelas `SYSTEM` (`_NTO_TRACE_SYS_APS_*` di `sys/trace.h`: NAME, BUDGETS, BNKR, PSTATS, OSTATS, INFO, JOIN, THREAD, PROCESS) dan menurunkan vonis dari hitungan: event `APS_BNKR` (bankruptcy yang dideteksi scheduler kernel sendiri) = finding `aps_anomaly`; ada event APS lain tanpa BNKR = `present_no_anomaly`; nol event APS = `not_present` — negatif TERUKUR dengan sensus sebagai bukti, bukan lagi `not_evaluated`. Temuan platform yang mengikat: **SDP 8.0 tidak menyediakan antarmuka APS sama sekali** (tidak ada `sched_aps.h`, tidak ada utilitas `aps`, tidak ada panduan APS di set dokumentasi SDP), sehingga partisi tidak dapat dikonfigurasi pada target ini dan `not_present` adalah satu-satunya keadaan yang dapat dicapai — pada capture bench D: 0 event APS dari 5.044 event SYSTEM (63.940 event total). Batas yang dinyatakan: persentase anggaran per partisi TIDAK didekode karena SDP 8.0 tidak menerbitkan layout payload event APS (`sys/traceparser.h` tidak memuatnya) — yang dilaporkan adalah hitungan, bukan field karangan. Pemetaan segmen RUNNING/READY per partisi per jendela anggaran (mekanisme di atas) berlaku bila suatu saat target berkemampuan APS menghasilkan event APS bernama — jalur kodenya adalah sensus + BNKR hari ini, dan gate bench akan gagal keras bila event APS muncul di capture kelas D tanpa re-label.

---

## 5. Format Laporan

IPC Lens menghasilkan dua format keluaran secara standar: **ringkasan teks ramah manusia** untuk inspeksi cepat di terminal dan **JSON terstruktur** untuk otomatisasi, pengujian `make test-host`, serta masukan ke *patch recommender*. Ekspor **SARIF 2.1.0** direncanakan sebagai *stretch goal* belakangan (dibatasi *timebox* setengah hari) dan **hanya** dikerjakan setelah seluruh detektor inti stabil.

### 5.1 Ringkasan Teks (*Human-Readable Summary*)

Berisi empat bagian ringkas:
1. **Header Trace & Status Validasi**: nama berkas, versi QNX (`TRACE_SYS_RELEASE`), jumlah CPU, `TRACE_CYCLES_PER_SEC`, total record, dan status *cross-check* `BUFFER.num_events`.
2. **Ringkasan Temuan**: jumlah temuan per jenis (`ipc_deadlock`, `priority_inversion`, `aps_anomaly`) dan tingkat keparahan.
3. **Rantai Kausal per Temuan**: siapa memblokir siapa, timestamp awal-akhir (cycle & detik estimasi dengan catatan QEMU-TCG), serta indeks event bukti.
4. **Rekomendasi & Status Verifikasi**: ringkasan patch dan perbandingan metrik `before` vs `after` (jika dijalankan dalam mode verifikasi).

### 5.2 Sketsa Skema JSON Findings

Nilai placeholder `<type>` di bawah menggambarkan skema data (bukan angka pengukuran):

```json
{
  "schema_version": "1.0",
  "trace_meta": {
    "file": "<string>",
    "sys_release": "<string>",
    "cpu_num": "<uint32>",
    "cycles_per_sec": "<uint64>",
    "timing_caveat": "offline_kernel_cycles_qemu_tcg"
  },
  "validation": {
    "header_valid": "<bool>",
    "event_count_walked": "<uint64>",
    "buffer_num_events_sum": "<uint64>",
    "eof_aligned": "<bool>",
    "invalid_class_count": "<uint64>"
  },
  "findings": [
    {
      "id": "<string>",
      "kind": "ipc_deadlock | priority_inversion | aps_anomaly",
      "severity": "critical | high | medium",
      "confidence": "high | medium",
      "time_window": {
        "start_cycles": "<uint64>",
        "end_cycles": "<uint64>",
        "duration_sec_est": "<float>"
      },
      "participants": [
        { "pid": "<uint32>", "tid": "<uint32>", "role": "client_high | server | hog_medium | cycle_member" }
      ],
      "causal_chain": [
        { "from": "<pid:tid>", "to": "<pid:tid>", "state": "SEND-blocked | REPLY-blocked", "event_index": "<uint64>" }
      ],
      "evidence_event_indices": ["<uint64>"],
      "suspected_root_cause": "<string>",
      "recommendation": {
        "source": "ai | rule_based_offline",
        "patch_diff": "<unified_diff_string>",
        "verification_status": "unverified | verified | rejected"
      }
    }
  ],
  "verification_diff": {
    "before_trace": "<string>",
    "after_trace": "<string>",
    "blocking_cycles_before": "<uint64>",
    "blocking_cycles_after": "<uint64>",
    "findings_resolved": "<bool>"
  }
}
```

---

## 6. Loop AI -> Patch -> Verifikasi & Fallback Rule-Based Offline

Prinsip arsitektur paling ketat di IPC Lens: **detektor deterministik adalah SATU-SATUNYA sumber temuan**. Komponen AI tidak pernah membaca trace mentah untuk "menebak" ada tidaknya bug; AI hanya bertugas menyusun usulan perbaikan konkret dari rantai kausal yang sudah dibuktikan secara matematis.

```text
[1] Detektor Deterministik (before.kev)
        │  JSON finding + rantai kausal
        ▼
[2] Patch Recommender ──┬── Mode AI (LLM + konteks kode target -> unified diff)
                        └── Mode Offline Rule-Based (template deterministik, tanpa API key)
        │  Patch konkret (mis. hapus _NTO_CHF_FIXED_PRIORITY / ubah prioritas / secpol)
        ▼
[3] Terapkan Patch -> Rebuild & Jalankan Ulang Bench -> Tangkap after.kev
        │
        ▼
[4] Trace Diff Deterministik (before.kev vs after.kev)
        ├── Metrik blokir turun & temuan hilang ──> Status: VERIFIED
        └── Metrik tidak turun / muncul regresi ──> Status: REJECTED / UNVERIFIED
```

### Kontrak Verifikasi & Mode Offline

- **Jenis Patch yang Didukung**:
  - Penghapusan flag `_NTO_CHF_FIXED_PRIORITY` pada `ChannelCreate()` untuk kasus *priority inversion*.
  - Penyesuaian prioritas thread atau urutan pemanggilan IPC untuk memutus siklus *wait-for*.
  - Perubahan aturan *security policy* (`secpol`) bila berkaitan dengan kontrol akses target.
- **Gerbang Verifikasi Deterministik**: Sebuah rekomendasi hanya berhak menyandang label **`VERIFIED`** jika analisis ulang pada `after.kev` membuktikan secara objektif bahwa metrik blokir (jumlah *blocking cycles* / kemunculan SCC *deadlock*) benar-benar menurun. Jika tidak, status tetap `UNVERIFIED` atau `REJECTED`.
- **Fallback *Rule-Based* 100% Offline**: Memetakan pola temuan deterministik langsung ke templat *unified diff* tanpa koneksi jaringan maupun API key. Ini memastikan loop lengkap dapat dijalankan di lingkungan terisolasi dan diuji juri lewat `make test-host`.

---

## 7. Rencana Bench & Evaluasi Ground-Truth

Untuk membuktikan keandalan secara objektif tanpa klaim kosong, IPC Lens disertai korpus tangkapan `.kev` asli QNX 8.0 yang terstruktur.

### 7.1 Empat Kelas Gangguan + Kontrol Negatif

| Kelas | Skenario Workload pada Guest QNX 8.0 | Perilaku yang Diharapkan dari Detektor |
| :---: | :--- | :--- |
| **A** | *Priority inversion* sejati: channel dengan `_NTO_CHF_FIXED_PRIORITY` + *low-prio flooder* + *medium-prio CPU hog* (ditangkap **before** & **after** penghapusan satu baris flag) | **Before**: deteksi `priority_inversion`; **After**: temuan hilang & metrik blokir turun (`VERIFIED`) |
| **B** | Skenario *IPC deadlock* (saling `MsgSend` / rantai tunggu melingkar) | Deteksi `ipc_deadlock` beserta SCC & urutan siklus |
| **C** | *Server bottleneck / starvation* (server jenuh atau kelaparan eksekusi) | Melaporkan anomali blokir/starvasi tanpa salah label sebagai *deadlock* siklik |
| **D** | Anomali APS (*budget overrun* atau *partition starvation*) | Deteksi anomali jendela anggaran partisi (sesuai cakupan desain v1) |
| **Neg-1** | Kontrol negatif: sesi QNX 8.0 normal (termasuk `first.kev` / beban sehat) | **WAJIB diam** (0 temuan) |
| **Neg-2** | Kontrol negatif: workload identik Kelas A tetapi memakai channel baku **DENGAN** *priority inheritance* aktif | **WAJIB diam** (0 temuan *priority inversion*) |

### 7.2 Aturan Labeling, Metrik Jujur, dan Verifikasi Tanpa Lisensi

- **Sumber Label (*Ground Truth*)**: Label setiap berkas `.kev` berasal **sepenuhnya dari *generating harness*** (skrip/skenario penyuntik gangguan yang membuat trace), **tidak pernah** diambil dari keluaran detektor sendiri.
- **Metrik yang Dipublikasikan**:
  - Matriks kebingungan (*true positive*, *false positive*, *false negative*, *true negative*) per kelas.
  - Publikasi terbuka atas **semua *false positive*** yang muncul **serta minimal satu kasus meleset / tidak sempurna (*missed/imperfect case*)** lengkap dengan analisis akar masalah (misalnya jendela trace terpotong di batas buffer, atau ketiadaan metadata prioritas pada tangkapan *mid-session*).
  - Angka latensi/durasi blokir **hanya** berasal dari timestamp cycle kernel di dalam `.kev` (`delta_cycles / TRACE_CYCLES_PER_SEC`) dengan catatan tegas keterbatasan QEMU-TCG. IPC Lens adalah *offline analyzer* dan **tidak pernah** mengklaim *"real-time detection latency"*.
- **Verifikasi Juri Tanpa Lisensi (`make test-host`)**: Perintah tunggal `make test-host` memutar ulang trace asli yang sudah di-*commit* (termasuk `sdp/evidence/first.kev` dan sampel bench) melalui analyzer pada host Linux biasa — **tanpa QNX SDP, tanpa lisensi QNX, tanpa API key** — untuk memverifikasi *invariant* parser dan temuan yang diharapkan dalam waktu **~2 menit**.

---

## 8. Swimlane Timeline, `/dev/ipcctl`, dan `secpol`

Tiga komponen pendukung dirancang ringkas untuk memperkuat keterbacaan visual, presisi korelasi, dan keamanan sistem target:

1. **Thread-State Swimlane Timeline**:
   - Memvisualisasikan segmen state per thread (`RUNNING`, `READY`, `SEND-blocked`, `REPLY-blocked`) langsung dari event `THREAD` beserta panah ketergantungan IPC dari `ActiveBlockEdges`.
   - Memudahkan juri dan *engineer* melihat sekilas bagaimana *medium-priority hog* menyela server selama jendela *priority inversion* atau di titik mana dua thread saling mengunci.
2. **Target Agent `/dev/ipcctl`**:
   - Komponen ringan di guest QNX 8.0 yang mengekspose antarmuka `/dev/ipcctl` dan menyuntikkan marker `TraceEvent()` ke aliran trace kernel yang sama.
   - Berguna untuk menandai batas awal/akhir skenario bench, pemetaan *channel ID*, serta batas eksperimen *before/after* langsung di dalam berkas `.kev`.
3. **Security Policy (`secpol`)**:
   - Menerapkan prinsip *least privilege* pada proses target & agent bench, dilengkapi *negative tests* yang memastikan operasi tidak sah ditolak oleh kernel.
   - **Disiplin jadwal**: dibatasi *timebox* ketat **4 jam**. Jika integrasi `secpol` menemui hambatan teknis yang mengancam jalur kritis sebelum tenggat, desain menyediakan *fallback* jujur dan terdokumentasi ke `procmgr_ability()`.
   - **Status implementasi (maksimasi 7 Des 2026)**: secpol kini DITEGAKKAN, bukan hanya fallback. IFS guest dibangun ulang dengan blob kebijakan terkompilasi di `/proc/boot/secpol.bin` + `secpolpush`; sesudah push, kernel menolak `resmgr_attach` agen bertipe `restricted_t` dan `open()` klien `restricted_t` (keduanya EPERM), sementara klien `bench_t` (satu-satunya pemegang grant connect) bekerja normal dan marker BEGIN/MARK/END ter-stamp + ter-capture di bawah kebijakan aktif. Bukti: `bench/logs/secpol-enforced.log` + `.blobdump.txt` + `.markers.txt`, capture `traces/bench/secpol-enforced.kev`. Lapisan `procmgr_ability()` tetap terbukti independen. Dua detail terukur dalam pendakian: kebijakan tanpa aturan `allow_attach` tidak bisa di-push ("policy has no pathmgr attach rules blob"), dan tipe tanpa satu pun aturan `allow` tidak bisa ditransisikan (`on -T`: "Security type invalid") — `restricted_t` karena itu membawa satu aturan `fork` yang sengaja tak berguna.

---

## 9. Risiko & Batasan Jujur

| Risiko / Batasan | Dampak | Mitigasi & Sikap Jujur Desain |
| :--- | :--- | :--- |
| **QEMU-TCG Timing Caveat** | Trace diambil di guest QEMU x86_64 (TCG); kecepatan cycle emulasi (`TRACE_CYCLES_PER_SEC=1493160108` pada `first.kev`) tidak mencerminkan SLA mikrodetik *bare-metal*. | Durasi `cycles / TRACE_CYCLES_PER_SEC` disajikan sebagai metrik relatif *before/after* pada lingkungan identik, selalu disertai peringatan TCG dan tanpa klaim *real-time latency*. |
| **Cakupan Versi Format `.kev`** | Parser diverifikasi pada QNX 8.0.0 (`TRACE_VER_MAJOR=2`, `TRACE_VER_MINOR=01`, `TRACE_LITTLE_ENDIAN=TRUE`, `"16 byte events"`). | Format big-endian, *encoding* berbeda, atau varian QNX versi lama berada di luar lingkup v1 dan ditolak *fail-fast* saat validasi header agar tidak salah tafsir diam-diam. |
| **Kelengkapan Metadata Trace Parsial** | Record 16-byte standar hanya memuat `data[2]`; tangkapan *mid-session* bisa kehilangan nama thread atau flag awal `ChannelCreate()`. | Ditangani dengan penandaan `confidence` yang jujur, korelasi lintas kelas `COMM`/`THREAD`/`KERCALL`, serta marker opsional `/dev/ipcctl` `TraceEvent()`. |
| **Cakupan Fitur v1 vs Tenggat (15 Des < 12:00 WIB)** | Menumpuk terlalu banyak fitur berisiko menurunkan keandalan inti. | Prioritas utama: parser terverifikasi + detektor *deadlock* & *priority inversion* + bench jujur (termasuk FP & kasus meleset) + loop verifikasi + `make test-host`. APS pada level desain v1, `secpol` *timebox* 4 jam (*fallback* `procmgr_ability()`), dan SARIF 2.1.0 *stretch* setengah hari setelah detektor stabil. |
