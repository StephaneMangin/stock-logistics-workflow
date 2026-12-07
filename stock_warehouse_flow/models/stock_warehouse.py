# Copyright 2022 Camptocamp SA
# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)

from odoo import fields, models
from odoo.exceptions import UserError


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    flow_ids = fields.One2many(
        comodel_name="stock.warehouse.flow",
        inverse_name="warehouse_id",
        string="Flows",
    )
    step_ids = fields.One2many("stock.warehouse.step", "warehouse_id")
    supply_ids = fields.One2many("stock.warehouse.supply", "warehouse_id")

    def action_view_all_flows(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id(
            "stock_warehouse_flow.stock_warehouse_flow_action"
        )
        action["domain"] = [("id", "in", self.flow_ids.ids)]
        action["context"] = {"default_warehouse_id": self.id}
        return action

    def _get_steps_leaving(self, location, flow=None):
        """Return the steps of the warehouse leaving a location, for a flow."""
        self.ensure_one()
        return self.step_ids.filtered(
            lambda step: (step.location_src_id == location and step._serves(flow))
        )

    def _get_step(self, location_src, location_dest, flow=None):
        """Return the step of the warehouse from a location to another."""
        self.ensure_one()
        step = self._get_steps_leaving(location_src, flow).filtered(
            lambda step: step.location_dest_id == location_dest
        )
        if not step:
            raise UserError(
                self.env._(
                    "Add to the warehouse %(warehouse)s a step from %(departure)s "
                    "to %(arrival)s.",
                    warehouse=self.display_name,
                    departure=location_src.display_name,
                    arrival=location_dest.display_name,
                )
            )
        return step

    def _get_step_from(self, location, flow=None):
        """Return the only step of the warehouse leaving a location."""
        self.ensure_one()
        steps = self._get_steps_leaving(location, flow)
        if not steps:
            raise UserError(
                self.env._(
                    "Add to the warehouse %(warehouse)s a step leaving %(location)s.",
                    warehouse=self.display_name,
                    location=location.display_name,
                )
            )
        if len(steps) > 1:
            raise UserError(
                self.env._(
                    "The warehouse %(warehouse)s has several steps leaving "
                    "%(location)s: %(destinations)s. Keep one.",
                    warehouse=self.display_name,
                    location=location.display_name,
                    destinations=", ".join(
                        steps.location_dest_id.mapped("display_name")
                    ),
                )
            )
        return steps

    def _get_flow_steps(self, flow, location):
        """Return the steps of a flow from a location of the warehouse.

        The goods go to the preparation zone of the flow, straight when a step
        does, else from step to step. They then follow the only step leaving
        each location until they leave the warehouse.
        """
        self.ensure_one()
        zone = flow.location_id
        start = location
        steps = self.env["stock.warehouse.step"]
        while location != zone:
            step = self._get_steps_leaving(location, flow).filtered(
                lambda step: step.location_dest_id == zone
            ) or self._get_step_from(location, flow)
            if step.location_dest_id.usage not in ("internal", "view"):
                # Leaving the warehouse before the zone: the step to it is missing
                self._get_step(start, zone, flow)
            steps = self._chain_step(steps, step)
            location = step.location_dest_id
        # A zone can group locations, as a view
        while location.usage in ("internal", "view"):
            step = self._get_step_from(location, flow)
            steps = self._chain_step(steps, step)
            location = step.location_dest_id
        return steps

    def _chain_step(self, steps, step):
        """Return the steps followed by a step, refused when it comes back."""
        self.ensure_one()
        if step in steps:
            raise UserError(
                self.env._(
                    "The steps of the warehouse %(warehouse)s come back to "
                    "%(location)s.",
                    warehouse=self.display_name,
                    location=step.location_src_id.display_name,
                )
            )
        return steps + step
