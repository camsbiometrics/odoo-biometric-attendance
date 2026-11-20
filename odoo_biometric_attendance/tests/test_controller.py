# -*- coding: utf-8 -*-
import json
from datetime import datetime

from odoo.tests import HttpCase, tagged

from ..controllers.cams_attendance import CamsAttendance

URL = "/cams/biometric-api3.0/"


@tagged("post_install", "-at_install", "biometric")
class TestBiometricController(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tag = cls.env["device.service.tag"].create(
            {"service_tag_id": "STG1", "authentication_token": "secret"}
        )
        cls.emp = cls.env["hr.employee"].create(
            {"name": "Punch Employee", "biometric_user_id": "77"}
        )
        cls.Att = cls.env["hr.attendance"]

    def _punch(self, log_time, ptype="CheckIn", uid="77", token="secret",
               stgid="STG1", direction=None, raw=None):
        if raw is None:
            raw = json.dumps({"RealTime": {
                "PunchLog": {"UserId": uid, "Type": ptype, "LogTime": log_time},
                "AuthToken": token,
            }})
        url = f"{URL}?stgid={stgid}"
        if direction:
            url += f"&direction={direction}"
        return self.url_open(url, data=raw, headers={"Content-Type": "application/json"})

    def _atts(self):
        """Punch rows only (not Odoo 20 time-rule output rows)."""
        return self.Att.search([
            ("employee_id", "=", self.emp.id),
            ("source_attendance_id", "=", False),
            ("time_rule_id", "=", False),
        ], order="check_in")

    def _spans(self):
        """(check_in, check_out) as punched, with time-rule outputs merged back."""
        return [CamsAttendance._real_span(a) for a in self._atts()]

    # ---- request validation ---------------------------------------------
    def test_missing_stgid(self):
        self.assertEqual(self.url_open(URL, data="{}").status_code, 400)

    def test_bad_direction(self):
        t = "2026-11-20 09:00:00 GMT +0000"
        self.assertEqual(self._punch(t, direction="9").status_code, 400)
        self.assertEqual(self._punch(t, direction="x").status_code, 400)

    def test_invalid_json(self):
        self.assertEqual(self._punch(None, raw="not json").status_code, 400)

    def test_missing_keys(self):
        self.assertEqual(self._punch(None, raw='{"RealTime": {}}').status_code, 400)

    def test_unknown_employee(self):
        r = self._punch("2026-11-20 09:00:00 GMT +0000", uid="nobody")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Employee not found", r.text)

    def test_bad_token(self):
        self.assertEqual(self._punch("2026-11-20 09:00:00 GMT +0000", token="wrong").status_code, 403)
        self.assertFalse(self._atts())

    def test_unknown_service_tag(self):
        self.assertEqual(self._punch("2026-11-20 09:00:00 GMT +0000", stgid="NOPE").status_code, 403)

    def test_bad_time(self):
        self.assertEqual(self._punch("garbage").status_code, 400)

    def test_db_param_not_injectable(self):
        """The public `db` parameter must not be interpolated into SQL."""
        r = self.url_open(URL + "?db=x%27%3B%20SELECT%201%3B--&stgid=STG1", data="{}")
        self.assertEqual(r.status_code, 400)

    # ---- entry strategies -------------------------------------------------
    def test_direction_2_in_out(self):
        self.assertEqual(self._punch("2026-11-20 09:00:00 GMT +0000", "CheckIn", direction="2").status_code, 200)
        self.assertEqual(self._punch("2026-11-20 17:00:00 GMT +0000", "CheckOut", direction="2").status_code, 200)
        self.assertEqual(self._spans(), [(datetime(2026, 11, 20, 9, 0), datetime(2026, 11, 20, 17, 0))])
        self.assertEqual(self._atts().biometric_device_id, "STG1")

    def test_duplicate_punch(self):
        self._punch("2026-11-20 09:00:00 GMT +0000", direction="2")
        r = self._punch("2026-11-20 09:00:00 GMT +0000", direction="2")
        self.assertIn("Duplicate punch", r.text)
        self.assertEqual(len(self._atts()), 1)

    def test_direction_1_first_last(self):
        for t in ("09:00:00", "12:00:00", "18:00:00"):
            self.assertEqual(self._punch(f"2026-11-20 {t} GMT +0000", direction="1").status_code, 200)
        self.assertEqual(self._spans(), [(datetime(2026, 11, 20, 9, 0), datetime(2026, 11, 20, 18, 0))])

    def test_direction_3_alternate(self):
        for t in ("09:00:00", "12:00:00", "13:00:00", "18:00:00"):
            self.assertEqual(self._punch(f"2026-11-20 {t} GMT +0000", direction="3").status_code, 200)
        self.assertEqual([(i.hour, o.hour) for i, o in self._spans()], [(9, 12), (13, 18)])

    def test_default_direction_from_settings(self):
        self.env["ir.config_parameter"].sudo().set_str(
            "odoo-biometric-attendance.entry_strategy", "1")
        for t in ("09:00:00", "12:00:00", "18:00:00"):
            self._punch(f"2026-11-20 {t} GMT +0000")
        self.assertEqual(len(self._atts()), 1)

    def test_duplicate_punch_with_timezone(self):
        """Duplicates must be detected for devices not on GMT (stored in UTC)."""
        self._punch("2026-11-20 09:00:00 GMT +0530", direction="2")
        r = self._punch("2026-11-20 09:00:00 GMT +0530", direction="2")
        self.assertIn("Duplicate punch", r.text)
        self.assertEqual(self._spans(), [(datetime(2026, 11, 20, 3, 30), False)])

    def test_overtime_outputs_survive_reprocessing(self):
        """A long day creates Odoo 20 overtime output rows; later punches the
        same day must neither count them as punches nor leave orphans."""
        for t in ("07:00:00", "21:00:00", "21:30:00"):
            self.assertEqual(self._punch(f"2026-11-20 {t} GMT +0000", direction="1").status_code, 200)
        self.assertEqual(self._spans(), [(datetime(2026, 11, 20, 7, 0), datetime(2026, 11, 20, 21, 30))])
        orphans = self.Att.search([
            ("employee_id", "=", self.emp.id),
            ("source_attendance_id", "=", False),
            ("time_rule_id", "!=", False),
        ])
        self.assertFalse(orphans)
        total = sum(self.Att.search([("employee_id", "=", self.emp.id)]).mapped("worked_hours"))
        self.assertAlmostEqual(total, 14.5)
