# Copyright 2022 Camptocamp SA
# Copyright 2023 Michael Tietz (MT Software) <mtietz@mt-software.de>
# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.osv import expression
from odoo.tools import float_compare
from odoo.tools.safe_eval import safe_eval

logger = logging.getLogger(__name__)


class StockWarehouseFlow(models.Model):
    _name = "stock.warehouse.flow"
    _description = "Stock Warehouse Routing Flow"
    _order = "sequence"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(related="warehouse_id.company_id")
    warehouse_id = fields.Many2one(
        comodel_name="stock.warehouse",
        ondelete="restrict",
        string="Warehouse",
        default=lambda o: o._default_warehouse_id(),
        required=True,
    )
    location_id = fields.Many2one(
        "stock.location",
        string="Preparation Zone",
        required=True,
        check_company=True,
        help="Where the goods of the flow are brought first. From there, they "
        "follow the steps of the warehouse until they leave it.",
    )
    from_picking_type_id = fields.Many2one(
        comodel_name="stock.picking.type",
        ondelete="restrict",
        string="From operation type",
        required=True,
        index=True,
        domain="[('code', '=', 'outgoing')]",
    )
    from_location_src_id = fields.Many2one(
        comodel_name="stock.location",
        compute="_compute_from_location_src_id",
    )
    from_location_dest_id = fields.Many2one(
        comodel_name="stock.location",
        compute="_compute_from_location_dest_id",
    )
    to_picking_type_id = fields.Many2one(
        comodel_name="stock.picking.type",
        string="To operation type",
        compute="_compute_to_picking_type_id",
    )
    carrier_ids = fields.Many2many(
        comodel_name="delivery.carrier",
        relation="delivery_carrier_stock_warehouse_flow_rel",
        column1="stock_warehouse_flow_id",
        column2="delivery_carrier_id",
        string="With carriers",
        copy=False,
    )
    move_domain = fields.Char(
        string="Source Routing Domain",
        default=[],
        copy=False,
        help="Domain based on Stock Moves, to define if the "
        "routing flow is applicable or not.",
    )
    route_ids = fields.One2many(
        comodel_name="stock.route",
        inverse_name="flow_id",
        string="Routes",
        readonly=True,
    )
    impacted_route_ids = fields.One2many(
        comodel_name="stock.route",
        compute="_compute_impacted_route_ids",
        string="Impacted Routes",
    )
    qty = fields.Float(
        default=0,
        help="If a qty is set the flow can be applied on moves "
        "where the move's qty >= the qty set on the flow\n",
    )
    uom_id = fields.Many2one(
        "uom.uom", "Uom", default=lambda self: self.env.ref("uom.product_uom_unit")
    )
    split_method = fields.Selection(
        [("simple", "Simple")],
        "Split method",
        help="Simple => move will be split by the qty of the flow or a multiple of it",
    )

    def _default_warehouse_id(self):
        warehouse = self.env["stock.warehouse"].search([])
        if len(warehouse) == 1:
            return warehouse

    @api.depends("from_picking_type_id.default_location_src_id")
    def _compute_from_location_src_id(self):
        for record in self:
            location = record.from_picking_type_id.default_location_src_id
            if not location:
                __, location = self.env["stock.warehouse"]._get_partner_locations()
            record.from_location_src_id = location

    @api.depends("from_picking_type_id.default_location_dest_id")
    def _compute_from_location_dest_id(self):
        for record in self:
            location = record.from_picking_type_id.default_location_dest_id
            if not location:
                location, __ = self.env["stock.warehouse"]._get_partner_locations()
            record.from_location_dest_id = location

    @api.depends("route_ids.rule_ids.picking_type_id")
    def _compute_to_picking_type_id(self):
        for flow in self:
            # The routes of a flow all end with its steps
            route = flow.route_ids[:1]
            path_rules = route._get_path_rules() if route else route.rule_ids
            flow.to_picking_type_id = path_rules[-1:].picking_type_id

    def _compute_impacted_route_ids(self):
        for flow in self:
            rules = self.env["stock.rule"].search(
                [
                    ("picking_type_id", "=", flow.from_picking_type_id.id),
                    ("route_id.flow_id", "=", False),
                ]
            )
            flow.impacted_route_ids = rules.route_id

    def _are_apply_conditions_equal(self, flow):
        self.ensure_one()
        flow.ensure_one()
        if (
            (
                self.carrier_ids & flow.carrier_ids
                or not self.carrier_ids
                and not flow.carrier_ids
            )
            and self.move_domain == flow.move_domain
            and self.qty == flow.qty
            and self.uom_id == flow.uom_id
            and self.split_method == flow.split_method
        ):
            return True
        return False

    @api.constrains(
        "warehouse_id",
        "from_picking_type_id",
        "carrier_ids",
        "move_domain",
        "qty",
        "uom_id",
        "split_method",
    )
    def _constrains_uniq(self):
        for record in self:
            args = [
                ("warehouse_id", "=", record.warehouse_id.id),
                ("from_picking_type_id", "=", record.from_picking_type_id.id),
            ]
            flows = record.search(args) - record
            for flow in flows:
                if record._are_apply_conditions_equal(flow):
                    raise UserError(
                        _("Existing flow '%s' already applies on these kind of moves.")
                        % flow.name
                    )

    @api.constrains("qty", "uom_id")
    def _constrains_qty_uom(self):
        for record in self:
            if record.qty and not record.uom_id:
                raise UserError(
                    _("Please set the uom field in addition to the qty field")
                )

    @api.onchange("warehouse_id")
    def onchange_warehouse_id(self):
        self.from_picking_type_id = self.warehouse_id.out_type_id

    def action_generate_route(self):
        self.warehouse_id.supply_ids._generate_routes()
        return True

    def _search_for_move_domain(self, move):
        domain = [
            ("from_picking_type_id", "=", move._get_flow_picking_type().id),
            ("route_ids", "!=", False),
        ]
        if move.group_id.carrier_id:
            domain.append(("carrier_ids", "in", move.group_id.carrier_id.ids))
        else:
            domain.append(("carrier_ids", "=", False))
        qty_uom_domain = expression.OR(
            [
                [("qty", "=", False)],
                [
                    ("uom_id.category_id", "=", move.product_uom_category_id.id),
                ],
            ]
        )
        return expression.AND([domain, qty_uom_domain])

    def _is_domain_valid_for_move(self, move):
        if not self.move_domain:
            return move
        domain = safe_eval(self.move_domain or "[]")
        if not domain:
            return move
        return move.filtered_domain(domain)

    def _is_qty_valid_for_move(self, move):
        if not self.qty:
            return move
        if self.uom_id.category_id != move.product_uom_category_id:
            return move.browse()
        qty = self.uom_id._compute_quantity(self.qty, move.product_id.uom_id)
        if qty <= move.product_qty:
            return move
        return move.browse()

    def _is_valid_for_move(self, move):
        self.ensure_one()
        move = self._is_domain_valid_for_move(move)
        if not move:
            return move
        return self._is_qty_valid_for_move(move)

    @api.model
    def _search_for_move(self, move):
        """Return matching flows for given move"""
        domain = self._search_for_move_domain(move)
        return self.search(domain)

    @api.model
    def _search_and_apply_for_move(self, move, assign_picking=True):
        move.ensure_one()
        flows = self._search_for_move(move)
        if not flows:
            return move
        return flows.apply_on_move(move, assign_picking)

    def apply_on_move(self, move, assign_picking=True):
        move_ids = []
        flows = self
        for flow in self:
            if not flow._is_valid_for_move(move):
                continue
            move_ids.append(move.id)
            split_moves = flow.split_move(move)
            # Try to apply the rest of the flows to the split move
            for split_move in split_moves:
                move_ids += (flows - flow).apply_on_move(split_move).ids
            flow._apply_on_move(move, assign_picking)
            return move.browse(move_ids)
        raise UserError(
            _(
                "No routing flow available for the move {move} in transfer {picking}."
            ).format(move=move.display_name, picking=move.picking_id.name)
        )

    def _prepare_move_split_vals(self, move, split_qty):
        split_qty_uom = move.product_id.uom_id._compute_quantity(
            split_qty, move.product_uom, rounding_method="HALF-UP"
        )
        return move._prepare_move_split_vals(split_qty_uom)

    def _split_move(self, move, split_qty):
        split_move = move.copy(self._prepare_move_split_vals(move, split_qty))
        new_product_qty = move.product_id.uom_id._compute_quantity(
            move.product_qty - split_qty, move.product_uom, round=False
        )
        move.product_uom_qty = new_product_qty
        return split_move

    def _get_split_qty_multiple_of(self, move, qty, uom=None):
        """Returns the qty to split
        split qty = move.product_qty - (a multiple of the given qty)"""
        product_uom = move.product_id.uom_id
        if uom:
            qty = uom._compute_quantity(qty, product_uom)
        rounding = product_uom.rounding
        if float_compare(qty, move.product_qty, precision_rounding=rounding) > 0:
            return
        multiple_qty = int(move.product_qty / qty) * qty
        split_qty = move.product_qty - multiple_qty
        # There is nothing to split if the split_qty is 0
        # then the move qty is the same or a multiple of the qty
        if float_compare(split_qty, 0, precision_rounding=rounding) <= 0:
            return
        return split_qty

    def _split_move_simple(self, move):
        split_moves = move.browse([])
        split_qty = self._get_split_qty_multiple_of(move, self.qty, self.uom_id)
        if not split_qty:
            return split_moves
        return self._split_move(move, split_qty)

    def split_move(self, move):
        self.ensure_one()
        split_moves = move.browse([])
        if self.split_method == "simple":
            return self._split_move_simple(move)
        return split_moves

    def _apply_on_move(self, move, assign_picking=True):
        """Apply the flow configuration on the move."""
        if not self:
            return False
        logger.info("Applying flow '%s' on '%s'", self.name, move)
        route = self.route_ids[:1]
        rule = self._get_rule_for_move(route, move)
        move.picking_id = False
        move.picking_type_id = rule.picking_type_id
        move.location_id = rule.location_src_id
        move.procure_method = rule.procure_method
        move.rule_id = rule
        # The next moves follow the route of the flow
        move.route_ids = route
        move._compute_location_dest_id()
        if assign_picking:
            move._assign_picking()

    def _get_rule_for_move(self, route, move):
        """Return the stock rule of the route answering the demand of the move."""
        self.ensure_one()
        final_location = move.location_final_id or move.location_dest_id
        # As for a demand: rules to customers also deliver other companies
        locations = final_location
        while locations[-1].location_id:
            locations |= locations[-1].location_id
        rule_domain = self.env["procurement.group"]._get_rule_domain(locations, {})
        rule = route.rule_ids.filtered_domain(rule_domain)[:1]
        if not rule:
            raise UserError(
                self.env._(
                    "No rule of the route %(route)s brings the goods to "
                    "%(location)s. Please check your configuration.",
                    route=route.display_name,
                    location=final_location.display_name,
                )
            )
        return rule
