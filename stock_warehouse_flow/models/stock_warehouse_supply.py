# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import Command, api, fields, models
from odoo.exceptions import UserError, ValidationError


class StockWarehouseSupply(models.Model):
    """Represent the possible supply configurations of a warehouse."""

    _name = "stock.warehouse.supply"
    _description = "Warehouse Supply"
    _order = "warehouse_id, id"
    _check_company_auto = True

    warehouse_id = fields.Many2one(
        "stock.warehouse", required=True, ondelete="cascade", index=True
    )
    company_id = fields.Many2one(related="warehouse_id.company_id", store=True)
    flow_ids = fields.Many2many(
        "stock.warehouse.flow",
        string="Flows",
        check_company=True,
        domain="[('warehouse_id', '=', warehouse_id)]",
    )
    route_ids = fields.Many2many(
        "stock.route",
        "stock_route_warehouse_supply_rel",
        "supply_id",
        "route_id",
        context={"active_test": False},
    )

    @api.depends("warehouse_id.name")
    def _compute_display_name(self):
        for supply in self:
            supply.display_name = self.env._(
                "%(warehouse)s stock", warehouse=supply.warehouse_id.name
            )

    @api.constrains("warehouse_id", "flow_ids")
    def _check_flow_supplied_once(self):
        for supply in self:
            other_supplies = supply.warehouse_id.supply_ids - supply
            shared_flows = other_supplies.flow_ids & supply.flow_ids
            if shared_flows:
                raise ValidationError(
                    self.env._(
                        "%(supply)s is declared twice for %(flows)s: a flow takes "
                        "its goods from a source once.",
                        supply=supply.display_name,
                        flows=", ".join(shared_flows.mapped("name")),
                    )
                )

    def _get_route(self, flow):
        self.ensure_one()
        return self.route_ids.filtered(lambda route: route.flow_id == flow)

    def _get_route_name(self, flow):
        """Return the name of the route, the same whatever the user language."""
        self.ensure_one()
        return f"{self.warehouse_id.name}: {flow.name}"

    def _prepare_route_vals(self, flow):
        self.ensure_one()
        return {
            "company_id": self.company_id.id,
            "flow_id": flow.id,
            "product_selectable": False,
        }

    def _get_routings(self, steps):
        """Return the routings of the stock rules of the steps.

        The first rule answers the demand of the customer and sends the goods
        where its operation type does; the next rules push them on. With the
        outgoing pull rules of the warehouse, each rule answers the demand of
        the next one.
        """
        self.ensure_one()
        if self.warehouse_id.delivery_pull:
            return [
                self.warehouse_id.Routing(
                    step.location_src_id,
                    step.location_dest_id,
                    step.picking_type_id,
                    "pull",
                )
                for step in steps
            ]
        departure = steps[:1]
        departure_type_location = departure.picking_type_id.default_location_dest_id
        if departure.location_dest_id != departure_type_location:
            raise UserError(
                self.env._(
                    "The first step takes the goods where its operation type "
                    "%(operation)s sends them, %(type_location)s, not to "
                    "%(location)s: give them the same destination.",
                    operation=departure.picking_type_id.display_name,
                    type_location=departure_type_location.display_name,
                    location=departure.location_dest_id.display_name,
                )
            )
        routings = [
            self.warehouse_id.Routing(
                step.location_src_id,
                step.location_dest_id,
                step.picking_type_id,
                "push",
            )
            for step in steps
        ]
        routings[0] = routings[0]._replace(
            dest_loc=steps[-1:].location_dest_id, action="pull"
        )
        return routings

    def _prepare_stock_rule_vals_list(self, flow):
        """Return the stock rules of the route.

        A pushed rule only follows the moves going to the end of the route.
        """
        self.ensure_one()
        steps = self.warehouse_id._get_flow_steps(flow, self.warehouse_id.lot_stock_id)
        routings = self._get_routings(steps)
        vals_list = self.warehouse_id._get_rule_values(routings)
        push_domain = self.env["stock.route"]._get_push_domain(
            steps[-1:].location_dest_id
        )
        for sequence, (step, routing, vals) in enumerate(
            zip(steps, routings, vals_list, strict=True)
        ):
            type_location = step.picking_type_id.default_location_dest_id
            vals.update(
                sequence=sequence,
                warehouse_id=step.picking_type_id.warehouse_id.id,
                location_dest_from_rule=self.warehouse_id.delivery_pull
                and step.location_dest_id != type_location,
                propagate_carrier=True,
            )
            if routing.action == "push":
                vals["push_domain"] = str(push_domain)
        return vals_list

    def _release_routes(self, routes):
        """Stop using the routes; those no supply uses any more are archived."""
        self.ensure_one()
        routes.write({"supply_ids": [Command.unlink(self.id)]})
        routes.filtered(lambda route: not route.supply_ids).action_archive()

    def _generate_route(self, flow):
        """Bring the route of a flow in line with the supply, and return it."""
        self.ensure_one()
        route = self._get_route(flow)
        route_vals = self._prepare_route_vals(flow)
        stock_rule_vals_list = self._prepare_stock_rule_vals_list(flow)
        if route._has_content(route_vals, stock_rule_vals_list):
            return route
        if not route:
            route = route.create(
                {
                    "name": self._get_route_name(flow),
                    "supply_ids": [Command.link(self.id)],
                }
            )
        route.write({**route_vals, "active": True})
        route.rule_ids.action_archive()
        route._unarchive_or_create_rules(stock_rule_vals_list)
        return route

    def _generate_routes(self):
        """Bring the generated routes in line with the supplies."""
        for supply in self:
            # An archived warehouse serves none of its flows
            flows = supply.flow_ids.filtered(lambda flow: flow.warehouse_id.active)
            for flow in flows:
                supply._generate_route(flow)
            unused_routes = supply.route_ids.filtered(
                lambda route, flows=flows: (route.flow_id not in flows)
            )
            supply._release_routes(unused_routes)
