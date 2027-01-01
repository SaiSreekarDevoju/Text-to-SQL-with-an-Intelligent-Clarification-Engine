from dataclasses import dataclass, asdict
from sqlalchemy import inspect


@dataclass(frozen=True)
class Metric:
    id: str
    label: str
    table: str
    column: str
    aggregation: str
    date_field: str | None
    entity: str
    dimensions: tuple[str, ...]
    description: str
    status_field: str | None = None
    status_value: str | None = None
    unit: str = "count"
    version: int = 1


M = {
    m.id: m
    for m in [
        Metric(
            "net_sales",
            "Net sales",
            "orders",
            "net_amount",
            "sum",
            "order_date",
            "customer",
            ("customer", "region", "month"),
            "Completed order value after discounts, before subsequent refunds.",
            "status",
            "completed",
            "INR",
        ),
        Metric(
            "gross_sales",
            "Gross sales",
            "orders",
            "gross_amount",
            "sum",
            "order_date",
            "customer",
            ("customer", "region", "month"),
            "Completed order value before discounts.",
            "status",
            "completed",
            "INR",
        ),
        Metric(
            "order_count",
            "Number of orders",
            "orders",
            "order_id",
            "count_distinct",
            "order_date",
            "customer",
            ("customer", "region", "month"),
            "Distinct completed orders.",
            "status",
            "completed",
        ),
        Metric(
            "all_orders",
            "All orders",
            "orders",
            "order_id",
            "count_distinct",
            "order_date",
            "customer",
            ("customer", "region", "month"),
            "Distinct orders of every status.",
        ),
        Metric(
            "cancelled_orders",
            "Cancelled orders",
            "orders",
            "order_id",
            "count_distinct",
            "order_date",
            "customer",
            ("customer", "region", "month"),
            "Distinct cancelled orders.",
            "status",
            "cancelled",
        ),
        Metric(
            "average_order_value",
            "Average order value",
            "orders",
            "net_amount",
            "avg",
            "order_date",
            "customer",
            ("customer", "region", "month"),
            "Mean net value of completed orders.",
            "status",
            "completed",
            "INR",
        ),
        Metric(
            "repeat_visits",
            "Repeat visits",
            "visits",
            "visit_id",
            "repeat",
            "visit_date",
            "customer",
            ("customer",),
            "Valid visits beyond the first valid visit for each customer within the requested period.",
            "is_valid",
            "true",
        ),
        Metric(
            "total_visits",
            "Total visits",
            "visits",
            "visit_id",
            "count_distinct",
            "visit_date",
            "customer",
            ("customer", "region", "month"),
            "Distinct valid visits.",
            "is_valid",
            "true",
        ),
        Metric(
            "active_customers",
            "Active purchasing customers",
            "orders",
            "customer_id",
            "count_distinct",
            "order_date",
            "customer",
            ("region", "month"),
            "Distinct customers with a completed order.",
            "status",
            "completed",
        ),
        Metric(
            "units_sold",
            "Units sold",
            "order_items",
            "quantity",
            "sum",
            "order_date",
            "product",
            ("product", "category", "month"),
            "Units on completed orders.",
            "status",
            "completed",
        ),
        Metric(
            "product_sales",
            "Product net sales",
            "order_items",
            "line_amount",
            "sum",
            "order_date",
            "product",
            ("product", "category", "month"),
            "Net line amounts on completed orders.",
            "status",
            "completed",
            "INR",
        ),
        Metric(
            "product_orders",
            "Product order count",
            "order_items",
            "order_id",
            "count_distinct",
            "order_date",
            "product",
            ("product", "category", "month"),
            "Distinct completed orders containing a product.",
            "status",
            "completed",
        ),
        Metric(
            "refund_amount",
            "Refund amount",
            "returns",
            "amount",
            "sum",
            "return_date",
            "customer",
            ("customer", "region", "month"),
            "Approved refunds.",
            "status",
            "approved",
            "INR",
        ),
        Metric(
            "collected_revenue",
            "Collected payments",
            "payments",
            "amount",
            "sum",
            "payment_date",
            "customer",
            ("customer", "region", "month"),
            "Successful payment amounts, before refunds.",
            "status",
            "successful",
            "INR",
        ),
        Metric(
            "inventory_quantity",
            "Inventory quantity",
            "inventory",
            "quantity",
            "sum",
            None,
            "product",
            ("product", "category"),
            "Current stock quantity.",
        ),
        Metric(
            "total_customers",
            "Total customers",
            "customers",
            "customer_id",
            "count_distinct",
            None,
            "customer",
            ("region",),
            "Distinct registered customers.",
        ),
    ]
}
GLOSSARY = {
    "best customers": [
        "net_sales",
        "order_count",
        "repeat_visits",
        "average_order_value",
    ],
    "popular products": ["units_sold", "product_sales", "product_orders"],
    "revenue": ["net_sales", "collected_revenue"],
    "active customers": ["active_customers", "total_visits"],
}
DIMENSIONS = {
    "customer": ("customers", "customer_name"),
    "region": ("customers", "region"),
    "product": ("products", "product_name"),
    "category": ("products", "category"),
}


def snapshot(engine, schema=None):
    ins = inspect(engine)
    out = {}
    for table in ins.get_table_names(schema=schema) + ins.get_view_names(schema=schema):
        if table not in {
            "customers",
            "products",
            "orders",
            "order_items",
            "payments",
            "visits",
            "returns",
            "stores",
            "inventory",
        }:
            continue
        cols = ins.get_columns(table, schema=schema)
        out[table] = {
            "columns": {c["name"]: str(c["type"]) for c in cols},
            "foreign_keys": ins.get_foreign_keys(table, schema=schema),
            "primary_key": ins.get_pk_constraint(table, schema=schema).get(
                "constrained_columns", []
            ),
        }
    return out


def available(catalog, metrics=M):
    return {
        k: m
        for k, m in metrics.items()
        if m.table in catalog
        and m.column in catalog[m.table]["columns"]
        and (
            m.date_field is None
            or m.date_field in catalog[m.table]["columns"]
            or (
                m.table == "order_items"
                and m.date_field in catalog.get("orders", {}).get("columns", {})
            )
        )
        and (
            not m.status_field
            or m.status_field in catalog[m.table]["columns"]
            or (
                m.table == "order_items"
                and m.status_field in catalog.get("orders", {}).get("columns", {})
            )
        )
    }


def public_metrics(metrics=M):
    return [asdict(m) for m in metrics.values()]
