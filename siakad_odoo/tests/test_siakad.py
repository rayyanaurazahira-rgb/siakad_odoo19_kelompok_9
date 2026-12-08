from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger


@tagged('post_install', '-at_install', 'siakad')
class TestSiakad(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        group = lambda x: env.ref('siakad_odoo.' + x)
        base_user = env.ref('base.group_user')

        def mk_user(login, grp):
            return env['res.users'].create({
                'name': login, 'login': login, 'email': login + '@t.example',
                'group_ids': [(6, 0, [base_user.id, group(grp).id])]})

        cls.u_admin = mk_user('t_admin', 'group_siakad_admin')
        cls.u_lec1 = mk_user('t_lec1', 'group_siakad_lecturer')
        cls.u_lec2 = mk_user('t_lec2', 'group_siakad_lecturer')
        cls.u_s1 = mk_user('t_s1', 'group_siakad_student')
        cls.u_s2 = mk_user('t_s2', 'group_siakad_student')
        cls.lec1 = env['siakad.lecturer'].create({'name': 'Dosen 1', 'user_id': cls.u_lec1.id})
        cls.lec2 = env['siakad.lecturer'].create({'name': 'Dosen 2', 'user_id': cls.u_lec2.id})
        cls.s1 = env['siakad.student'].create({'name': 'S1', 'nim': 'T001', 'user_id': cls.u_s1.id, 'lecturer_id': cls.lec1.id})
        cls.s2 = env['siakad.student'].create({'name': 'S2', 'nim': 'T002', 'user_id': cls.u_s2.id, 'lecturer_id': cls.lec2.id})
        C = env['siakad.course']
        cls.c1 = C.create({'code': 'T101', 'name': 'Dasar', 'sks': 3})
        cls.c2 = C.create({'code': 'T102', 'name': 'Lanjut', 'sks': 3, 'prerequisite_ids': [(6, 0, cls.c1.ids)]})
        cls.c3 = C.create({'code': 'T103', 'name': 'Bentrok', 'sks': 3})
        cls.c4 = C.create({'code': 'T104', 'name': 'Besar', 'sks': 6})
        cls.past = env['siakad.period'].create({'name': 'Lalu', 'code': 'TP0', 'date_start': '2025-01-01',
                                                'date_end': '2025-06-30', 'state': 'tutup'})
        cls.cur = env['siakad.period'].create({'name': 'Kini', 'code': 'TP1', 'date_start': '2099-01-01',
                                               'date_end': '2099-06-30', 'state': 'krs', 'max_sks': 9})
        K = env['siakad.class']
        mk = lambda course, period, lec, day='1', ts=8.0, te=10.0, **kw: K.create({
            'course_id': course.id, 'period_id': period.id, 'lecturer_id': lec.id,
            'day': day, 'time_start': ts, 'time_end': te, **kw})
        cls.k_past = mk(cls.c1, cls.past, cls.lec1)
        cls.k1 = mk(cls.c1, cls.cur, cls.lec1)
        cls.k2 = mk(cls.c2, cls.cur, cls.lec2, day='2')
        cls.k3 = mk(cls.c3, cls.cur, cls.lec2, day='1', ts=9.0, te=11.0)   # bentrok dengan k1
        cls.k4 = mk(cls.c4, cls.cur, cls.lec2, day='3')
        cls.Krs = env['siakad.krs']

    def _krs(self, student, period, classes, state='draft'):
        krs = self.Krs.create({'student_id': student.id, 'period_id': period.id, 'state': state})
        for cl in classes:
            self.env['siakad.krs.line'].create({'krs_id': krs.id, 'class_id': cl.id})
        return krs

    def _pass_prereq(self, student):
        krs = self.Krs.create({'student_id': student.id, 'period_id': self.past.id, 'state': 'approved'})
        self.env['siakad.krs.line'].create({'krs_id': krs.id, 'class_id': self.k_past.id,
                                            'score_tugas': 80, 'score_uts': 80, 'score_uas': 80})
        return krs

    # ---------------------------------------------------------------- nilai
    def test_01_grade_computation(self):
        krs = self._pass_prereq(self.s1)
        line = krs.line_ids
        # 30/30/40 -> 0.3*90 + 0.3*70 + 0.4*80 = 80  -> AB (3.5)
        line.write({'score_tugas': 90, 'score_uts': 70, 'score_uas': 80})
        self.assertAlmostEqual(line.final_score, 80.0)
        self.assertEqual(line.letter, 'AB')
        self.assertAlmostEqual(line.point, 3.5)
        line.write({'score_tugas': 10, 'score_uts': 10, 'score_uas': 10})
        self.assertEqual(line.letter, 'E')
        with self.assertRaises(ValidationError):
            line.write({'score_uas': 101})

    def test_02_class_weights_must_sum_100(self):
        with self.assertRaises(ValidationError):
            self.k1.w_uas = 50

    def test_03_ipk_and_closed_period_only(self):
        self._pass_prereq(self.s1)
        self.assertEqual(self.s1.total_sks_lulus, 3)
        self.assertEqual(self.s1.passed_course_ids(), self.c1)
        self.assertAlmostEqual(self.s1.ipk, 3.5, places=2)  # 80 -> AB = 3.5

    # ---------------------------------------------------------------- KRS
    def test_10_krs_requires_open_period_and_lines(self):
        krs = self.Krs.create({'student_id': self.s1.id, 'period_id': self.cur.id})
        with self.assertRaises(ValidationError):
            krs.action_submit()   # belum ada mata kuliah

    def test_11_prerequisite_enforced(self):
        krs = self._krs(self.s1, self.cur, [self.k2])
        with self.assertRaisesRegex(ValidationError, 'prasyarat'):
            krs.action_submit()
        self._pass_prereq(self.s1)
        krs.action_submit()
        self.assertEqual(krs.state, 'submitted')

    def test_12_max_sks(self):
        self._pass_prereq(self.s1)
        krs = self._krs(self.s1, self.cur, [self.k2, self.k4])  # 3 + 6 = 9 (batas 9) ok
        krs.action_submit()
        krs2 = self._krs(self.s2, self.cur, [self.k4, self.k1, self.k3])  # 12 > 9
        with self.assertRaisesRegex(ValidationError, 'melebihi batas'):
            krs2.action_submit()

    def test_13_schedule_conflict(self):
        krs = self._krs(self.s2, self.cur, [self.k1, self.k3])
        with self.assertRaisesRegex(ValidationError, 'bentrok'):
            krs.action_submit()

    def test_14_already_passed_course_cannot_be_retaken(self):
        self._pass_prereq(self.s1)
        krs = self._krs(self.s1, self.cur, [self.k1])
        with self.assertRaisesRegex(ValidationError, 'sudah dinyatakan lulus'):
            krs.action_submit()

    def test_15_period_not_open(self):
        self.cur.state = 'berjalan'
        krs = self._krs_with_su(self.s2, self.cur, [self.k1])
        with self.assertRaisesRegex(UserError, 'tidak dibuka'):
            krs.action_submit()

    def _krs_with_su(self, student, period, classes):
        krs = self.Krs.create({'student_id': student.id, 'period_id': period.id})
        for cl in classes:
            self.env['siakad.krs.line'].sudo().create({'krs_id': krs.id, 'class_id': cl.id})
        return krs

    def test_16_approval_by_wali_only(self):
        krs = self._krs(self.s1, self.cur, [self.k1])
        krs.action_submit()
        with self.assertRaises(AccessError):
            krs.with_user(self.u_lec2).action_approve()   # bukan dosen wali s1
        krs.with_user(self.u_lec1).action_approve()
        self.assertEqual(krs.state, 'approved')
        self.assertEqual(krs.approver_id, self.u_lec1)
        self.assertEqual(self.k1.enrolled_count, 1)
        # setelah disetujui mahasiswa tidak dapat mengubah baris
        with self.assertRaises(UserError):
            krs.line_ids.with_user(self.u_s1).write({'class_id': self.k4.id})

    def test_17_admin_can_approve_and_quota(self):
        self.k1.quota = 1
        a = self._krs(self.s1, self.cur, [self.k1])
        b = self._krs(self.s2, self.cur, [self.k1])
        a.action_submit(); b.action_submit()
        a.with_user(self.u_admin).action_approve()
        with self.assertRaisesRegex(ValidationError, 'Kuota'):
            b.with_user(self.u_admin).action_approve()

    def test_18_reject_and_resubmit(self):
        krs = self._krs(self.s1, self.cur, [self.k1])
        krs.action_submit()
        krs.with_user(self.u_lec1).action_reject()
        self.assertEqual(krs.state, 'rejected')
        krs.action_submit()
        self.assertEqual(krs.state, 'submitted')

    def test_19_one_krs_per_period(self):
        self.Krs.create({'student_id': self.s1.id, 'period_id': self.cur.id})
        with self.assertRaises(Exception), mute_logger('odoo.sql_db'):
            with self.cr.savepoint():
                self.Krs.create({'student_id': self.s1.id, 'period_id': self.cur.id})

    # ---------------------------------------------------------------- hak akses
    def test_20_student_sees_only_own_krs(self):
        k1 = self._krs(self.s1, self.cur, [self.k1])
        k2 = self._krs(self.s2, self.cur, [self.k4])
        seen = self.Krs.with_user(self.u_s1).search([])
        self.assertIn(k1, seen)
        self.assertNotIn(k2, seen)
        with self.assertRaises(AccessError):
            k2.with_user(self.u_s1).read(['name'])

    def test_21_student_cannot_write_scores(self):
        krs = self._pass_prereq(self.s1)
        with self.assertRaises(UserError):
            krs.line_ids.with_user(self.u_s1).write({'score_uas': 100})

    def test_22_lecturer_sees_own_students_only(self):
        k1 = self._krs(self.s1, self.cur, [self.k1])    # wali lec1, kelas lec1
        k2 = self._krs(self.s2, self.cur, [self.k4])    # wali lec2, kelas lec2
        seen = self.Krs.with_user(self.u_lec1).search([])
        self.assertIn(k1, seen)
        self.assertNotIn(k2, seen)

    def test_23_student_creates_own_krs_defaults(self):
        Krs = self.Krs.with_user(self.u_s1)
        vals = Krs.default_get(['student_id', 'period_id'])
        self.assertEqual(vals['student_id'], self.s1.id)
        self.assertEqual(vals['period_id'], self.cur.id)
        krs = Krs.create(vals)
        self.env['siakad.krs.line'].with_user(self.u_s1).create({'krs_id': krs.id, 'class_id': self.k1.id})
        krs.with_user(self.u_s1).action_submit()
        self.assertEqual(krs.state, 'submitted')
        other = self.env['siakad.period'].create({'name': 'Lain', 'code': 'TP2', 'date_start': '2098-01-01',
                                                  'date_end': '2098-06-30', 'state': 'krs'})
        with self.assertRaises(AccessError):
            self.env['siakad.krs'].with_user(self.u_s2).create({'student_id': self.s1.id, 'period_id': other.id})

    # ---------------------------------------------------------------- presensi & nilai
    def _approved_running(self):
        krs = self._krs(self.s1, self.cur, [self.k1])
        krs.action_submit(); krs.with_user(self.u_lec1).action_approve()
        self.cur.state = 'berjalan'
        return krs

    def test_30_attendance_flow_and_percent(self):
        krs = self._approved_running()
        line = krs.line_ids
        statuses = ['hadir', 'hadir', 'izin', 'alpa']
        for n, st in enumerate(statuses, 1):
            m = self.env['siakad.meeting'].with_user(self.u_lec1).create({'class_id': self.k1.id, 'number': n})
            m.action_generate_attendance()
            m.attendance_ids.with_user(self.u_lec1).write({'status': st})
            m.action_done()
        self.assertEqual(line.meeting_total, 4)
        self.assertEqual(line.present_count, 2)
        self.assertAlmostEqual(line.presence_pct, 50.0)
        self.assertFalse(line.presence_ok)   # batas 75%
        # generate ulang tidak menggandakan
        self.env['siakad.meeting'].search([('class_id', '=', self.k1.id)]).action_generate_attendance()
        self.assertEqual(line.meeting_total, 4)

    def test_31_lecturer_cannot_manage_other_class_attendance(self):
        self._approved_running()
        with self.assertRaises(AccessError):
            self.env['siakad.meeting'].with_user(self.u_lec2).create({'class_id': self.k1.id, 'number': 1})

    def test_32_meeting_needs_running_period(self):
        with self.assertRaises(UserError):
            self.env['siakad.meeting'].with_user(self.u_admin).create({'class_id': self.k1.id, 'number': 1})

    def test_33_scores_locked_rules(self):
        krs = self._krs(self.s1, self.cur, [self.k1])
        krs.action_submit()
        with self.assertRaisesRegex(UserError, 'disetujui'):
            krs.line_ids.with_user(self.u_lec1).write({'score_uas': 80})
        krs.with_user(self.u_lec1).action_approve()
        with self.assertRaisesRegex(UserError, 'terkunci'):
            krs.line_ids.with_user(self.u_lec1).write({'score_uas': 80})   # periode masih KRS
        self.cur.state = 'berjalan'
        krs.line_ids.with_user(self.u_lec1).write({'score_uas': 80})
        self.assertEqual(krs.line_ids.score_uas, 80)

    def test_34_close_period_requires_all_graded_then_locks(self):
        krs = self._approved_running()
        self.cur.action_open_grading()
        with self.assertRaisesRegex(UserError, 'belum memiliki nilai'):
            self.cur.action_close()
        krs.line_ids.with_user(self.u_lec1).write({'score_tugas': 90, 'score_uts': 80, 'score_uas': 85})
        self.cur.action_close()
        self.assertEqual(self.cur.state, 'tutup')
        with self.assertRaisesRegex(UserError, 'terkunci'):
            krs.line_ids.with_user(self.u_lec1).write({'score_uas': 100})
        self.assertGreater(krs.ips, 0)
        self.assertEqual(self.s1.passed_course_ids(), self.c1)

    def test_35_period_cannot_start_with_pending_krs(self):
        krs = self._krs(self.s1, self.cur, [self.k1])
        krs.action_submit()
        with self.assertRaisesRegex(UserError, 'diajukan'):
            self.cur.action_start()

    # ---------------------------------------------------------------- laporan
    def test_40_reports_render(self):
        krs = self._pass_prereq(self.s1)
        html = self.env['ir.actions.report']._render_qweb_html('siakad_odoo.action_report_khs', krs.ids)[0]
        self.assertIn(b'T101', html)
        html = self.env['ir.actions.report']._render_qweb_html('siakad_odoo.action_report_transcript', self.s1.ids)[0]
        self.assertIn(b'T101', html)

    # ---------------------------------------------------------------- Scrum / Kanban
    def test_50_sprint_delay_metrics(self):
        project = self.env.ref('siakad_odoo.project_siakad')
        done_stage = self.env.ref('siakad_odoo.stage_selesai')
        back = self.env.ref('siakad_odoo.stage_backlog')
        sprint = self.env['siakad.sprint'].create({'name': 'S-uji', 'date_start': '2020-01-01', 'date_end': '2020-01-14'})
        now = fields.Datetime.now()
        T = self.env['project.task']
        late = T.create({'name': 'late', 'project_id': project.id, 'stage_id': back.id, 'sprint_id': sprint.id,
                         'date_deadline': fields.Datetime.subtract(now, days=3)})
        ontime = T.create({'name': 'ontime', 'project_id': project.id, 'stage_id': back.id, 'sprint_id': sprint.id,
                           'date_deadline': fields.Datetime.add(now, days=1)})
        open_task = T.create({'name': 'open', 'project_id': project.id, 'stage_id': back.id, 'sprint_id': sprint.id})
        (late | ontime).write({'stage_id': done_stage.id})
        self.assertTrue(late.is_done)
        self.assertEqual(late.delay_days, 3)
        self.assertTrue(late.is_late)
        self.assertEqual(ontime.delay_days, -1)
        self.assertFalse(open_task.is_done)
        self.assertEqual(sprint.task_count, 3)
        self.assertEqual(sprint.done_count, 2)
        self.assertEqual(sprint.late_count, 1)
        self.assertAlmostEqual(sprint.avg_delay, 1.0)   # (3 + -1) / 2
        self.assertAlmostEqual(sprint.completion_pct, 66.7, places=1)
        # tugas dikembalikan -> tidak lagi dihitung selesai
        late.write({'stage_id': back.id})
        self.assertFalse(late.is_done)
        self.assertEqual(late.delay_days, 0)

    def test_51_sprint_finish_carries_over_open_tasks(self):
        project = self.env.ref('siakad_odoo.project_siakad')
        back = self.env.ref('siakad_odoo.stage_backlog')
        Sp = self.env['siakad.sprint']
        a = Sp.create({'name': 'A', 'date_start': '2030-01-01', 'date_end': '2030-01-14', 'state': 'active'})
        b = Sp.create({'name': 'B', 'date_start': '2030-01-15', 'date_end': '2030-01-28'})
        t = self.env['project.task'].create({'name': 'x', 'project_id': project.id, 'stage_id': back.id, 'sprint_id': a.id})
        a.action_finish()
        self.assertEqual(t.sprint_id, b)
        self.assertEqual(t.carry_count, 1)
        self.assertEqual(a.state, 'done')
        self.assertEqual(b.carried_count, 1)

    def test_52_seed_data_fitgap_matches_paper(self):
        Req = self.env['siakad.requirement']
        self.assertEqual(Req.search_count([]), 12)
        self.assertEqual(Req.search_count([('fitgap', '=', 'fit')]), 1)
        self.assertEqual(Req.search_count([('fitgap', '=', 'config')]), 7)
        self.assertEqual(Req.search_count([('fitgap', '=', 'gap')]), 4)
        groups = Req.read_group([], ['pct_gap:avg'], [])
        self.assertAlmostEqual(groups[0]['pct_gap'], 100 * 4 / 12, places=1)
        self.assertEqual(self.env['project.task'].search_count([('project_id', '=', self.env.ref('siakad_odoo.project_siakad').id),
                                                               ('requirement_id', '!=', False)]), 12)

    def test_53_failed_test_case_creates_backlog_task(self):
        case = self.env.ref('siakad_odoo.test_krs_02')
        with self.assertRaises(UserError):
            case.action_create_fix_task()
        case.action_fail()
        case.action_create_fix_task()
        self.assertTrue(case.fix_task_id)
        self.assertEqual(case.fix_task_id.stage_id, self.env.ref('siakad_odoo.stage_backlog'))

    # ---------------------------------------------------------------- evaluasi
    def test_60_eval_metrics_and_sus(self):
        E = self.env['siakad.eval.session']
        for st in ('mandiri', 'mandiri', 'bantuan', 'belum'):
            E.create({'participant': 'M01', 'role': 'mahasiswa', 'task': 'krs_mhs', 'status': st, 'duration_sec': 100})
        data = E.read_group([('participant', '=', 'M01')], ['pct_independent:avg', 'pct_assisted:avg', 'pct_failed:avg'], [])[0]
        self.assertAlmostEqual(data['pct_independent'], 50.0)
        self.assertAlmostEqual(data['pct_assisted'], 25.0)
        self.assertAlmostEqual(data['pct_failed'], 25.0)
        # jawaban terbaik: ganjil=5, genap=1 -> skor 100; semua 3 -> 50
        self.assertEqual(E.sus_from_answers([5, 1] * 5), 100.0)
        self.assertEqual(E.sus_from_answers([3] * 10), 50.0)
        with self.assertRaises(UserError):
            E.sus_from_answers([3] * 9)
