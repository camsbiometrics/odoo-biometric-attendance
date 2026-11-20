# -*- coding: utf-8 -*-
from datetime import datetime
from unittest.mock import patch

from odoo import Command
from odoo.tests import TransactionCase, tagged

PARAM = "odoo-biometric-attendance."
POST = "odoo.addons.odoo_biometric_attendance.models.hr_employee.requests.post"


@tagged("post_install", "-at_install", "biometric")
class TestBiometricModels(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tag_a = cls.env["device.service.tag"].create(
            {"service_tag_id": "TAG-A", "authentication_token": "tok-a"}
        )
        cls.tag_b = cls.env["device.service.tag"].create(
            {"service_tag_id": "TAG-B", "authentication_token": "tok-b"}
        )
        cls.ICP = cls.env["ir.config_parameter"].sudo()
        cls.ICP.set_str(PARAM + "device_api_base_url", "http://device.test/user")

    def _employee(self, **vals):
        vals.setdefault("name", "Bio Employee")
        vals.setdefault("biometric_user_id", "1001")
        return self.env["hr.employee"].create(vals)

    # ---- device.service.tag -------------------------------------------
    def test_service_tag_display_name(self):
        self.assertEqual(self.tag_a.display_name, "TAG-A")

    # ---- hr.employee: must not break other apps --------------------------
    def test_employee_without_biometric_id(self):
        """Other apps (users, recruitment, demo data) create employees without
        a biometric ID; that must keep working."""
        emp = self.env["hr.employee"].create({"name": "Plain Employee"})
        self.assertTrue(emp)

    def test_user_creation_with_employee(self):
        user = self.env["res.users"].create({"name": "Bio User", "login": "bio_user_test"})
        user.action_create_employee()
        self.assertTrue(user.employee_ids)

    # ---- hr.employee: device sync ----------------------------------------
    @patch(POST)
    def test_no_device_sync_when_disabled(self, post):
        self.ICP.set_bool(PARAM + "update_device", False)
        emp = self._employee(service_tag_ids=[Command.set(self.tag_a.ids)])
        emp.write({"service_tag_ids": [Command.set(self.tag_b.ids)]})
        emp.unlink()
        post.assert_not_called()

    @patch(POST)
    def test_device_sync_create(self, post):
        self.ICP.set_bool(PARAM + "update_device", True)
        self._employee(service_tag_ids=[Command.set(self.tag_a.ids)])
        post.assert_called_once()
        url, data = post.call_args.args
        self.assertEqual(url, "http://device.test/user/add")
        self.assertEqual(data["stgid"], "TAG-A")
        self.assertEqual(data["uid"], "1001")

    @patch(POST)
    def test_device_sync_write_set(self, post):
        self.ICP.set_bool(PARAM + "update_device", True)
        emp = self._employee(service_tag_ids=[Command.set(self.tag_a.ids)])
        post.reset_mock()
        emp.write({"service_tag_ids": [Command.set(self.tag_b.ids)]})
        calls = sorted(
            (c.args[0], c.args[1]["stgid"], c.args[1]["uid"]) for c in post.call_args_list
        )
        self.assertEqual(calls, [
            ("http://device.test/user/add", "TAG-B", "1001"),
            ("http://device.test/user/delete", "TAG-A", "1001"),
        ])

    @patch(POST)
    def test_device_sync_write_link_unlink(self, post):
        """The web client sends link/unlink commands, not only (6, 0, ids)."""
        self.ICP.set_bool(PARAM + "update_device", True)
        emp = self._employee(service_tag_ids=[Command.set(self.tag_a.ids)])
        post.reset_mock()
        emp.write({"service_tag_ids": [
            Command.link(self.tag_b.id), Command.unlink(self.tag_a.id),
        ]})
        self.assertEqual(emp.service_tag_ids, self.tag_b)
        urls = sorted(c.args[0] for c in post.call_args_list)
        self.assertEqual(urls, ["http://device.test/user/add", "http://device.test/user/delete"])

    @patch(POST)
    def test_device_sync_unlink_multi(self, post):
        self.ICP.set_bool(PARAM + "update_device", True)
        emps = self._employee(service_tag_ids=[Command.set(self.tag_a.ids)])
        emps |= self._employee(
            name="Second", biometric_user_id="1002",
            service_tag_ids=[Command.set(self.tag_a.ids)],
        )
        post.reset_mock()
        emps.unlink()
        self.assertEqual(sorted(c.args[1]["uid"] for c in post.call_args_list), ["1001", "1002"])

    # ---- hr.attendance ---------------------------------------------------
    def test_attendance_worked_hours_and_name(self):
        emp = self._employee()
        att = self.env["hr.attendance"].create({
            "employee_id": emp.id,
            "check_in": datetime(2026, 11, 20, 9, 0),
            "check_out": datetime(2026, 11, 20, 17, 30),
            "biometric_device_id": "TAG-A",
        })
        # Odoo 20 time rules may split overtime into output rows; the total
        # across the source row and its outputs is the punched duration.
        self.assertAlmostEqual(sum((att | att.overtime_attendance_ids).mapped("worked_hours")), 8.5)
        self.assertIn("Bio Employee", att.display_name)

    def test_attendance_overlap_allowed(self):
        """The module disables the standard overlap checks so raw device data
        is always accepted."""
        emp = self._employee()
        Att = self.env["hr.attendance"]
        Att.create({"employee_id": emp.id, "check_in": datetime(2026, 11, 20, 9, 0)})
        Att.create({"employee_id": emp.id, "check_in": datetime(2026, 11, 20, 9, 5)})
        self.assertEqual(Att.search_count([("employee_id", "=", emp.id)]), 2)

    # ---- res.config.settings --------------------------------------------
    def test_settings_roundtrip(self):
        settings = self.env["res.config.settings"].create({
            "entry_strategy": "3",
            "update_device": True,
            "device_api_base_url": "http://x.test/u",
        })
        settings.execute()
        self.assertEqual(self.ICP.get_str(PARAM + "entry_strategy"), "3")
        self.assertEqual(self.ICP.get_str(PARAM + "device_api_base_url"), "http://x.test/u")
        fresh = self.env["res.config.settings"].create({})
        self.assertEqual(fresh.entry_strategy, "3")
        self.assertTrue(fresh.update_device)
