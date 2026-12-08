from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

PASSING_POINT = 1.0  # nilai huruf D ke atas dianggap lulus


class SiakadPeriod(models.Model):
    _name = 'siakad.period'
    _description = 'Periode Akademik'
    _inherit = ['mail.thread']
    _order = 'date_start desc, id desc'

    name = fields.Char('Nama Periode', required=True, tracking=True)
    code = fields.Char('Kode', required=True, tracking=True)
    date_start = fields.Date('Mulai', required=True)
    date_end = fields.Date('Selesai', required=True)
    max_sks = fields.Integer('Batas SKS KRS', default=24, required=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('krs', 'Pengisian KRS'),
        ('berjalan', 'Perkuliahan'),
        ('nilai', 'Input Nilai'),
        ('tutup', 'Ditutup'),
    ], string='Status', default='draft', required=True, tracking=True)
    class_ids = fields.One2many('siakad.class', 'period_id', string='Kelas')
    class_count = fields.Integer(compute='_compute_counts')
    krs_count = fields.Integer(compute='_compute_counts')

    _code_uniq = models.Constraint('unique(code)', 'Kode periode harus unik.')

    @api.constrains('date_start', 'date_end', 'max_sks')
    def _check_values(self):
        for rec in self:
            if rec.date_end < rec.date_start:
                raise ValidationError(_('Tanggal selesai tidak boleh sebelum tanggal mulai.'))
            if rec.max_sks <= 0:
                raise ValidationError(_('Batas SKS harus lebih dari nol.'))

    def _compute_counts(self):
        Krs = self.env['siakad.krs']
        for rec in self:
            rec.class_count = len(rec.class_ids)
            rec.krs_count = Krs.search_count([('period_id', '=', rec.id)])

    def _expect(self, state):
        for rec in self:
            if rec.state != state:
                raise UserError(_('Aksi ini hanya dapat dilakukan pada periode berstatus "%s".',
                                  dict(self._fields['state'].selection)[state]))

    def action_open_krs(self):
        self._expect('draft')
        self.state = 'krs'

    def action_start(self):
        self._expect('krs')
        pending = self.env['siakad.krs'].search_count(
            [('period_id', 'in', self.ids), ('state', '=', 'submitted')])
        if pending:
            raise UserError(_('Masih ada %s KRS berstatus diajukan. Verifikasi atau tolak terlebih dahulu.', pending))
        self.state = 'berjalan'

    def action_open_grading(self):
        self._expect('berjalan')
        self.state = 'nilai'

    def action_close(self):
        """Penutupan periode nilai: semua kelas harus sudah dinilai."""
        self._expect('nilai')
        for rec in self:
            lines = self.env['siakad.krs.line'].search(
                [('period_id', '=', rec.id), ('krs_state', '=', 'approved')])
            missing = lines.filtered(lambda l: not l.graded)
            if missing:
                raise UserError(_(
                    'Periode belum dapat ditutup: %(n)s peserta kelas belum memiliki nilai (contoh: %(ex)s).',
                    n=len(missing),
                    ex=', '.join(missing[:3].mapped(lambda l: '%s/%s' % (l.student_id.nim, l.class_id.name)))))
        self.state = 'tutup'

    def action_reopen(self):
        self._expect('tutup')
        self.state = 'nilai'

    def action_view_classes(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Kelas'), 'res_model': 'siakad.class',
            'view_mode': 'list,form', 'domain': [('period_id', '=', self.id)],
            'context': {'default_period_id': self.id},
        }

    def action_view_krs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('KRS'), 'res_model': 'siakad.krs',
            'view_mode': 'list,form', 'domain': [('period_id', '=', self.id)],
            'context': {'default_period_id': self.id},
        }


