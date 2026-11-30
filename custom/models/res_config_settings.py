from odoo import _, api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    add_leads = fields.Boolean(
        string='Add CRM leads', default=False, config_parameter='binotel_connect.add_leads'
    )
    add_tickets = fields.Boolean(
        string='Add tickets', default=False, config_parameter='binotel_connect.add_tickets'
    )
    auto_archive_calls = fields.Boolean(
        string='Auto archive calls',
        default=False,
        config_parameter='binotel_connect.auto_archive_calls',
    )
    time_to_archive = fields.Integer(
        string='Time to archive calls', config_parameter='binotel_connect.time_to_archive'
    )
    auto_delete_calls = fields.Boolean(
        string='Auto delete calls',
        default=False,
        config_parameter='binotel_connect.auto_delete_calls',
    )
    time_to_delete = fields.Integer(
        string='Time to delete calls', config_parameter='binotel_connect.time_to_delete'
    )

    # BonSens
    binotel_source_id = fields.Many2one(
        'utm.source', string='UTM source for calls', config_parameter='binotel_connect.utm_source'
    )
    lead_type = fields.Selection(
        [('lead', _('Lead')), ('opportunity', _('Opportunity'))],
        'Lead type',
        config_parameter='binotel_connect.lead_type',
        default='lead',
        required=True,
    )
    add_leads_condition = fields.Selection(
        [('on_call_end', _('On call end')), ('on_audio_received', _('On audio received'))],
        'Lead type',
        config_parameter='binotel_connect.add_leads_condition',
        default='on_audio_received',
        required=True,
    )
    # BonSens

    @api.constrains('add_leads')
    def add_crm(self):
        if self.add_leads:
            ir_module_obj = self.env['ir.module.module']
            ir_module_obj.update_list()
            module_ids = ir_module_obj.search([('state', '!=', 'installed'), ('name', '=', 'crm')])
            if module_ids:
                module_ids[0].button_immediate_install()

    @api.constrains('add_tickets')
    def add_helpdesk(self):
        if self.add_tickets:
            ir_module_obj = self.env['ir.module.module']
            ir_module_obj.update_list()
            module_ids = ir_module_obj.search(
                [('state', '!=', 'installed'), ('name', '=', 'helpdesk_mgmt')]
            )
            if module_ids:
                module_ids[0].button_immediate_install()
