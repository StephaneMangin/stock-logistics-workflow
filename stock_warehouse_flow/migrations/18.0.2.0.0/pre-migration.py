# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)


def migrate(cr, version):
    # Required: the stock is the zone until the steps of the flow give it
    cr.execute(
        """
        ALTER TABLE stock_warehouse_flow
        ADD COLUMN IF NOT EXISTS location_id integer
        """
    )
    cr.execute(
        """
        UPDATE stock_warehouse_flow AS flow
        SET location_id = warehouse.lot_stock_id
        FROM stock_warehouse AS warehouse
        WHERE warehouse.id = flow.warehouse_id
        """
    )
    # Computed from the routes, its column would keep restricting the deletion
    # of the operation types
    cr.execute(
        """
        ALTER TABLE stock_warehouse_flow
        DROP COLUMN IF EXISTS to_picking_type_id
        """
    )
