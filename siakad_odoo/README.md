# SIAKAD Odoo (`siakad_odoo`) untuk Odoo 19

SIAKAD inti berbasis Odoo 19 Community: KRS, presensi, dan penilaian, ditambah pengelolaan pengembangan
dengan Scrum dan Kanban pada modul **Project**, serta alat pencatat data penelitian (Fit/Gap, kasus uji
Black Box, evaluasi berbasis tugas). Modul ini mengimplementasikan rancangan pada paper
"Pengembangan SIAKAD berbasis Odoo dengan Scrum dan Kanban".

Dependensi: `base`, `mail`, `project`.

## Instalasi

1. Salin folder `siakad_odoo` ke direktori addons Odoo 19 Anda.
2. Mulai ulang Odoo, aktifkan *Developer mode*, lalu **Apps → Update Apps List**.
3. Cari "SIAKAD Odoo" dan klik **Install** (atau dari terminal):

```bash
./odoo-bin -d NAMA_DB --addons-path=odoo/addons,/path/ke/addons -i siakad_odoo
```

Data demo (mahasiswa, dosen, kelas, KRS, nilai, presensi) ikut terpasang bila database dibuat dengan data demo.

Menjalankan tes otomatis (29 tes):

```bash
./odoo-bin -d NAMA_DB --addons-path=... -u siakad_odoo --test-enable --test-tags /siakad_odoo --stop-after-init
```

## Akun demo (kata sandi `siakad123`)

| Peran | Login |
|---|---|
| Admin Akademik | `akademik` |
| Dosen | `dosen1`, `dosen2` |
| Mahasiswa | `mhs1` sampai `mhs6` |
| Administrator Odoo | `admin` (otomatis mendapat peran Admin Akademik dan Tim Pengembang) |

Pengguna dibuat sebagai pengguna internal. Untuk produksi, ganti kata sandi dan hapus akun demo.

## Fitur dan peta ke kebutuhan paper

| Kode | Kebutuhan | Status Fit/Gap | Implementasi |
|---|---|---|---|
| R01 | Master data mata kuliah, kelas, dosen | Konfigurasi | Menu Akademik |
| R02 | Akun dan hak akses per peran | Fit | Grup Mahasiswa/Dosen/Admin Akademik/Tim Pengembang + record rules |
| R03 | Pengisian KRS oleh mahasiswa | Konfigurasi | Menu KRS |
| R04 | Validasi batas SKS dan prasyarat | Gap | `siakad.krs._validate_rules` (batas SKS, prasyarat, mata kuliah sudah lulus, bentrok jadwal) |
| R05 | Verifikasi KRS | Konfigurasi | Draft → Diajukan → Disetujui/Dikembalikan; dosen wali atau admin; cek kuota |
| R06 | Jadwal pertemuan kelas | Konfigurasi | Jadwal kelas dan daftar pertemuan |
| R07 | Pencatatan presensi | Gap | `siakad.meeting`, `siakad.attendance` |
| R08 | Rekap presensi dan batas hadir | Konfigurasi | Persentase hadir per peserta, batas `siakad.min_presence` (75%), pivot rekap |
| R09 | Input nilai komponen | Gap | Tugas, UTS, UAS per peserta dengan bobot per kelas |
| R10 | Nilai akhir dan konversi huruf | Gap | Skala nilai dapat diubah (Akademik → Skala Nilai) |
| R11 | Penutupan periode nilai | Konfigurasi | Periode: Draft → KRS → Perkuliahan → Input Nilai → Ditutup (nilai terkunci) |
| R12 | KHS dan transkrip | Konfigurasi | Laporan QWeb PDF dari KRS dan Mahasiswa |

Alur periode akademik: **Draft → Pengisian KRS → Perkuliahan → Input Nilai → Ditutup**. KRS hanya dapat diajukan
saat periode berstatus *Pengisian KRS*; presensi hanya saat *Perkuliahan/Input Nilai*; nilai terkunci setelah periode
*Ditutup* dan baru masuk IPS/IPK saat itu. Periode tidak dapat ditutup bila masih ada peserta tanpa nilai.

### Menu Pengembangan (grup Tim Pengembang)

* **Fit/Gap Kebutuhan**: 12 kebutuhan awal (pivot memberi 8,3% fit, 58,3% konfigurasi, 33,3% gap) untuk RQ1.
* **Sprint** dan **Papan Kanban**: proyek "Pengembangan SIAKAD (Scrum)" dengan kolom Backlog, Dikerjakan, Diuji, Selesai
  dan 4 sprint berisi tugas R01 sampai R12 (jadwal 23 Nov 2026 sampai 15 Jan 2027; ubah sesuai kebutuhan).
  Tugas yang dipindah ke kolom *Selesai* otomatis menyimpan tanggal selesai aktual dan selisih hari terhadap deadline.
  Sprint menghitung tugas terencana/selesai/terlambat, tugas berpindah sprint, dan rata-rata selisih hari Δ (rumus (1) paper).
  Tombol *Selesaikan Sprint* memindahkan tugas yang belum selesai ke sprint berikutnya (carry-over).
* **Analisis Sprint**: pivot tugas per sprint dan kolom.
* **Kasus Uji Black Box**: 8 kasus contoh (Tabel 8 paper); kasus yang gagal dapat dijadikan tugas perbaikan di backlog.
* **Evaluasi Berbasis Tugas**: catat peserta (kode anonim), peran, tugas, status mandiri/bantuan/belum, waktu, kelompok
  kesulitan, skor SUS. Pivot menghitung persentase mandiri/bantuan/belum (rumus (2) paper) dan rata-rata waktu.
  Median waktu belum tersedia di pivot Odoo (hitung dari ekspor).
  Helper `siakad.eval.session.sus_from_answers()` menghitung skor SUS dari 10 jawaban.

## Catatan teknis dan batasan

* Diuji pada Odoo 19.0 (Community) dengan PostgreSQL 16 dan Python 3.12; seluruh menu dibuka lewat browser headless
  tanpa galat, dan alur mahasiswa mengajukan KRS lalu dosen wali menyetujui diuji lewat antarmuka.
* Pembuatan PDF (KHS/transkrip) memerlukan `wkhtmltopdf` seperti laporan Odoo lain; render HTML sudah diuji.
* Nilai "kosong" dianggap bila ketiga komponen bernilai 0.
* Integrasi dengan e-learning/iGracias dan dashboard CPL/CPMK tidak termasuk (di luar cakupan paper).
* Data proyek Scrum dan Fit/Gap dimuat sebagai `noupdate`; ubah lewat antarmuka, bukan lewat pembaruan modul.
