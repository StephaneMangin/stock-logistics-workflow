# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import Command

from odoo.addons.base.tests.common import BaseCommon


class TestSupplyFlowCommon(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer_location = cls.env.ref("stock.stock_location_customers")
        cls.warehouse = cls._create_warehouse("TG1")

    @classmethod
    def _create_location(cls, warehouse, name):
        return cls.env["stock.location"].create(
            {
                "name": name,
                "usage": "internal",
                "location_id": warehouse.view_location_id.id,
            }
        )

    @classmethod
    def _create_picking_type(cls, warehouse, name, source, destination):
        picking_type_model = cls.env["stock.picking.type"]
        type_count = picking_type_model.search_count(
            [("warehouse_id", "=", warehouse.id)]
        )
        return picking_type_model.create(
            {
                "name": name,
                "code": "internal",
                # Transfer names are unique: one sequence prefix per operation type
                "sequence_code": f"TG{type_count}",
                "warehouse_id": warehouse.id,
                "default_location_src_id": source.id,
                "default_location_dest_id": destination.id,
            }
        )

    @classmethod
    def _create_step(cls, warehouse, source, destination):
        picking_type = cls._create_picking_type(
            warehouse, f"{source.name} to {destination.name}", source, destination
        )
        return cls.env["stock.warehouse.step"].create(
            {"warehouse_id": warehouse.id, "picking_type_id": picking_type.id}
        )

    @classmethod
    def _create_warehouse(cls, code):
        """Return a warehouse preparing deliveries in an output zone."""
        warehouse = cls.env["stock.warehouse"].create({"name": code, "code": code})
        stock_location = warehouse.lot_stock_id
        output_location = cls._create_location(warehouse, "Output zone")
        cls._create_step(warehouse, stock_location, output_location)
        cls._create_step(warehouse, output_location, cls.customer_location)
        cls._create_flow(warehouse, "Delivery", output_location)
        return warehouse

    @classmethod
    def _create_flow(cls, warehouse, name, zone, **vals):
        return cls.env["stock.warehouse.flow"].create(
            {
                "warehouse_id": warehouse.id,
                "name": name,
                "location_id": zone.id,
                "from_picking_type_id": warehouse.out_type_id.id,
                **vals,
            }
        )

    @classmethod
    def _get_flow(cls, warehouse):
        return warehouse.flow_ids.filtered(lambda flow: flow.name == "Delivery")

    @classmethod
    def _get_step(cls, warehouse, source, destination):
        return warehouse._get_step(source, destination)

    def _create_supply(self, **vals):
        warehouse = self.env["stock.warehouse"].browse(
            vals.get("warehouse_id", self.warehouse.id)
        )
        supply = self.env["stock.warehouse.supply"].create(
            {
                "warehouse_id": warehouse.id,
                "flow_ids": [Command.set(self._get_flow(warehouse).ids)],
                **vals,
            }
        )
        supply._generate_routes()
        return supply

    def _get_route(self, supply):
        return supply._get_route(self._get_flow(supply.warehouse_id))
