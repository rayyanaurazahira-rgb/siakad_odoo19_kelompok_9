from itertools import combinations

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

SCORE_FIELDS = {'score_tugas', 'score_uts', 'score_uas'}
STRUCT_FIELDS = {'class_id', 'krs_id'}


class SiakadKrs(models.Model):
    _name = 'siakad.krs'
    _description = 'Kartu Rencana Studi'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char('Nomor', default='Baru', readonly=True, copy=False)
    student_id = fields.Many2one('siakad.student', 'Mahasiswa', required=True, tracking=True,
                                 default=lambda self: self._default_student())
    period_id = fields.Many2one('siakad.period', 'Periode', required=True, tracking=True,
                                default=lambda self: self._default_period())
    state = fields.Selection([
        ('draft', 'Draft'), ('submitted', 'Diajukan'),
        ('approved', 'Disetujui'), ('rejected', 'Ditolak'),
    ], default='draft', required=True, tracking=True, copy=False)
    line_ids = fields.One2many('siakad.krs.line', 'krs_id', string='Mata Kuliah', copy=False)
    total_sks = fields.Integer('Total SKS', compute='_compute_total_sks', store=True)
    max_sks = fields.Integer(related='period_id.max_sks')
    period_state = fields.Selection(related='period_id.state')
    ips = fields.Float('IPS', compute='_compute_ips', store=True, digits=(3, 2))
    date_submit = fields.Datetime('Diajukan pada', readonly=True, copy=False)
    approver_id = fields.Many2one('res.users', 'Diverifikasi oleh', readonly=True, copy=False)
    reject_reason = fields.Text('Alasan Penolakan', copy=False)
    lecturer_id = fields.Many2one(related='student_id.lecturer_id', string='Dosen Wali', store=True)

    _student_period_uniq = models.Constraint('unique(student_id, period_id)', 'Mahasiswa hanya dapat memiliki satu KRS per periode.')

    @api.model
    def _default_student(self):
        return self.env['siakad.student'].search([('user_id', '=', self.env.uid)], limit=1)

    @api.model
    def _default_period(self):
        return self.env['siakad.period'].search([('state', '=', 'krs')], order='date_start desc', limit=1)

    @api.depends('line_ids.sks')
    def _compute_total_sks(self):
        for rec in self:
            rec.total_sks = sum(rec.line_ids.mapped('sks'))

    @api.depends('line_ids.point', 'line_ids.sks')
    def _compute_ips(self):
        for rec in self:
            sks = sum(rec.line_ids.mapped('sks'))
            rec.ips = (sum(l.point * l.sks for l in rec.line_ids) / sks) if sks else 0.0

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Baru') == 'Baru':
                vals['name'] = self.env['ir.sequence'].next_by_code('siakad.krs') or 'Baru'
        return super().create(vals_list)

    # ------------------------------------------------------------------ validasi
    def _validate_rules(self):
        """Aturan akademik KRS: batas SKS, prasyarat, mata kuliah sudah lulus, bentrok jadwal."""
        for krs in self:
            errors = []
            lines = krs.line_ids
            if not lines:
                errors.append(_('KRS belum memiliki mata kuliah.'))
            if krs.total_sks > krs.period_id.max_sks:
                errors.append(_('Total SKS (%(t)s) melebihi batas periode (%(m)s).',
                                t=krs.total_sks, m=krs.period_id.max_sks))
            passed = krs.student_id.sudo().passed_course_ids()
            for line in lines:
                course = line.course_id
                if course in passed:
                    errors.append(_('%s sudah dinyatakan lulus dan tidak dapat diambil lagi.', course.code))
                missing = course.prerequisite_ids - passed
                if missing:
                    errors.append(_('%(c)s: prasyarat belum lulus (%(p)s).',
                                    c=course.code, p=', '.join(missing.mapped('code'))))
            for a, b in combinations(lines, 2):
                ca, cb = a.class_id, b.class_id
                if ca.day == cb.day and ca.time_start < cb.time_end and cb.time_start < ca.time_end:
                    errors.append(_('Jadwal bentrok: %(a)s dan %(b)s.', a=ca.course_id.code, b=cb.course_id.code))
            if errors:
                raise ValidationError('\n'.join(errors))

    def _check_approver(self):
        user = self.env.user
        is_admin = user.has_group('siakad_odoo.group_siakad_admin')
        for krs in self:
            wali_user = krs.student_id.sudo().lecturer_id.user_id
            if not (is_admin or wali_user == user):
                raise AccessError(_('Hanya dosen wali mahasiswa atau admin akademik yang dapat memverifikasi KRS ini.'))

    # ------------------------------------------------------------------ aksi
    def action_submit(self):
        for rec in self:
            if rec.state not in ('draft', 'rejected'):
                raise UserError(_('Hanya KRS berstatus draft atau ditolak yang dapat diajukan.'))
            if rec.period_id.state != 'krs':
                raise UserError(_('Pengisian KRS tidak dibuka untuk periode ini.'))
            rec._validate_rules()
            rec.write({'state': 'submitted', 'date_submit': fields.Datetime.now(), 'reject_reason': False})

    def action_approve(self):
        self._check_approver()
        for rec in self:
            if rec.state != 'submitted':
                raise UserError(_('Hanya KRS berstatus diajukan yang dapat disetujui.'))
            rec._validate_rules()
            for line in rec.line_ids:
                full = self.env['siakad.krs.line'].sudo().search_count(
                    [('class_id', '=', line.class_id.id), ('krs_state', '=', 'approved')])
                if full >= line.class_id.quota:
                    raise ValidationError(_('Kuota kelas %s sudah penuh.', line.class_id.name))
            rec.write({'state': 'approved', 'approver_id': self.env.user.id})
            rec.message_post(body=_('KRS disetujui oleh %s.', self.env.user.name))

    def action_reject(self):
        self._check_approver()
        for rec in self:
            if rec.state != 'submitted':
                raise UserError(_('Hanya KRS berstatus diajukan yang dapat ditolak.'))
            rec.write({'state': 'rejected', 'approver_id': self.env.user.id})
            rec.message_post(body=_('KRS dikembalikan oleh %s.', self.env.user.name))

    def action_set_draft(self):
        """Admin dapat membatalkan persetujuan selama periode belum ditutup."""
        is_admin = self.env.user.has_group('siakad_odoo.group_siakad_admin')
        for rec in self:
            if rec.state == 'approved' and not is_admin:
                raise AccessError(_('Hanya admin akademik yang dapat membatalkan KRS yang telah disetujui.'))
            if rec.period_id.state in ('nilai', 'tutup'):
                raise UserError(_('KRS tidak dapat diubah setelah periode masuk tahap nilai.'))
            rec.write({'state': 'draft'})

    def unlink(self):
        if not self.env.su and any(rec.state != 'draft' for rec in self):
            raise UserError(_('Hanya KRS berstatus draft yang dapat dihapus.'))
        return super().unlink()

    def action_print_khs(self):
        return self.env.ref('siakad_odoo.action_report_khs').report_action(self)


