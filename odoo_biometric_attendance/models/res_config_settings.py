# -*- coding: utf-8 -*-
from odoo import fields, models

DEFAULT_DEVICE_API_BASE_URL = "http://robot.camsunit.com/external/1.0/user"


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    entry_strategy = fields.Selection(
        [
            ("1", "First Record as Check-In, Last as Check-Out"),
            ("2", "Use Recorded Times for Check-In/Out"),
            ("3", "Alternate Records as Check-In/Out Starting with Check-In"),
        ],
        string="Attendance Entry Strategy",
        default="2",
        config_parameter="odoo-biometric-attendance.entry_strategy",
        help="Determines how the attendance records are interpreted. "
        "Option 1 treats the first record of the day as check-in and the "
        "last as check-out. Option 2 uses the actual times recorded by the "
        "device. Option 3 alternates between check-in and check-out for each "
        "record, starting with check-in.",
    )
    update_device = fields.Boolean(
        "Update Device Automatically",
        config_parameter="odoo-biometric-attendance.update_device",
    )
    device_api_base_url = fields.Char(
        "Device API Base URL",
        default=DEFAULT_DEVICE_API_BASE_URL,
        config_parameter="odoo-biometric-attendance.device_api_base_url",
        help="Base URL of the device API.",
    )
