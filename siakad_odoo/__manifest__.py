{
    'name': 'SIAKAD Odoo',
    'version': '19.0.1.0.0',
    'category': 'Education',
    'summary': 'SIAKAD inti (KRS, presensi, penilaian) dengan manajemen Scrum-Kanban pada modul Project',
    'description': """
SIAKAD inti berbasis Odoo 19.

- Data induk akademik: periode, mata kuliah, dosen, mahasiswa, kelas.
- KRS dengan validasi batas SKS, prasyarat, bentrok jadwal, kuota, dan verifikasi dosen wali atau admin.
- Presensi per pertemuan dan rekap kehadiran.
- Input nilai komponen, nilai akhir, konversi huruf, penutupan periode nilai, KHS dan transkrip.
- Fit/Gap analysis, sprint, papan Kanban (modul Project), kasus uji Black Box.
- Evaluasi berbasis tugas (keberhasilan, waktu, kelompok kesulitan, SUS).
""",

    'author': 'Tim Pengembang SIAKAD',
    'license': 'LGPL-3',
    'depends': ['base', 'mail', 'project'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'data/project_data.xml',
        'views/period_views.xml',
        'views/master_views.xml',
        'views/class_views.xml',
        'views/krs_views.xml',
        'views/grade_views.xml',
        'views/dev_views.xml',
        'views/project_views.xml',
        'report/report_khs.xml',
        'views/menus.xml',
    ],
    'demo': ['demo/demo.xml'],
    'application': True,
    'installable': True,
}
