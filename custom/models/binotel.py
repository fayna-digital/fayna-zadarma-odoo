import base64
import logging
from datetime import datetime, timedelta

import requests
from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)


class BinotelIntegration(models.Model):
    _name = 'binotel.integration'
    _rec_name = 'phone'
    _description = 'Binotel integration'
    _inherit = ['mail.thread.cc', 'mail.activity.mixin']

    def _get_default_stage_id(self):
        # BonSens
        # return self.env['binotel.stage'].search([('name', '=', 'In Progress')])
        return self.env['binotel.stage'].search([('dev_name', '=', 'in_progress')])
        # BonSens

    def _expand_stages(self, states, domain, order):
        stage_ids = self.env['binotel.stage'].search([])
        return stage_ids

    contact_id = fields.Many2one('res.partner', 'Contact')
    phone = fields.Char(string='Phone', related='contact_id.phone')
    call_start_date = fields.Datetime(string='Start date')
    call_type = fields.Selection([('incoming', 'Incoming'), ('outgoing', 'Outgoing')], 'Call type')
    number_employee = fields.Char('Employee number')
    wait_time = fields.Float('Wait time')
    call_time = fields.Float('Call time')
    call_id = fields.Char('Call id')
    company_id = fields.Many2one('res.company', 'Company')
    stage_id = fields.Many2one(
        'binotel.stage',
        index=True,
        tracking=True,
        group_expand='_expand_stages',
        default=_get_default_stage_id,
    )
    call_start_info = fields.Text()
    call_end_info = fields.Text()
    audio_info = fields.Char()
    history_attachment_ids = fields.Many2many(
        'ir.attachment', 'res_model', string='History', compute='compute_history_attachment_ids'
    )
    check_audio = fields.Boolean(default=False)
    stage = fields.Char(compute='compute_stage')
    employee_id = fields.Many2one('hr.employee', string='Employee')
    active = fields.Boolean(default=True)

    # BonSens
    kw_phone_cleaned = fields.Char()
    # BonSens

    @api.model_create_multi
    def create(self, vals_list):
        result = super().create(vals_list)
        return result

    def compute_stage(self):
        for rec in self:
            if rec.stage_id.dev_name == 'in_progress':
                rec.stage = 'in_progress'
            elif rec.stage_id.dev_name == 'done':
                rec.stage = 'done'
            elif rec.stage_id.dev_name == 'cancel':
                rec.stage = 'cancel'
            else:
                rec.stage = False

    def compute_history_attachment_ids(self):
        for rec in self:
            rec.history_attachment_ids = False
            for file in self.env['ir.attachment'].search([('binotel_phone', '=', rec.phone)]):
                rec.history_attachment_ids += file
            return rec.history_attachment_ids

    def arrow_button(self):
        pass

    def audio_cron(self):
        for bino in self.env['binotel.integration'].search([('check_audio', '=', False)]):
            if bino.stage == 'done':
                body = {
                    'key': bino.company_id.binotel_key,
                    'secret': bino.company_id.binotel_secret,
                    'generalCallID': bino.call_id,
                }
                binotel_host = 'https://api.binotel.com/api/4.0/'
                calls = requests.post(
                    binotel_host + 'stats/call-record.json', json=body, timeout=10
                )

                self.env['binotel.log'].save_to_log('outgoing', body, calls.text)

                try:
                    calls = calls.json()
                except Exception as exp:
                    _logger.info(str(exp))
                    continue

                if calls['status'] == 'success':
                    bino.audio_info = calls['url']
                if bino.audio_info:
                    audio = requests.get(bino.audio_info, timeout=10)
                    rec = self.env['ir.attachment'].search(
                        [('name', '=', f'record {bino.call_start_date}.mp3')]
                    )
                    if audio:
                        if not rec or rec.binotel_phone != bino.phone:
                            self.env['ir.attachment'].create(
                                {
                                    'name': f'record {bino.call_start_date}.mp3',
                                    'datas': base64.encodebytes(audio.content),
                                    'type': 'binary',
                                    'res_model': bino._name,
                                    'res_id': bino.id,
                                    'binotel_phone': bino.phone,
                                }
                            )
                            if self.pool.models.get('crm.lead') and self.env[
                                'ir.config_parameter'
                            ].sudo().get_param('binotel_connect.add_leads'):
                                # BonSens
                                # leads = self.env['crm.lead'].search([('partner_id', '=', bino.contact_id.id)])
                                search_domain = [
                                    ('partner_id', '=', bino.contact_id.id),
                                    ('stage_id.is_won', '!=', True),
                                ]
                                leads = self.env['crm.lead'].search(search_domain)
                                # BonSens

                                if leads:
                                    for lead in leads:
                                        self.env['ir.attachment'].create(
                                            {
                                                'name': f'record {str(bino.call_start_date)}.mp3',
                                                'datas': base64.encodebytes(audio.content),
                                                'type': 'binary',
                                                'res_model': 'crm.lead',
                                                'res_id': lead.id,
                                            }
                                        )
                                else:
                                    user = bino.employee_id.user_id

                                    # BonSens
                                    binotel_source_id = (
                                        self.env['ir.config_parameter']
                                        .sudo()
                                        .get_param('binotel_connect.utm_source')
                                    )
                                    binotel_lead_type = (
                                        self.env['ir.config_parameter']
                                        .sudo()
                                        .get_param('binotel_connect.lead_type', 'lead')
                                    )
                                    # BonSens

                                    lead = self.env['crm.lead'].create(
                                        {
                                            'name': _('Call with') + ' ' + bino.contact_id.name,
                                            'partner_id': bino.contact_id.id,
                                            'user_id': user.id,
                                            # BonSens
                                            'source_id': binotel_source_id,
                                            'type': binotel_lead_type,
                                        }
                                    )
                                    self.env['ir.attachment'].create(
                                        {
                                            'name': f'record {str(bino.call_start_date)}.mp3',
                                            'datas': base64.encodebytes(audio.content),
                                            'type': 'binary',
                                            'res_model': 'crm.lead',
                                            'res_id': lead.id,
                                        }
                                    )
                            if self.pool.models.get('helpdesk.ticket') and self.env[
                                'ir.config_parameter'
                            ].sudo().get_param('binotel_connect.add_tickets'):
                                ticket = self.env['helpdesk.ticket'].create(
                                    {
                                        'name': f'New call with {bino.contact_id.name}',
                                        'partner_id': bino.contact_id.id,
                                    }
                                )
                                self.env['ir.attachment'].create(
                                    {
                                        'name': f'record {str(bino.call_start_date)}.mp3',
                                        'datas': base64.encodebytes(audio.content),
                                        'type': 'binary',
                                        'res_model': 'helpdesk.ticket',
                                        'res_id': ticket.id,
                                    }
                                )
                        bino.check_audio = True
            elif bino.stage == 'cancel':
                bino.check_audio = True

    def cron_false_records(self):
        for bino in self.env['binotel.integration'].search(
            [
                ('stage', '=', 'in_progress'),
                ('create_date', '<', datetime.now() - timedelta(days=2)),
            ]
        ):
            bino.unlink()

    def cron_delete_and_archive_records(self):
        auto_archive_calls = (
            self.env['ir.config_parameter'].sudo().get_param('binotel_connect.auto_archive_calls')
        )
        time_to_archive = (
            self.env['ir.config_parameter'].sudo().get_param('binotel_connect.time_to_archive')
        )
        auto_delete_calls = (
            self.env['ir.config_parameter'].sudo().get_param('binotel_connect.auto_delete_calls')
        )
        time_to_delete = (
            self.env['ir.config_parameter'].sudo().get_param('binotel_connect.time_to_delete')
        )
        for rec in self.env['binotel.integration'].search([('stage', 'in', ['done', 'cancel'])]):
            if (
                auto_archive_calls
                and time_to_archive
                and rec.create_date < datetime.now() - timedelta(weeks=int(time_to_archive))
            ):
                rec.active = False
            if (
                auto_delete_calls
                and time_to_delete
                and rec.create_date < datetime.now() - timedelta(weeks=int(time_to_delete))
            ):
                if rec.stage == 'done':
                    content = self.env['ir.attachment'].search(
                        [
                            ('binotel_phone', '=', rec.contact_id.phone),
                            ('res_id', '=', rec.id),
                            ('res_model', '=', rec._name),
                        ]
                    )
                    if content:
                        for audio in content:
                            audio.unlink()
                rec.unlink()
        for rec in self.env['binotel.integration'].search(
            [('stage', 'in', ['done', 'cancel']), ('active', '=', False)]
        ):
            if (
                auto_delete_calls
                and time_to_delete
                and rec.create_date < datetime.now() - timedelta(weeks=int(time_to_delete))
            ):
                if rec.stage == 'done':
                    content = self.env['ir.attachment'].search(
                        [
                            ('binotel_phone', '=', rec.contact_id.phone),
                            ('res_id', '=', rec.id),
                            ('res_model', '=', rec._name),
                        ]
                    )
                    if content:
                        for audio in content:
                            audio.unlink()
                rec.unlink()
