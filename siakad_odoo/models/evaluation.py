from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SiakadRequirement(models.Model):
    _name = 'siakad.requirement'
    _description = 'Kebutuhan SIAKAD (Fit/Gap)'
    _order = 'code'

    code = fields.Char('Kode', required=True)
    name = fields.Char('Kebutuhan', required=True)
    process = fields.Selection([
        ('umum', 'Umum'), ('krs', 'KRS'), ('presensi', 'Presensi'), ('nilai', 'Penilaian'),
    ], 'Proses', required=True)
    fitgap = fields.Selection([
        ('fit', 'Fit (modul standar)'), ('config', 'Konfigurasi'), ('gap', 'Gap (kustomisasi)'),
    ], 'Status Fit/Gap', required=True)
    approach = fields.Char('Modul / Pendekatan Odoo')
    notes = fields.Text('Catatan')
    task_ids = fields.One2many('project.task', 'requirement_id', string='Tugas')
    # nilai 100/0 agar rata-rata pada pivot = persentase
    pct_fit = fields.Float(compute='_compute_pct', store=True, aggregator='avg', string='% Fit')
    pct_config = fields.Float(compute='_compute_pct', store=True, aggregator='avg', string='% Konfigurasi')
    pct_gap = fields.Float(compute='_compute_pct', store=True, aggregator='avg', string='% Gap')

    _code_uniq = models.Constraint('unique(code)', 'Kode kebutuhan harus unik.')

    @api.depends('fitgap')
    def _compute_pct(self):
        for rec in self:
            rec.pct_fit = 100.0 if rec.fitgap == 'fit' else 0.0
            rec.pct_config = 100.0 if rec.fitgap == 'config' else 0.0
            rec.pct_gap = 100.0 if rec.fitgap == 'gap' else 0.0

    @api.depends('code', 'name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s - %s' % (rec.code, rec.name)


class SiakadTestCase(models.Model):
    _name = 'siakad.test.case'
    _description = 'Kasus Uji Black Box'
    _inherit = ['mail.thread']
    _order = 'code'

    code = fields.Char('Kode', required=True)
    feature = fields.Selection([('krs', 'KRS'), ('presensi', 'Presensi'), ('nilai', 'Penilaian'), ('akses', 'Hak Akses')],
                               'Fitur', required=True)
    input_desc = fields.Text('Masukan', required=True)
    expected = fields.Text('Keluaran yang Diharapkan', required=True)
    result = fields.Selection([('pending', 'Belum Diuji'), ('pass', 'Berhasil'), ('fail', 'Gagal')],
                              'Hasil', default='pending', required=True, tracking=True)
    tested_on = fields.Date('Tanggal Uji')
    sprint_id = fields.Many2one('siakad.sprint', 'Sprint')
    note = fields.Text('Catatan Hasil')
    fix_task_id = fields.Many2one('project.task', 'Tugas Perbaikan', readonly=True, copy=False)

    _code_uniq = models.Constraint('unique(code)', 'Kode kasus uji harus unik.')

    def action_pass(self):
        self.write({'result': 'pass', 'tested_on': fields.Date.context_today(self)})

    def action_fail(self):
        self.write({'result': 'fail', 'tested_on': fields.Date.context_today(self)})

    def action_create_fix_task(self):
        """Kasus yang gagal menjadi tugas di backlog Kanban agar perbaikannya terlacak."""
        project = self.env.ref('siakad_odoo.project_siakad')
        stage = self.env.ref('siakad_odoo.stage_backlog')
        for rec in self:
            if rec.result != 'fail':
                raise UserError(_('Tugas perbaikan hanya dibuat untuk kasus uji yang gagal.'))
            if rec.fix_task_id:
                continue
            nxt = self.env['siakad.sprint'].search(
                [('project_id', '=', project.id), ('state', 'in', ('planned', 'active'))], order='date_start', limit=1)
            rec.fix_task_id = self.env['project.task'].create({
                'name': _('Perbaikan %(c)s: %(i)s', c=rec.code, i=(rec.input_desc or '')[:60]),
                'project_id': project.id, 'stage_id': stage.id, 'sprint_id': nxt.id,
                'description': _('<p>Hasil uji gagal.</p><p>Diharapkan: %(e)s</p>', e=rec.expected),
            })

    def action_view_fix_task(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'project.task', 'view_mode': 'form',
                'res_id': self.fix_task_id.id}


TASKS = [
    ('krs_mhs', 'Mahasiswa: mengisi dan mengajukan KRS'),
    ('presensi', 'Dosen: mengisi presensi satu pertemuan'),
    ('nilai', 'Dosen: menginput nilai satu kelas'),
    ('verif', 'Admin: memverifikasi KRS'),
    ('tutup', 'Admin: menutup periode nilai'),
]


class SiakadEvalSession(models.Model):
    _name = 'siakad.eval.session'
    _description = 'Evaluasi Berbasis Tugas'
    _order = 'date desc, id desc'

    participant = fields.Char('Kode Peserta', required=True, help='Gunakan kode anonim, mis. M01, D02, A01.')
    role = fields.Selection([('mahasiswa', 'Mahasiswa'), ('dosen', 'Dosen'), ('admin', 'Admin Akademik')],
                            'Peran', required=True)
    task = fields.Selection(TASKS, 'Tugas', required=True)
    status = fields.Selection([('mandiri', 'Mandiri'), ('bantuan', 'Dengan Bantuan'), ('belum', 'Belum Selesai')],
                              'Status', required=True, default='mandiri')
    duration_sec = fields.Integer('Waktu (detik)')
    difficulty = fields.Selection([
        ('none', 'Tidak ada'), ('navigasi', 'Navigasi/menu'), ('istilah', 'Istilah/label'),
        ('validasi', 'Pesan validasi'), ('akses', 'Hak akses'), ('performa', 'Kecepatan'), ('lain', 'Lainnya'),
    ], 'Kelompok Kesulitan', default='none')
    note = fields.Text('Catatan Pengamatan')
    sus_score = fields.Float('Skor SUS (0-100)', digits=(5, 1))
    date = fields.Date(default=fields.Date.context_today)
    # indikator 100/0: rata-rata pada pivot = persentase (rumus (2) paper)
    pct_independent = fields.Float('% Mandiri', compute='_compute_pct', store=True, aggregator='avg')
    pct_assisted = fields.Float('% Bantuan', compute='_compute_pct', store=True, aggregator='avg')
    pct_failed = fields.Float('% Belum Selesai', compute='_compute_pct', store=True, aggregator='avg')

    @api.depends('status')
    def _compute_pct(self):
        for rec in self:
            rec.pct_independent = 100.0 if rec.status == 'mandiri' else 0.0
            rec.pct_assisted = 100.0 if rec.status == 'bantuan' else 0.0
            rec.pct_failed = 100.0 if rec.status == 'belum' else 0.0

    @api.constrains('duration_sec', 'sus_score')
    def _check_values(self):
        for rec in self:
            if rec.duration_sec < 0:
                raise UserError(_('Waktu tidak boleh negatif.'))
            if not 0 <= rec.sus_score <= 100:
                raise UserError(_('Skor SUS harus 0 sampai 100.'))

    @staticmethod
    def sus_from_answers(answers):
        """Skor SUS dari 10 jawaban skala 1-5: ganjil (skor-1), genap (5-skor), jumlah x 2.5."""
        if len(answers) != 10 or any(a < 1 or a > 5 for a in answers):
            raise UserError(_('SUS memerlukan 10 jawaban dengan skala 1 sampai 5.'))
        total = sum((a - 1) if i % 2 == 0 else (5 - a) for i, a in enumerate(answers))
        return total * 2.5
