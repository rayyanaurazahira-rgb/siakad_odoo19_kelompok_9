from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

DAYS = [('1', 'Senin'), ('2', 'Selasa'), ('3', 'Rabu'), ('4', 'Kamis'),
        ('5', 'Jumat'), ('6', 'Sabtu'), ('7', 'Minggu')]


class SiakadClass(models.Model):
    _name = 'siakad.class'
    _description = 'Kelas Perkuliahan'
    _inherit = ['mail.thread']
    _order = 'period_id desc, course_id, section'

    name = fields.Char(compute='_compute_name', store=True)
    course_id = fields.Many2one('siakad.course', 'Mata Kuliah', required=True, tracking=True)
    period_id = fields.Many2one('siakad.period', 'Periode', required=True, tracking=True)
    section = fields.Char('Kelas', default='A', required=True)
    lecturer_id = fields.Many2one('siakad.lecturer', 'Dosen Pengampu', required=True, tracking=True)
    day = fields.Selection(DAYS, 'Hari', required=True, default='1')
    time_start = fields.Float('Jam Mulai', default=8.0, required=True)
    time_end = fields.Float('Jam Selesai', default=10.0, required=True)
    room = fields.Char('Ruang')
    quota = fields.Integer('Kuota', default=40, required=True)
    w_tugas = fields.Integer('Bobot Tugas (%)', default=30, required=True)
    w_uts = fields.Integer('Bobot UTS (%)', default=30, required=True)
    w_uas = fields.Integer('Bobot UAS (%)', default=40, required=True)
    sks = fields.Integer(related='course_id.sks', store=True)
    line_ids = fields.One2many('siakad.krs.line', 'class_id', string='Peserta (KRS)')
    enrolled_count = fields.Integer('Terdaftar', compute='_compute_enrolled', store=True)
    meeting_ids = fields.One2many('siakad.meeting', 'class_id', string='Pertemuan')
    meeting_count = fields.Integer(compute='_compute_meeting_count')
    period_state = fields.Selection(related='period_id.state')

    _class_uniq = models.Constraint('unique(course_id, period_id, section)', 'Kelas dengan mata kuliah, periode, dan nama kelas yang sama sudah ada.')

    @api.depends('course_id.code', 'section', 'period_id.code')
    def _compute_name(self):
        for rec in self:
            rec.name = '%s-%s (%s)' % (rec.course_id.code or '?', rec.section or '', rec.period_id.code or '?')

    @api.depends('line_ids.krs_state')
    def _compute_enrolled(self):
        for rec in self:
            rec.enrolled_count = len(rec.line_ids.filtered(lambda l: l.krs_state == 'approved'))

    def _compute_meeting_count(self):
        for rec in self:
            rec.meeting_count = len(rec.meeting_ids)

    @api.constrains('w_tugas', 'w_uts', 'w_uas')
    def _check_weights(self):
        for rec in self:
            if min(rec.w_tugas, rec.w_uts, rec.w_uas) < 0 or rec.w_tugas + rec.w_uts + rec.w_uas != 100:
                raise ValidationError(_('Total bobot penilaian harus tepat 100%.'))

    @api.constrains('time_start', 'time_end', 'quota')
    def _check_time_quota(self):
        for rec in self:
            if rec.time_start >= rec.time_end:
                raise ValidationError(_('Jam mulai harus sebelum jam selesai.'))
            if rec.quota <= 0:
                raise ValidationError(_('Kuota harus lebih dari nol.'))

    def action_view_meetings(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Pertemuan'), 'res_model': 'siakad.meeting',
            'view_mode': 'list,form', 'domain': [('class_id', '=', self.id)],
            'context': {'default_class_id': self.id},
        }

    def action_view_participants(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Input Nilai'), 'res_model': 'siakad.krs.line',
            'view_mode': 'list,form', 'view_id': self.env.ref('siakad_odoo.view_krs_line_grade_list').id,
            'domain': [('class_id', '=', self.id), ('krs_state', '=', 'approved')],
        }

    @api.depends('name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s - %s' % (rec.name, rec.course_id.name) if rec.course_id else rec.name


class SiakadMeeting(models.Model):
    _name = 'siakad.meeting'
    _description = 'Pertemuan Kelas'
    _order = 'class_id, number'

    class_id = fields.Many2one('siakad.class', 'Kelas', required=True, ondelete='cascade')
    number = fields.Integer('Pertemuan ke-', required=True)
    date = fields.Date('Tanggal', required=True, default=fields.Date.context_today)
    topic = fields.Char('Materi')
    state = fields.Selection([('draft', 'Draft'), ('done', 'Selesai')], default='draft', required=True)
    attendance_ids = fields.One2many('siakad.attendance', 'meeting_id', string='Presensi')
    present_count = fields.Integer(compute='_compute_present')
    total_count = fields.Integer(compute='_compute_present')
    period_id = fields.Many2one(related='class_id.period_id', store=True)
    lecturer_id = fields.Many2one(related='class_id.lecturer_id', store=True)

    _number_uniq = models.Constraint('unique(class_id, number)', 'Nomor pertemuan sudah ada pada kelas ini.')

    @api.constrains('number')
    def _check_number(self):
        for rec in self:
            if rec.number <= 0:
                raise ValidationError(_('Nomor pertemuan harus lebih dari nol.'))

    @api.depends('attendance_ids.status')
    def _compute_present(self):
        for rec in self:
            rec.total_count = len(rec.attendance_ids)
            rec.present_count = len(rec.attendance_ids.filtered(lambda a: a.status == 'hadir'))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                cls = self.env['siakad.class'].browse(vals.get('class_id'))
                if cls.period_id.state != 'berjalan':
                    raise UserError(_('Pertemuan hanya dapat dibuat saat periode berstatus "Perkuliahan".'))
        return super().create(vals_list)

    def _check_editable(self):
        if not self.env.su:
            for rec in self:
                if rec.class_id.period_id.state not in ('berjalan', 'nilai'):
                    raise UserError(_('Presensi hanya dapat diubah saat periode berjalan.'))

    def action_generate_attendance(self):
        """Buat baris presensi (default hadir) untuk seluruh peserta kelas yang KRS-nya disetujui."""
        for rec in self:
            rec._check_editable()
            lines = rec.class_id.line_ids.filtered(lambda l: l.krs_state == 'approved')
            existing = rec.attendance_ids.mapped('line_id')
            self.env['siakad.attendance'].create([
                {'meeting_id': rec.id, 'line_id': l.id, 'status': 'hadir'} for l in lines - existing])

    def action_done(self):
        for rec in self:
            rec._check_editable()
            if not rec.attendance_ids:
                raise UserError(_('Isi presensi terlebih dahulu (gunakan tombol "Buat Daftar Hadir").'))
            rec.state = 'done'

    def action_draft(self):
        self._check_editable()
        self.state = 'draft'

    @api.depends('class_id', 'number')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s / P%s' % (rec.class_id.name, rec.number)


class SiakadAttendance(models.Model):
    _name = 'siakad.attendance'
    _description = 'Presensi Mahasiswa'
    _order = 'meeting_id, student_id'

    meeting_id = fields.Many2one('siakad.meeting', 'Pertemuan', required=True, ondelete='cascade')
    line_id = fields.Many2one('siakad.krs.line', 'Peserta', required=True, ondelete='cascade')
    student_id = fields.Many2one(related='line_id.student_id', store=True)
    class_id = fields.Many2one(related='meeting_id.class_id', store=True)
    status = fields.Selection([
        ('hadir', 'Hadir'), ('izin', 'Izin'), ('sakit', 'Sakit'), ('alpa', 'Alpa'),
    ], default='hadir', required=True)
    note = fields.Char('Catatan')

    _att_uniq = models.Constraint('unique(meeting_id, line_id)', 'Mahasiswa sudah tercatat pada pertemuan ini.')

    @api.constrains('meeting_id', 'line_id')
    def _check_same_class(self):
        for rec in self:
            if rec.line_id.class_id != rec.meeting_id.class_id:
                raise ValidationError(_('Peserta bukan anggota kelas pertemuan ini.'))
            if rec.line_id.krs_state != 'approved':
                raise ValidationError(_('KRS peserta belum disetujui.'))

    def _check_editable(self):
        if not self.env.su:
            for rec in self:
                if rec.meeting_id.class_id.period_id.state not in ('berjalan', 'nilai'):
                    raise UserError(_('Presensi hanya dapat diubah saat periode berjalan.'))

    @api.model_create_multi
    def create(self, vals_list):
        recs = super().create(vals_list)
        recs._check_editable()
        return recs

    def write(self, vals):
        self._check_editable()
        return super().write(vals)

    def unlink(self):
        self._check_editable()
        return super().unlink()
