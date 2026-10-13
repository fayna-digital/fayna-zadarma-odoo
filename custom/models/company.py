from odoo import fields, models


class Company(models.Model):
    _inherit = 'res.company'

    binotel_key = fields.Char('Binotel key')
    binotel_secret = fields.Char('Binotel secret')
    binotel_company_id = fields.Char('Binotel company id')
