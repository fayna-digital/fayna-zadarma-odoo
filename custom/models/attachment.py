from odoo import fields, models


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    binotel_phone = fields.Char()
