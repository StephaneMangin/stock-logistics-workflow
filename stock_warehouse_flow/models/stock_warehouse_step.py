# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class StockWarehouseStep(models.Model):
    _name = "stock.warehouse.step"
    _description = "Warehouse Step"
    _order = "warehouse_id, sequence, id"
    _check_company_auto = True

    warehouse_id = fields.Many2one(
        "stock.warehouse", required=True, ondelete="cascade", index=True
    )
    company_id = fields.Many2one(related="warehouse_id.company_id", store=True)
    sequence = fields.Integer(default=10)
    picking_type_id = fields.Many2one(
        "stock.picking.type",
        string="Operation Type",
        required=True,
        check_company=True,
        domain="[('warehouse_id', '=', warehouse_id)]",
    )
    location_src_id = fields.Many2one(
        "stock.location",
        string="From",
        compute="_compute_location_src_id",
        store=True,
        readonly=False,
        precompute=True,
        required=True,
        check_company=True,
    )
    location_dest_id = fields.Many2one(
        "stock.location",
        string="To",
        compute="_compute_location_dest_id",
        store=True,
        readonly=False,
        precompute=True,
        required=True,
        check_company=True,
    )
    flow_ids = fields.Many2many(
        "stock.warehouse.flow",
        string="Reserved to",
        check_company=True,
        context={"active_test": False},
        domain="[('warehouse_id', '=', warehouse_id)]",
        help="The flows the step serves; empty, it serves them all.",
    )

    @api.depends("picking_type_id")
    def _compute_location_src_id(self):
        for step in self:
            step.location_src_id = step.picking_type_id.default_location_src_id

    @api.depends("picking_type_id")
    def _compute_location_dest_id(self):
        for step in self:
            step.location_dest_id = step.picking_type_id.default_location_dest_id

    @api.constrains("warehouse_id", "location_src_id", "location_dest_id", "flow_ids")
    def _check_flow_served_once(self):
        for step in self:
            twin_steps = step.warehouse_id.step_ids.filtered(
                lambda other, step=step: (
                    other != step
                    and other.location_src_id == step.location_src_id
                    and other.location_dest_id == step.location_dest_id
                )
            )
            if any(step._shares_flows(twin_step) for twin_step in twin_steps):
                raise ValidationError(
                    self.env._(
                        "The warehouse %(warehouse)s has two steps from "
                        "%(departure)s to %(arrival)s for the same flows: reserve "
                        "each to its own flows.",
                        warehouse=step.warehouse_id.display_name,
                        departure=step.location_src_id.display_name,
                        arrival=step.location_dest_id.display_name,
                    )
                )

    def _serves(self, flow):
        """Tell whether the step serves a flow, or all when none is given."""
        self.ensure_one()
        return not flow or not self.flow_ids or flow in self.flow_ids

    def _shares_flows(self, step):
        """Tell whether two steps serve a flow in common."""
        self.ensure_one()
        return bool(
            not self.flow_ids or not step.flow_ids or self.flow_ids & step.flow_ids
        )
