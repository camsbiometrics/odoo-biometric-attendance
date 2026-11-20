# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

import requests

PARAM = "odoo-biometric-attendance."


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    # HR-only fields: hr.employee fields without groups that are not mirrored
    # on hr.employee.public raise AccessError for non-HR users (My
    # Attendances, employee smart buttons, ...).
    service_tag_ids = fields.Many2many("device.service.tag", groups="hr.group_hr_user")
    # Not required at ORM level: employees are also created by other apps
    # (user creation, recruitment, imports) that know nothing about devices.
    biometric_user_id = fields.Char("Biometric User ID", groups="hr.group_hr_user")

    def _check_update_device_config(self):
        return self.env["ir.config_parameter"].sudo().get_bool(PARAM + "update_device")

    def _get_device_base_api_url(self):
        return self.env["ir.config_parameter"].sudo().get_str(PARAM + "device_api_base_url")

    def _device_call(self, operation, service_tag):
        """Add/delete this employee on the device behind ``service_tag``."""
        self.ensure_one()
        employee = self.sudo()  # fields are HR-only; callers may not be HR
        data = {"stgid": service_tag.service_tag_id, "uid": employee.biometric_user_id}
        if operation == "add":
            data["uname"] = employee.name
        try:
            requests.post(f"{self._get_device_base_api_url()}/{operation}", data, timeout=10)
        except Exception as e:
            raise UserError(
                _("Error on operation '%(operation)s' for user on %(tag)s: %(error)s",
                  operation=operation, tag=service_tag.service_tag_id, error=e)
            ) from e

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        if self._check_update_device_config():
            for employee in res:
                for tag in employee.sudo().service_tag_ids:
                    employee._device_call("add", tag)
        return res

    def unlink(self):
        if self._check_update_device_config():
            for employee in self:
                for tag in employee.sudo().service_tag_ids:
                    employee._device_call("delete", tag)
        return super().unlink()

    def write(self, vals):
        if not (self._check_update_device_config() and "service_tag_ids" in vals):
            return super().write(vals)
        # Compare tags before/after so every x2many command form is handled.
        before = {employee: employee.sudo().service_tag_ids for employee in self}
        res = super().write(vals)
        for employee, old_tags in before.items():
            new_tags = employee.sudo().service_tag_ids
            for tag in old_tags - new_tags:
                employee._device_call("delete", tag)
            for tag in new_tags - old_tags:
                employee._device_call("add", tag)
        return res
