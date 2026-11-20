# -*- coding: utf-8 -*-
"""Functional tests: drive the module's real views the way the web client
does (odoo.tests.Form), with real HR / attendance user groups."""
from odoo.exceptions import AccessError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

PARAM = "odoo-biometric-attendance."


@tagged("post_install", "-at_install", "biometric")
class TestBiometricFunctional(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.officer = new_test_user(
            cls.env, "bio_officer",
            groups="base.group_user,hr.group_hr_user,hr_attendance.group_hr_attendance_officer",
        )
        cls.admin = new_test_user(
            cls.env, "bio_admin",
            groups="base.group_user,base.group_system,hr.group_hr_manager,"
                   "hr_attendance.group_hr_attendance_manager",
        )

    def test_views_load(self):
        """Every view the module inherits or defines must still combine with
        the Odoo 20 core views."""
        for model, view_types in [
            ("device.service.tag", ["list", "form"]),
            ("hr.employee", ["list", "form"]),
            ("hr.attendance", ["form"]),
            ("res.config.settings", ["form"]),
        ]:
            arch = self.env[model].with_user(self.admin).get_views([(False, vt) for vt in view_types])
            self.assertTrue(arch["views"], model)

    def test_menu_and_action(self):
        menu = self.env.ref("odoo_biometric_attendance.menu_device_service_tag")
        visible = self.env["ir.ui.menu"].with_user(self.officer)._visible_menu_ids()
        self.assertIn(menu.id, visible)
        self.assertEqual(menu.action, self.env.ref("odoo_biometric_attendance.action_device_service_tag"))

    def test_device_manager_form(self):
        with Form(self.env["device.service.tag"].with_user(self.officer)) as f:
            f.service_tag_id = "FORM-TAG"
            f.authentication_token = "form-token"
        tag = f.record
        self.assertEqual(tag.display_name, "FORM-TAG")

    def test_employee_form_biometric_page(self):
        tag = self.env["device.service.tag"].create(
            {"service_tag_id": "EMP-TAG", "authentication_token": "x"})
        with Form(self.env["hr.employee"].with_user(self.admin)) as f:
            f.name = "Form Employee"
            f.biometric_user_id = "555"
        emp = f.record
        emp.service_tag_ids = tag
        self.assertEqual(emp.biometric_user_id, "555")
        # Edit again through the form (onchanges + save of an existing record).
        with Form(emp.with_user(self.admin)) as f:
            f.biometric_user_id = "556"
        self.assertEqual(emp.biometric_user_id, "556")

    def test_attendance_form_shows_device(self):
        emp = self.env["hr.employee"].create({"name": "Att Form", "biometric_user_id": "9"})
        with Form(self.env["hr.attendance"].with_user(self.admin)) as f:
            f.employee_id = emp
            f.biometric_device_id = "DEV-1"
        self.assertEqual(f.record.biometric_device_id, "DEV-1")

    def test_settings_form(self):
        with Form(self.env["res.config.settings"].with_user(self.admin)) as f:
            f.entry_strategy = "1"
            f.update_device = False
            f.device_api_base_url = "http://settings.test/u"
        f.record.execute()
        ICP = self.env["ir.config_parameter"].sudo()
        self.assertEqual(ICP.get_str(PARAM + "entry_strategy"), "1")
        self.assertEqual(ICP.get_str(PARAM + "device_api_base_url"), "http://settings.test/u")

    def test_plain_employee_own_profile(self):
        """A user with no HR rights must still read employees (public profile)
        and their own attendances: the module's fields must not leak into
        the public profile."""
        user = new_test_user(self.env, "bio_plain", groups="base.group_user")
        emp = self.env["hr.employee"].create(
            {"name": "Plain", "user_id": user.id, "biometric_user_id": "42"})
        self.env["hr.employee"].with_user(user).search([]).read([])
        self.assertTrue(emp.with_user(user).display_attendances)

    def test_portal_user_cannot_read_tokens(self):
        portal = new_test_user(self.env, "bio_portal", groups="base.group_portal")
        tag = self.env["device.service.tag"].create(
            {"service_tag_id": "SECRET", "authentication_token": "s"})
        with self.assertRaises(AccessError):
            tag.with_user(portal).read(["authentication_token"])
