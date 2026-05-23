from odoo import fields,api,models, _
from odoo.exceptions import ValidationError
from datetime import datetime,timedelta

class SmartWarehouseZone(models.Model):
    _name = 'smart.warehouse.zone'
    _description = 'Warehouse Storage Zone'
    _inherit = ['mail.thread', 'mail.activity.mixin'] 

    name = fields.Char(string="Zone Name",required=True)
    code = fields.Char(string="Zone Code",required=True)
    warehouse_id = fields.Many2one('stock.warehouse',string="Warehouse",required=True)
    capacity = fields.Float(string="Total Capacity (sq ft)")
    location_id = fields.Many2one('stock.location',string="Internal Location")
    zone_type = fields.Selection([

        ('standard','Standard'),
        ('cold','Cold Storage'),
        ('hazardous','Hazardous'),
        ('fragile','Fragile Area'),
    ],string="Storage Type",defualt="standard",required=True)

    occupancy_status = fields.Selection([

        ('empty', 'Empty'),
        ('normal', 'Normal'),
        ('near_full', 'Near Full'),
        ('full', 'Overloaded')
    ],string="Occupancy Status",compute="_compute_occupancy_status",store=True)

    current_stock_lines = fields.One2many('stock.quant','location_id',string="Current Inventory",compute="_compute_stock_lines")
    move_history_lines = fields.One2many('stock.move.line',compute="_compute_history_lines",string="Movement History")    

    is_fast_exit_zone = fields.Boolean(string="Is Fast-Exit Zone?",help="Check if this zone is near the delivery gate.")
    is_maintenance_mode = fields.Boolean(string="In Maintenance",default=False,tracking=True)

    reserved_stock = fields.Float(string="Reserved Incoming", compute="_compute_reserved_stock", store=False)
    total_expected_percent = fields.Float(string="Total Expected %", compute="_compute_reserved_stock", store=False)

    current_stock = fields.Float(string="Current Stock", compute="_compute_current_stock", store=False)
    occupied_percent = fields.Float(string="Occupancy %", compute="_compute_current_stock", store=False)

    @api.depends('occupied_percent')
    def _compute_occupancy_status(self):
        for rec in self:
            if rec.occupied_percent <= 0:
                rec.occupancy_status = 'empty'
            elif rec.occupied_percent <= 80:
                rec.occupancy_status = 'normal'
            elif rec.occupied_percent <=100:
                rec.occupancy_status = 'near_full'
            else:
                rec.occupancy_status = 'full'
    
    @api.depends('location_id')
    def _compute_occupancy(self):
        for rec in self:
            if rec.location_id:
                quants = self.env['stock.quant'].search([

                    ('location_id','=',rec.location_id.id),
                    ('quantity','>',0)
                ])
                rec.current_stock = sum(quants.mapped('quantity'))
                
                if rec.capacity > 0:
                    rec.occupied_percent = (rec.current_stock / rec.capacity) * 100
                else:
                    rec.occupied_percent = 0

    @api.depends('location_id','capacity')
    def _compute_current_stock(self):
        for rec in self:

            rec.current_stock = 0.0
            rec.occupied_percent = 0.0

            qty = 0.0
            if rec.location_id:
                quants = self.env['stock.quant'].sudo().search([

                    ('location_id', '=',rec.location_id.id)
                ])

                qty = sum(quants.mapped('quantity'))

                rec.current_stock = qty
                rec.occupied_percent = (qty / rec.capacity * 100) if rec.capacity > 0 else 0.0

            if isinstance(rec.id, int) and rec.occupied_percent >= 90:
                rec.action_check_space_optimization()
    
    @api.depends('location_id', 'current_stock', 'capacity')
    def _compute_reserved_stock(self):
        for rec in self:

            rec.reserved_stock = 0.0
            rec.total_expected_percent = 0.0

            incoming_qty = 0.0
            if rec.location_id:
                incoming_moves = self.env['stock.move'].sudo().search([

                    ('location_dest_id', '=', rec.location_id.id),
                    ('state', 'in',['confirmed', 'assigned', 'partially_available'])
                ])
                incoming_qty = sum(incoming_moves.mapped('product_uom_qty'))

            rec.reserved_stock = incoming_qty

            if rec.capacity > 0:
                total_stock = rec.current_stock + incoming_qty
                rec.total_expected_percent = (total_stock / rec.capacity) * 100
            else:
                rec.total_expected_percent = 0.0
           
    @api.constrains('code')
    def _check_unique_code(self):
        for record in self:
            domain = [('code','=',record.code)]
            if record._origin.id:
                domain.append(('id','!=',record._origin.id))
            if self.search_count(domain) > 0:
                raise ValidationError(_("Zone Code '%s' already exists!")% record.code)
    
    @api.constrains('occupied_percent')
    def _check_overcapacity(self):
        for rec in self:
            if rec.occupied_percent > 100:
                rec.message_post(body="⚠ WARNING: Zone capacity exceeded! Please redistribute stock.", 
                                 subtype_xmlid="mail.mt_note")
    
                
    def action_open_transfer_wizard(self):
        self.ensure_one()

        all_other_zone = self.env['smart.warehouse.zone'].search([

            ('id','!=',self.id),
            ('warehouse_id','=',self.warehouse_id.id)
        ])

        suggested_zone = False

        for zone in all_other_zone:
            if zone.occupied_percent <20:
                suggested_zone = zone
                break

        return {

            'name':_('Transfer Stock'),
            'type':'ir.actions.act_window',
            'res_model':'zone.transfer.wizard',
            'view_mode':'form',
            'target':'new',
            'context': {
                'default_source_zone_id': self.id,
                'default_target_zone_id': suggested_zone.id if suggested_zone else False,
            }
        }

    def action_check_space_optimization(self):
        for rec in self:
            all_other_zones = self.env['smart.warehouse.zone'].search([

                ('id', '!=', rec.id),
                ('warehouse_id', '=', rec.warehouse_id.id)
            ])

            suggested_zone = False

            for zone in all_other_zones:
                if zone.occupied_percent <20:
                    suggested_zone = zone
                    break

            summary = "Space Optimization Required"

            if suggested_zone:
                limit = rec.current_stock * 0.50
                note = (f"Zone {rec.name} is {rec.occupied_percent:.1f}% full. No empty zones found!"
                        f"Suggesting move of up to {limit:.2} units to {suggested_zone.name}")
            else:
                note = f"Critical: Zone {rec.name} is {rec.occupied_percent:.1f}% full. No empty zones found!"

            existing_activity = self.env['mail.activity'].search([

                ('res_id', '=',rec.id),
                ('res_model_id', '=', self.env['ir.model']._get_id('smart.warehouse.zone')),
                ('summary','=',summary)
            ])

            if not existing_activity:
                rec.activity_schedule(

                    'mail.mail_activity_data_todo',
                    user_id=self.env.user.id,
                    summary=summary,
                    note=note
                )    

    def action_consolidate_expiring_stock(self):
        criticl_date = datetime.now().date() + timedelta(days=30)

        target_zone = self.env['smart.warehouse.zone'].search([

            ('is_fast_exit_zone','=',True)
        ],limit=1)

        if not target_zone:
            raise ValidationError("First mark one of the zones as the 'Fast-Exit-Zone'!")
        
        expiring_products = self.env['product.product'].search([

            ('expiry_date','<=',criticl_date),
            ('expiry_date', '!=', False)
        ])

        if expiring_products:
            message = f"Alert! {len(expiring_products)} Products are getting expire. Move them to the {target_zone.name}"
            notif_type = 'warning'
        else:
            message = f"No Product is Near to Expiring Everything is Fresh"
            notif_type = 'success'
        return {

                'type':'ir.actions.client',
                'tag':'display_notification',
                'params':{

                    'title':'FEFO Alert!',
                    'message':message,
                    'sticky':True,
                    'type': notif_type,
                }
            }
    
    def action_toggle_maintenance(self):
        for rec in self:
            rec.is_maintenance_mode = not rec.is_maintenance_mode
        
        status = "Maintenance Mode ON" if rec.is_maintenance_mode else "Maintenance Mode OFF"
        return {

            'type':'ir.actions.client',
            'tag':'display_notification',
            'params':{

                'title': rec.name,
                'message':status,
                'type':'warning' if rec.is_maintenance_mode else 'success',
                'sticky':False,
            }
        }
    
    def _compute_stock_lines(self):
        for rec in self:
            rec.current_stock_lines = self.env['stock.quant'].sudo().search([
                ('location_id', '=', rec.location_id.id),
                ('quantity', '>', 0)
            ])

    def _compute_history_lines(self):
        for rec in self:
            rec.move_history_lines = self.env['stock.move.line'].search([
                '|',
                ('location_id','=',rec.location_id.id),
                ('location_dest_id','=',rec.location_id.id),
                ('state','=','done'),
            ],limit=50,order="date desc")