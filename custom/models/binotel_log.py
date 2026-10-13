from odoo import fields, models


class BinotelIntegrationLog(models.Model):
    _name = 'binotel.log'
    _description = 'Binotel integration log'
    _order = 'event_time desc'

    event_time = fields.Datetime('Event time')
    event_type = fields.Selection(
        [('incoming', 'Incoming'), ('outgoing', 'Outgoing')], 'Event type'
    )
    send_data = fields.Text('Send data')
    received_data = fields.Text('received data')

    def save_to_log(self, event_type, send_data, received_data):
        log_events = (
            self.env['ir.config_parameter'].sudo().get_param('binotel_connect.log_events', False)
        )
        if not log_events:
            return

        rec_data = {
            'event_time': fields.Datetime.now(),
            'event_type': event_type,
            'send_data': send_data,
            'received_data': received_data,
        }
        self.env['binotel.log'].sudo().create(rec_data)
