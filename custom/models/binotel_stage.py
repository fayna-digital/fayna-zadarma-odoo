from odoo import fields, models


class BinotelStage(models.Model):
    _name = 'binotel.stage'

    name = fields.Char()
    sequence = fields.Integer(default=1)
    dev_name = fields.Char(readonly=True)
