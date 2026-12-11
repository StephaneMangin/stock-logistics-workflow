Go to "Inventory \> Configuration \> Warehouses", on the warehouse form.

The "Route Steps" tab lists the moves the warehouse makes: an operation
type, from a location to another. A step can be reserved to some flows;
two steps between the same locations serve different flows.

The "Supplies" tab lists the flows of the warehouse, each with its
preparation zone, and the supplies from its stock. Each supply generates
one route per flow it serves: from the stock to the preparation zone,
then along the steps until the goods leave the warehouse. As in the
delivery routes of Odoo, the demand creates the first transfer and the
next ones are created as the goods arrive. When the warehouse has
"Outgoing Pull Rules", the demand creates every transfer, from the last
to the first. The "Generate route" button of a flow generates them.

A flow is also responsible to change the route of a move by
its own one depending on some criterias:

- the initial outgoing operation type (usually the default one)
- the carrier
- a custom domain (applied on the move)

This way you are able to change the route a move will take depending on
its carrier and, for instance, the type or the packaging of the product
you want to ship. Go to "Inventory \> Settings \> Routing Flows" to set
them.

![image](https://raw.githubusercontent.com/OCA/wms/14.0/stock_warehouse_flow/static/description/config.png)
