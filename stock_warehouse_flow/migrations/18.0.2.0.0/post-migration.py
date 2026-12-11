# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
"""Turn the delivery route of each flow into steps and a supply from the stock.

The stock rules of the route become steps, reserved to the flows going through
them. The zone of a flow is where its first step takes the goods, or the stock
for a flow in one step. The supply of the warehouse serves the flows with their
routes.
"""

from collections import defaultdict

from odoo import SUPERUSER_ID, Command, api


def _get_route_ids_by_flow(env):
    """Return the delivery route of each flow having one and no supply yet."""
    env.cr.execute(
        """
        SELECT id, delivery_route_id
        FROM stock_warehouse_flow
        WHERE delivery_route_id IS NOT NULL
        """
    )
    route_ids_by_flow_id = dict(env.cr.fetchall())
    # The update loads the demo data, supplying its own flows
    supplied_flows = env["stock.warehouse.supply"].search([]).flow_ids
    return {
        flow: route_id
        for flow_id, route_id in route_ids_by_flow_id.items()
        if (flow := env["stock.warehouse.flow"].browse(flow_id)) not in supplied_flows
    }


def _get_zone(route, path_rules):
    """Return where the first step takes the goods, or the stock for one step."""
    if len(path_rules) == 1:
        return path_rules.location_src_id
    return route._get_rule_arrival(path_rules[0])


def _create_steps(env, route_ids_by_flow):
    """Create the steps of the routes, each reserved to the flows going through it."""
    flow_ids_by_step = defaultdict(list)
    for flow, route_id in route_ids_by_flow.items():
        route = env["stock.route"].browse(route_id)
        path_rules = route._get_path_rules()
        for rule in path_rules:
            step = (
                flow.warehouse_id.id,
                rule.picking_type_id.id,
                rule.location_src_id.id,
                route._get_rule_arrival(rule).id,
            )
            flow_ids_by_step[step].append(flow.id)
        flow.location_id = _get_zone(route, path_rules)
    env["stock.warehouse.step"].create(
        [
            {
                "warehouse_id": warehouse_id,
                "picking_type_id": picking_type_id,
                "location_src_id": location_src_id,
                "location_dest_id": location_dest_id,
                "flow_ids": [Command.set(flow_ids)],
            }
            for (
                warehouse_id,
                picking_type_id,
                location_src_id,
                location_dest_id,
            ), flow_ids in flow_ids_by_step.items()
        ]
    )


def _create_supplies(env, route_ids_by_flow):
    """Create the supply from the stock of each warehouse, with the routes."""
    flow_ids_by_warehouse = defaultdict(list)
    route_ids_by_warehouse = defaultdict(list)
    for flow, route_id in route_ids_by_flow.items():
        flow_ids_by_warehouse[flow.warehouse_id.id].append(flow.id)
        route_ids_by_warehouse[flow.warehouse_id.id].append(route_id)
    env["stock.warehouse.supply"].create(
        [
            {
                "warehouse_id": warehouse_id,
                "flow_ids": [Command.set(flow_ids)],
                "route_ids": [Command.set(route_ids_by_warehouse[warehouse_id])],
            }
            for warehouse_id, flow_ids in flow_ids_by_warehouse.items()
        ]
    )


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    route_ids_by_flow = _get_route_ids_by_flow(env)
    _create_steps(env, route_ids_by_flow)
    _create_supplies(env, route_ids_by_flow)