class SiakadKrsLine(models.Model):
    _name = 'siakad.krs.line'
    _description = 'Mata Kuliah pada KRS / Peserta Kelas'
    _order = 'krs_id, class_id'

    krs_id = fields.Many2one('siakad.krs', 'KRS', required=True, ondelete='cascade', index=True)
    class_id = fields.Many2one('siakad.class', 'Kelas', required=True, index=True)
    course_id = fields.Many2one(related='class_id.course_id', store=True)
    sks = fields.Integer(related='class_id.course_id.sks', store=True)
    student_id = fields.Many2one(related='krs_id.student_id', store=True, index=True)
    period_id = fields.Many2one(related='krs_id.period_id', store=True, index=True)
    krs_state = fields.Selection(related='krs_id.state', store=True)
    period_state = fields.Selection(related='krs_id.period_id.state', store=True)
    day = fields.Selection(related='class_id.day')
    time_start = fields.Float(related='class_id.time_start')
    time_end = fields.Float(related='class_id.time_end')
    lecturer_id = fields.Many2one(related='class_id.lecturer_id', store=True)

    score_tugas = fields.Float('Tugas', digits=(5, 2), aggregator='avg')
    score_uts = fields.Float('UTS', digits=(5, 2), aggregator='avg')
    score_uas = fields.Float('UAS', digits=(5, 2), aggregator='avg')
    final_score = fields.Float('Nilai Akhir', compute='_compute_grade', store=True, digits=(5, 2), aggregator='avg')
    letter = fields.Char('Huruf', compute='_compute_grade', store=True)
    point = fields.Float('Bobot', compute='_compute_grade', store=True, digits=(3, 2))
    graded = fields.Boolean('Sudah Dinilai', compute='_compute_grade', store=True)

    attendance_ids = fields.One2many('siakad.attendance', 'line_id', string='Presensi')
    meeting_total = fields.Integer('Pertemuan', compute='_compute_presence', store=True)
    present_count = fields.Integer('Hadir', compute='_compute_presence', store=True)
    presence_pct = fields.Float('Kehadiran (%)', compute='_compute_presence', store=True, digits=(5, 1), aggregator='avg')
    presence_ok = fields.Boolean('Memenuhi Batas Hadir', compute='_compute_presence', store=True)

    _line_uniq = models.Constraint('unique(krs_id, class_id)', 'Kelas yang sama tidak boleh dipilih dua kali pada satu KRS.')

    @api.constrains('score_tugas', 'score_uts', 'score_uas')
    def _check_scores(self):
        for rec in self:
            for val in (rec.score_tugas, rec.score_uts, rec.score_uas):
                if val < 0 or val > 100:
                    raise ValidationError(_('Nilai harus berada pada rentang 0 sampai 100.'))

    @api.constrains('krs_id', 'class_id')
    def _check_class_period(self):
        for rec in self:
            if rec.class_id.period_id != rec.krs_id.period_id:
                raise ValidationError(_('Kelas %s bukan kelas pada periode KRS ini.', rec.class_id.name))
            same_course = rec.krs_id.line_ids.filtered(lambda l: l.course_id == rec.course_id)
            if len(same_course) > 1:
                raise ValidationError(_('Mata kuliah %s dipilih lebih dari satu kali.', rec.course_id.code))

    @api.depends('score_tugas', 'score_uts', 'score_uas', 'class_id.w_tugas', 'class_id.w_uts', 'class_id.w_uas')
    def _compute_grade(self):
        Scale = self.env['siakad.grade.scale']
        for rec in self:
            c = rec.class_id
            total = rec.score_tugas + rec.score_uts + rec.score_uas
            rec.graded = total > 0
            final = ((rec.score_tugas * c.w_tugas + rec.score_uts * c.w_uts + rec.score_uas * c.w_uas) / 100.0
                     if c else 0.0)
            rec.final_score = final
            if rec.graded:
                rec.letter, rec.point = Scale.get_grade(final)
            else:
                rec.letter, rec.point = False, 0.0

    @api.depends('attendance_ids.status')
    def _compute_presence(self):
        minimum = float(self.env['ir.config_parameter'].sudo().get_param('siakad.min_presence', 75))
        for rec in self:
            total = len(rec.attendance_ids)
            present = len(rec.attendance_ids.filtered(lambda a: a.status == 'hadir'))
            rec.meeting_total = total
            rec.present_count = present
            rec.presence_pct = (present * 100.0 / total) if total else 0.0
            rec.presence_ok = (not total) or rec.presence_pct >= minimum

    # ------------------------------------------------------------------ guard
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                krs = self.env['siakad.krs'].browse(vals.get('krs_id'))
                if krs.state != 'draft':
                    raise UserError(_('Mata kuliah hanya dapat ditambahkan pada KRS berstatus draft.'))
                if krs.period_id.state != 'krs':
                    raise UserError(_('Pengisian KRS tidak dibuka untuk periode ini.'))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            keys = set(vals)
            if keys & SCORE_FIELDS:
                for rec in self:
                    if rec.krs_state != 'approved':
                        raise UserError(_('Nilai hanya dapat diisi untuk KRS yang telah disetujui.'))
                    if rec.period_state not in ('berjalan', 'nilai'):
                        raise UserError(_('Nilai terkunci: periode tidak berstatus Perkuliahan atau Input Nilai.'))
            if keys & STRUCT_FIELDS:
                for rec in self:
                    if rec.krs_state != 'draft':
                        raise UserError(_('Mata kuliah pada KRS yang sudah diajukan tidak dapat diubah.'))
        return super().write(vals)

    def unlink(self):
        if not self.env.su and any(rec.krs_state != 'draft' for rec in self):
            raise UserError(_('Mata kuliah hanya dapat dihapus dari KRS berstatus draft.'))
        return super().unlink()

    @api.depends('class_id', 'student_id')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s / %s' % (rec.student_id.nim or '', rec.class_id.name or '')
