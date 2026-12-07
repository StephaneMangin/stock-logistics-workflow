# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common_supply import TestSupplyFlowCommon


@tagged("post_install", "-at_install")
class TestGeneratedRoute(TestSupplyFlowCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.stock_location = cls.warehouse.lot_stock_id
        cls.output_location = cls._get_flow(cls.warehouse).location_id
        cls.pick_step = cls._get_step(
            cls.warehouse, cls.stock_location, cls.output_location
        )
        cls.delivery_step = cls._get_step(
            cls.warehouse, cls.output_location, cls.customer_location
        )

    def _create_express_flow(self):
        # Two flows from the same operation type apply on distinct moves
        return self._create_flow(
            self.warehouse,
            "Express",
            self.output_location,
            move_domain="[('priority', '=', '1')]",
        )

    def _move_departure_to_a_packing_zone(self):
        """Have the first step take the goods away from its operation type."""
        packing_location = self._create_location(self.warehouse, "Packing zone")
        self.pick_step.location_dest_id = packing_location
        self.delivery_step.location_src_id = packing_location
        self._get_flow(self.warehouse).location_id = packing_location
        return packing_location

    def _move_delivery_zone(self, location):
        self.warehouse.write(
            {
                "flow_ids": [
                    Command.update(
                        self._get_flow(self.warehouse).id, {"location_id": location.id}
                    )
                ]
            }
        )

    def test_stock_supply_goes_to_the_zone_of_the_flow_then_out(self):
        supply = self._create_supply()

        pick_type = self.pick_step.picking_type_id
        delivery_type = self.delivery_step.picking_type_id
        self.assertRecordValues(
            self._get_route(supply).rule_ids,
            [
                {
                    "action": "pull",
                    "picking_type_id": pick_type.id,
                    "location_src_id": self.stock_location.id,
                    "location_dest_id": self.customer_location.id,
                    "location_dest_from_rule": False,
                    "warehouse_id": self.warehouse.id,
                    "propagate_carrier": True,
                },
                {
                    "action": "push",
                    "picking_type_id": delivery_type.id,
                    "location_src_id": self.output_location.id,
                    "location_dest_id": self.customer_location.id,
                    "location_dest_from_rule": False,
                    "warehouse_id": self.warehouse.id,
                    "propagate_carrier": True,
                },
            ],
        )

    def test_steps_go_on_from_a_zone_grouping_locations(self):
        self.output_location.usage = "view"

        supply = self._create_supply()

        self.assertEqual(
            self._get_route(supply).rule_ids.picking_type_id,
            self.pick_step.picking_type_id | self.delivery_step.picking_type_id,
        )

    def test_outgoing_pull_rules_pull_each_step_into_its_location(self):
        packing_location = self._move_departure_to_a_packing_zone()
        self.warehouse.delivery_pull = True

        supply = self._create_supply()

        self.assertRecordValues(
            self._get_route(supply).rule_ids,
            [
                {
                    "action": "pull",
                    "location_src_id": self.stock_location.id,
                    "location_dest_id": packing_location.id,
                    "location_dest_from_rule": True,
                    "procure_method": "make_to_stock",
                },
                {
                    "action": "pull",
                    "location_src_id": packing_location.id,
                    "location_dest_id": self.customer_location.id,
                    "location_dest_from_rule": False,
                    "procure_method": "make_to_order",
                },
            ],
        )

    def test_departure_away_from_its_operation_type_is_refused(self):
        self._move_departure_to_a_packing_zone()

        with self.assertRaisesRegex(UserError, "same destination"):
            self._create_supply()

    def test_supply_is_named_after_the_data(self):
        supply = self._create_supply()

        self.assertEqual(supply.display_name, "TG1 stock")

    def test_steps_follow_the_destination_a_stock_rule_imposes(self):
        supply = self._create_supply()
        route = self._get_route(supply)
        dock_location = self._create_location(self.warehouse, "Dock")

        route.rule_ids[0].write(
            {
                "location_dest_from_rule": True,
                "location_dest_id": dock_location.id,
            }
        )

        self.assertEqual(
            route.step_summary,
            f"{self.stock_location.name} → Dock → {self.customer_location.name}",
        )

    def test_steps_follow_the_goods_whatever_the_order_of_the_stock_rules(self):
        central = self.env["stock.warehouse"].create(
            {"name": "Central", "code": "CEN", "delivery_steps": "pick_ship"}
        )

        self.warehouse.resupply_wh_ids = central

        resupply_route = self.warehouse.resupply_route_ids
        self.assertEqual(
            resupply_route.step_summary,
            " → ".join(
                [
                    central.lot_stock_id.name,
                    central.wh_output_stock_loc_id.name,
                    self.env.company.internal_transit_location_id.name,
                    self.warehouse.lot_stock_id.name,
                ]
            ),
        )

    def test_changed_step_archives_its_stock_rule_for_a_new_one(self):
        supply = self._create_supply()
        departure_rule = self._get_route(supply).rule_ids[0]
        pick_type = self.pick_step.picking_type_id.copy()

        self.warehouse.write(
            {
                "step_ids": [
                    Command.update(self.pick_step.id, {"picking_type_id": pick_type.id})
                ]
            }
        )
        supply._generate_routes()

        self.assertFalse(departure_rule.active)
        self.assertEqual(
            self._get_route(supply)._get_path_rules()[0].picking_type_id, pick_type
        )

    def test_changed_step_leaves_the_other_stock_rules_as_they_are(self):
        supply = self._create_supply()
        delivery_rule = self._get_route(supply).rule_ids[1]
        delivery_rule.name = "Named by hand"

        pick_type = self.pick_step.picking_type_id.copy()

        self.warehouse.write(
            {
                "step_ids": [
                    Command.update(self.pick_step.id, {"picking_type_id": pick_type.id})
                ]
            }
        )
        supply._generate_routes()

        self.assertEqual(delivery_rule.name, "Named by hand")

    def test_removed_step_archives_its_stock_rule_and_uses_it_again(self):
        supply = self._create_supply()
        route = self._get_route(supply)
        delivery_rule = route.rule_ids[1]
        self._create_step(self.warehouse, self.stock_location, self.customer_location)

        self._move_delivery_zone(self.customer_location)
        supply._generate_routes()
        self.assertFalse(delivery_rule.active)

        self._move_delivery_zone(self.output_location)
        supply._generate_routes()
        self.assertEqual(route.rule_ids[1], delivery_rule)

    def test_step_keeps_its_locations_when_its_operation_type_moves(self):
        supply = self._create_supply()
        delivery_type = self.delivery_step.picking_type_id

        delivery_type.default_location_src_id = self.stock_location
        self.warehouse.name = "Renamed"

        self.assertEqual(self.delivery_step.location_src_id, self.output_location)
        self.assertEqual(
            self._get_route(supply).rule_ids[1].location_src_id, self.output_location
        )

    def test_route_keeps_its_name_when_the_warehouse_is_renamed(self):
        supply = self._create_supply()

        self.warehouse.name = "Renamed"

        self.assertEqual(self._get_route(supply).name, "TG1: Delivery")

    def test_two_delivery_flows_give_two_routes(self):
        self._create_express_flow()

        supply = self._create_supply(
            flow_ids=[Command.set(self.warehouse.flow_ids.ids)]
        )

        self.assertEqual(
            sorted(supply.route_ids.mapped("name")),
            ["TG1: Delivery", "TG1: Express"],
        )

    def test_steps_between_the_same_locations_serve_their_own_flows(self):
        delivery_flow = self._get_flow(self.warehouse)
        express_flow = self._create_express_flow()
        self.pick_step.flow_ids = delivery_flow
        step_vals = {
            "warehouse_id": self.warehouse.id,
            "picking_type_id": self.pick_step.picking_type_id.copy().id,
        }
        self.env["stock.warehouse.step"].create(
            {**step_vals, "flow_ids": [Command.set(express_flow.ids)]}
        )

        with self.assertRaises(ValidationError):
            self.env["stock.warehouse.step"].create(
                {**step_vals, "flow_ids": [Command.set(delivery_flow.ids)]}
            )

    def test_step_reserved_to_an_archived_flow_serves_no_other_flow(self):
        delivery_flow = self._get_flow(self.warehouse)
        self.pick_step.flow_ids = delivery_flow
        express_flow = self._create_flow(
            self.warehouse,
            "Express",
            self.stock_location,
            move_domain="[('priority', '=', '1')]",
        )
        express_step = self._create_step(
            self.warehouse, self.stock_location, self.customer_location
        )
        express_step.flow_ids = express_flow
        delivery_flow.action_archive()

        supply = self._create_supply(flow_ids=[Command.set(express_flow.ids)])

        self.assertEqual(
            supply._get_route(express_flow).rule_ids.picking_type_id,
            express_step.picking_type_id,
        )

    def test_flow_no_longer_offered_archives_its_route(self):
        supply = self._create_supply()
        route = self._get_route(supply)

        self.warehouse.write(
            {"flow_ids": [Command.delete(self._get_flow(self.warehouse).id)]}
        )
        supply._generate_routes()

        self.assertFalse(route.active)
        self.assertFalse(supply.route_ids)

    def test_missing_step_is_reported(self):
        self.delivery_step.unlink()

        with self.assertRaisesRegex(UserError, "step leaving TG1/Output zone"):
            self._create_supply()

    def test_missing_step_to_the_zone_of_the_flow_is_reported(self):
        self.pick_step.unlink()
        self._create_step(self.warehouse, self.stock_location, self.customer_location)

        with self.assertRaisesRegex(UserError, "a step from"):
            self._create_supply()

    def test_several_steps_leaving_a_location_are_reported(self):
        self._create_step(
            self.warehouse,
            self.output_location,
            self._create_location(self.warehouse, "Second output"),
        )

        with self.assertRaisesRegex(UserError, "several steps leaving"):
            self._create_supply()

    def test_flow_takes_its_goods_from_a_source_once(self):
        self._create_supply()

        with self.assertRaisesRegex(ValidationError, "declared twice"):
            self._create_supply()
