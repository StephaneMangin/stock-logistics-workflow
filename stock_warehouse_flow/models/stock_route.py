# Copyright 2022 Camptocamp SA
# Copyright 2026 Atrium res Informatica
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)

from odoo import api, fields, models


class StockRoute(models.Model):
    _inherit = "stock.route"

    flow_id = fields.Many2one(
        comodel_name="stock.warehouse.flow",
        ondelete="set null",
        string="Routing Flow",
        readonly=True,
        copy=False,
        index=True,
    )
    applicable_flow_ids = fields.One2many(
        comodel_name="stock.warehouse.flow",
        compute="_compute_applicable_flow_ids",
        string="Applicable Flows",
    )
    supply_ids = fields.Many2many(
        "stock.warehouse.supply",
        "stock_route_warehouse_supply_rel",
        "route_id",
        "supply_id",
        readonly=True,
        copy=False,
    )
    step_summary = fields.Char(compute="_compute_step_summary", string="Steps")

    @api.depends("rule_ids.picking_type_id")
    def _compute_applicable_flow_ids(self):
        for route in self:
            picking_types = route.rule_ids.picking_type_id
            route.applicable_flow_ids = self.env["stock.warehouse.flow"].search(
                [
                    ("from_picking_type_id", "in", picking_types.ids),
                ]
            )

    @api.depends(
        "active",
        "rule_ids.active",
        "rule_ids.action",
        "rule_ids.sequence",
        "rule_ids.location_src_id.name",
        "rule_ids.location_dest_id.name",
        "rule_ids.location_dest_from_rule",
        "rule_ids.picking_type_id.default_location_dest_id.name",
    )
    def _compute_step_summary(self):
        for route in self:
            route.step_summary = " → ".join(route._get_step_names())

    @api.model
    def _get_rule_arrival(self, rule):
        """Return where a stock rule takes the goods."""
        if rule.action == "push" or rule.location_dest_from_rule:
            return rule.location_dest_id
        # Any other move goes where its operation type sends it
        return rule.picking_type_id.default_location_dest_id

    def _get_path_rules(self):
        """Return the stock rules in the order the goods go through them."""
        self.ensure_one()
        # The stock rules created last come last in cache, whatever their sequence
        rules = self.with_context(active_test=False).rule_ids.sorted()
        if self.active:
            # An archived route keeps active its stock rules to an archived location
            rules = rules.filtered("active")
        pulled_rules = rules.filtered(lambda rule: rule.action != "push")
        # The departure is the rule no other one brings the goods to
        arrivals = [self._get_rule_arrival(rule) for rule in rules]
        path_rules = (
            pulled_rules.filtered(lambda rule: rule.location_src_id not in arrivals)[:1]
            or pulled_rules[:1]
        )
        arrival = self._get_rule_arrival(path_rules)
        while next_rule := (rules - path_rules).filtered(
            lambda rule, arrival=arrival: rule.location_src_id == arrival
        )[:1]:
            path_rules |= next_rule
            arrival = next_rule.location_dest_id
        return path_rules | rules

    def _get_step_names(self):
        """Return the locations the goods go through, the departure first."""
        self.ensure_one()
        rules = self._get_path_rules()
        return [
            *rules[:1].location_src_id.mapped("name"),
            *(self._get_rule_arrival(rule).name for rule in rules),
        ]

    @api.model
    def _get_step_fields(self, vals):
        """Return the fields telling a stock rule from the step to generate."""
        names = [
            "action",
            "picking_type_id",
            "location_src_id",
            "location_dest_id",
            "location_dest_from_rule",
            "auto",
        ]
        if vals["action"] != "push":
            # A step that is not pushed also says how it gets the goods
            names.append("procure_method")
        return names

    @api.model
    def _is_step(self, rule, vals):
        """Tell whether a stock rule is the step to generate at its place."""
        names = self._get_step_fields(vals)
        rule_vals = rule._convert_to_write({name: rule[name] for name in names})
        return rule_vals == {name: vals[name] for name in names}

    def _has_steps(self, vals_list):
        """Tell whether the stock rules are the steps to generate."""
        self.ensure_one()
        rules = self._get_path_rules()
        if len(rules) != len(vals_list):
            return False
        return all(
            self._is_step(rule, vals)
            for rule, vals in zip(rules, vals_list, strict=True)
        )

    def _has_content(self, route_vals, stock_rule_vals_list):
        """Tell whether the route is active with the values and the steps."""
        if not self:
            return False
        self.ensure_one()
        current_vals = self._convert_to_write({name: self[name] for name in route_vals})
        return (
            self.active
            and current_vals == route_vals
            and self._has_steps(stock_rule_vals_list)
        )

    def _unarchive_or_create_rules(self, stock_rule_vals_list):
        """Unarchive the stock rule being each step, or create it."""
        self.ensure_one()
        archived_rules = self.with_context(active_test=False).rule_ids - self.rule_ids
        for vals in stock_rule_vals_list:
            existing_rule = archived_rules.filtered(
                lambda rule, vals=vals: self._is_step(rule, vals)
            )[:1]
            if existing_rule:
                existing_rule.action_unarchive()
                archived_rules -= existing_rule
            else:
                self.env["stock.rule"].create({**vals, "route_id": self.id})

    @api.model
    def _get_push_domain(self, location):
        """Return the domain keeping a pushed rule to the moves going to a location.

        Without it, a pushed rule also takes the goods received for the stock.
        """
        return [("location_final_id", "child_of", location.id)]
