# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)

from odoo.tests import Form

from . import common


class TestWarehouseFlowRoute(common.CommonFlow):
    def test_flow_form_takes_the_delivery_type_of_the_warehouse(self):
        flow_form = Form(self.env["stock.warehouse.flow"])
        flow_form.warehouse_id = self.wh
        self.assertEqual(flow_form.from_picking_type_id, self.wh.out_type_id)

    def test_route_lists_the_flows_applicable_on_it(self):
        flow = self._get_flow("ship_only")
        self.assertIn(flow, self.wh.delivery_route_id.applicable_flow_ids)

    def test_flow_lists_the_routes_it_impacts(self):
        flow = self._get_flow("ship_only")
        self.assertIn(self.wh.delivery_route_id, flow.impacted_route_ids)

    def test_flow_replaces_the_delivery_to_another_company(self):
        inter_company_location = self.env.ref("stock.stock_location_inter_company")
        inter_company_location.active = True
        moves_before = self.env["stock.move"].search([])
        flow = self._get_flow("ship_only")

        self._run_procurement(
            self.product, 10, flow.carrier_ids, inter_company_location
        )

        move_ship = self.env["stock.move"].search([]) - moves_before
        self.assertEqual(move_ship.rule_id.route_id, flow.route_ids)