class SiakadCourse(models.Model):
    _name = 'siakad.course'
    _description = 'Mata Kuliah'
    _order = 'semester, code'

    code = fields.Char('Kode', required=True)
    name = fields.Char('Nama Mata Kuliah', required=True)
    sks = fields.Integer('SKS', required=True, default=3)
    semester = fields.Integer('Semester', default=1)
    prerequisite_ids = fields.Many2many(
        'siakad.course', 'siakad_course_prereq_rel', 'course_id', 'prereq_id', string='Prasyarat')
    description = fields.Text('Deskripsi')
    active = fields.Boolean(default=True)

    _code_uniq = models.Constraint('unique(code)', 'Kode mata kuliah harus unik.')

    @api.constrains('sks')
    def _check_sks(self):
        for rec in self:
            if rec.sks <= 0 or rec.sks > 6:
                raise ValidationError(_('SKS harus antara 1 dan 6.'))

    @api.constrains('prerequisite_ids')
    def _check_prereq(self):
        for rec in self:
            if rec in rec.prerequisite_ids:
                raise ValidationError(_('Mata kuliah tidak boleh menjadi prasyarat bagi dirinya sendiri.'))

    @api.depends('code', 'name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s - %s' % (rec.code, rec.name) if rec.code else rec.name


class SiakadLecturer(models.Model):
    _name = 'siakad.lecturer'
    _description = 'Dosen'
    _order = 'name'

    name = fields.Char('Nama', required=True)
    nidn = fields.Char('NIDN')
    email = fields.Char('Email')
    user_id = fields.Many2one('res.users', 'Akun Pengguna', ondelete='set null')
    active = fields.Boolean(default=True)
    student_ids = fields.One2many('siakad.student', 'lecturer_id', string='Mahasiswa Wali')

    _user_uniq = models.Constraint('unique(user_id)', 'Satu akun hanya dapat terhubung ke satu dosen.')


class SiakadGradeScale(models.Model):
    _name = 'siakad.grade.scale'
    _description = 'Skala Nilai'
    _order = 'min_score desc'

    letter = fields.Char('Nilai Huruf', required=True)
    min_score = fields.Float('Nilai Minimal', required=True)
    point = fields.Float('Bobot (4.0)', required=True)

    _letter_uniq = models.Constraint('unique(letter)', 'Nilai huruf harus unik.')
    _min_uniq = models.Constraint('unique(min_score)', 'Nilai minimal harus unik.')

    @api.model
    def get_grade(self, score):
        """Kembalikan (huruf, bobot) untuk nilai angka."""
        scale = self.sudo().search([('min_score', '<=', score)], order='min_score desc', limit=1)
        if not scale:
            return 'E', 0.0
        return scale.letter, scale.point


class SiakadStudent(models.Model):
    _name = 'siakad.student'
    _description = 'Mahasiswa'
    _order = 'nim'

    name = fields.Char('Nama', required=True)
    nim = fields.Char('NIM', required=True)
    angkatan = fields.Char('Angkatan')
    email = fields.Char('Email')
    user_id = fields.Many2one('res.users', 'Akun Pengguna', ondelete='set null')
    lecturer_id = fields.Many2one('siakad.lecturer', 'Dosen Wali')
    active = fields.Boolean(default=True)
    krs_ids = fields.One2many('siakad.krs', 'student_id', string='KRS')
    ipk = fields.Float('IPK', compute='_compute_ipk', digits=(3, 2))
    total_sks_lulus = fields.Integer('SKS Lulus', compute='_compute_ipk')

    _nim_uniq = models.Constraint('unique(nim)', 'NIM harus unik.')
    _user_uniq = models.Constraint('unique(user_id)', 'Satu akun hanya dapat terhubung ke satu mahasiswa.')

    def _closed_lines(self):
        return self.env['siakad.krs.line'].sudo().search([
            ('student_id', 'in', self.ids), ('krs_state', '=', 'approved'),
            ('period_state', '=', 'tutup'),
        ])

    @api.depends('krs_ids.state', 'krs_ids.line_ids.point', 'krs_ids.line_ids.period_state')
    def _compute_ipk(self):
        for rec in self:
            lines = rec._closed_lines()
            sks = sum(lines.mapped('sks'))
            rec.ipk = (sum(l.point * l.sks for l in lines) / sks) if sks else 0.0
            rec.total_sks_lulus = sum(l.sks for l in lines if l.point >= PASSING_POINT)

    def passed_course_ids(self):
        """Mata kuliah yang sudah lulus (periode ditutup, nilai >= D)."""
        self.ensure_one()
        lines = self._closed_lines().filtered(lambda l: l.point >= PASSING_POINT)
        return lines.mapped('course_id')

    def action_print_transcript(self):
        return self.env.ref('siakad_odoo.action_report_transcript').report_action(self)
