from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SiakadSprint(models.Model):
    _name = 'siakad.sprint'
    _description = 'Sprint Scrum'
    _inherit = ['mail.thread']
    _order = 'date_start, id'

    name = fields.Char('Sprint', required=True, tracking=True)
    project_id = fields.Many2one('project.project', 'Proyek', required=True,
                                 default=lambda self: self.env.ref('siakad_odoo.project_siakad', raise_if_not_found=False))
    date_start = fields.Date('Mulai', required=True)
    date_end = fields.Date('Selesai', required=True)
    goal = fields.Text('Sprint Goal')
    state = fields.Selection([('planned', 'Direncanakan'), ('active', 'Berjalan'), ('done', 'Selesai')],
                             default='planned', required=True, tracking=True)
    task_ids = fields.One2many('project.task', 'sprint_id', string='Tugas')
    task_count = fields.Integer('Tugas Terencana', compute='_compute_metrics')
    done_count = fields.Integer('Tugas Selesai', compute='_compute_metrics')
    late_count = fields.Integer('Tugas Terlambat', compute='_compute_metrics')
    carried_count = fields.Integer('Tugas Berpindah Sprint', compute='_compute_metrics')
    avg_delay = fields.Float('Rata-rata Selisih Hari (Δ)', compute='_compute_metrics', digits=(6, 2))
    completion_pct = fields.Float('Penyelesaian (%)', compute='_compute_metrics', digits=(5, 1))

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for rec in self:
            if rec.date_end < rec.date_start:
                raise UserError(_('Tanggal selesai sprint tidak boleh sebelum tanggal mulai.'))

    @api.depends('task_ids.delay_days', 'task_ids.is_done', 'task_ids.carry_count')
    def _compute_metrics(self):
        for rec in self:
            tasks = rec.task_ids
            done = tasks.filtered('is_done')
            rec.task_count = len(tasks)
            rec.done_count = len(done)
            rec.late_count = len(done.filtered(lambda t: t.delay_days > 0))
            rec.carried_count = len(tasks.filtered(lambda t: t.carry_count > 0))
            # rumus (1) paper: Δ = (1/n) Σ (t_aktual - t_rencana) untuk tugas yang selesai
            rec.avg_delay = (sum(done.mapped('delay_days')) / len(done)) if done else 0.0
            rec.completion_pct = (len(done) * 100.0 / len(tasks)) if tasks else 0.0

    def action_start(self):
        for rec in self:
            if rec.state != 'planned':
                raise UserError(_('Hanya sprint berstatus direncanakan yang dapat dimulai.'))
            if self.search_count([('project_id', '=', rec.project_id.id), ('state', '=', 'active'), ('id', '!=', rec.id)]):
                raise UserError(_('Masih ada sprint lain yang berjalan. Selesaikan terlebih dahulu.'))
            rec.state = 'active'

    def action_finish(self):
        """Tutup sprint; tugas yang belum selesai dipindahkan ke sprint berikutnya (carry-over)."""
        for rec in self:
            if rec.state != 'active':
                raise UserError(_('Hanya sprint yang berjalan yang dapat diselesaikan.'))
            open_tasks = rec.task_ids.filtered(lambda t: not t.is_done)
            nxt = self.search([('project_id', '=', rec.project_id.id), ('date_start', '>', rec.date_start),
                               ('state', '=', 'planned')], order='date_start', limit=1)
            if open_tasks and nxt:
                for task in open_tasks:
                    task.write({'sprint_id': nxt.id, 'carry_count': task.carry_count + 1})
                rec.message_post(body=_('%(n)s tugas belum selesai dipindahkan ke %(s)s.', n=len(open_tasks), s=nxt.name))
            rec.state = 'done'

    def action_view_tasks(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Tugas %s', self.name), 'res_model': 'project.task',
            'view_mode': 'kanban,list,form,pivot', 'domain': [('sprint_id', '=', self.id)],
            'context': {'default_sprint_id': self.id, 'default_project_id': self.project_id.id},
        }


class ProjectTask(models.Model):
    _inherit = 'project.task'

    sprint_id = fields.Many2one('siakad.sprint', 'Sprint', tracking=True, index=True)
    requirement_id = fields.Many2one('siakad.requirement', 'Kebutuhan (Fit/Gap)')
    carry_count = fields.Integer('Berpindah Sprint (kali)', default=0, copy=False)
    done_date = fields.Date('Tanggal Selesai Aktual', compute='_compute_delay', store=True)
    delay_days = fields.Integer('Selisih Hari (aktual - rencana)', compute='_compute_delay', store=True,
                                aggregator='avg', help='Nilai positif berarti terlambat.')
    is_done = fields.Boolean('Selesai (stage Selesai)', compute='_compute_delay', store=True)
    is_late = fields.Boolean('Terlambat', compute='_compute_delay', store=True)

    @api.depends('date_end', 'date_deadline', 'stage_id.fold')
    def _compute_delay(self):
        for task in self:
            done = bool(task.stage_id.fold and task.date_end)
            task.is_done = done
            task.done_date = task.date_end.date() if done else False
            if done and task.date_deadline:
                task.delay_days = (task.done_date - task.date_deadline.date()).days
            else:
                task.delay_days = 0
            task.is_late = task.delay_days > 0
