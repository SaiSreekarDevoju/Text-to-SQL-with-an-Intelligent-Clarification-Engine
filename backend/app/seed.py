import argparse, random, json
from datetime import date, timedelta
from decimal import Decimal
from .database import meta, make_engine
from .settings import Settings
from sqlalchemy import select, func


def seed(url, profile="small", anchor=None):
    engine = make_engine(url)
    rng = random.Random(20261217)
    anchor = anchor or date.today()
    large = profile == "large"
    sizes = (
        {
            "customers": 10000,
            "products": 500,
            "orders": 100000,
            "order_items": 250000,
            "payments": 120000,
            "visits": 150000,
            "returns": 5000,
            "stores": 20,
            "employees": 200,
            "inventory": 10000,
        }
        if large
        else {
            "customers": 120,
            "products": 30,
            "orders": 600,
            "order_items": 1500,
            "payments": 720,
            "visits": 900,
            "returns": 30,
            "stores": 5,
            "employees": 20,
            "inventory": 150,
        }
    )
    regions = ["Hyderabad", "Mumbai", "Delhi", "Bengaluru", "Chennai", "Pune"]
    categories = ["Electronics", "Clothing", "Home", "Sports", "Books"]

    def ins(db, name, rows):
        for x in range(0, len(rows), 2000):
            db.execute(meta.tables[name].insert(), rows[x : x + 2000])

    def money(x):
        return Decimal(x) / 100

    with engine.begin() as db:
        if engine.dialect.name == "postgresql":
            db.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS analytics")
            db.exec_driver_sql("SET LOCAL search_path TO analytics")
        meta.create_all(db)
        if db.execute(
            select(func.count()).select_from(meta.tables["customers"])
        ).scalar():
            raise RuntimeError("Business database is not empty; use a fresh database.")
        ins(
            db,
            "customers",
            [
                dict(
                    customer_id=i,
                    customer_name=f"Customer {i:05}",
                    region=regions[(i - 1) % len(regions)],
                    segment=rng.choice(["Retail", "Business"]),
                )
                for i in range(1, sizes["customers"] + 1)
            ],
        )
        products = [
            dict(
                product_id=i,
                product_name=f"{categories[i % 5]} product {i:03}",
                category=categories[i % 5],
                unit_price=money(rng.randrange(5000, 250000)),
                unit_cost=money(rng.randrange(1000, 4500)),
            )
            for i in range(1, sizes["products"] + 1)
        ]
        ins(db, "products", products)
        ins(
            db,
            "stores",
            [
                dict(store_id=i, store_name=f"Store {i}", region=regions[i % 6])
                for i in range(1, sizes["stores"] + 1)
            ],
        )
        ins(
            db,
            "employees",
            [
                dict(
                    employee_id=i,
                    employee_name=f"Employee {i}",
                    store_id=(i % sizes["stores"]) + 1,
                )
                for i in range(1, sizes["employees"] + 1)
            ],
        )
        orders = []
        items = []
        for i in range(1, sizes["orders"] + 1):
            n = 2 + (i <= sizes["order_items"] - 2 * sizes["orders"])
            gross = Decimal(0)
            net = Decimal(0)
            for _ in range(n):
                p = rng.choice(products)
                q = rng.randint(1, 4)
                g = p["unit_price"] * q
                line = (g * Decimal("0.95")).quantize(Decimal(".01"))
                gross += g
                net += line
                items.append(
                    dict(
                        item_id=len(items) + 1,
                        order_id=i,
                        product_id=p["product_id"],
                        quantity=q,
                        line_amount=line,
                    )
                )
            orders.append(
                dict(
                    order_id=i,
                    customer_id=rng.randint(1, int(sizes["customers"] * 0.9)),
                    store_id=rng.randint(1, sizes["stores"]),
                    order_date=anchor - timedelta(days=rng.randint(0, 365)),
                    status=rng.choices(
                        ["completed", "cancelled", "pending"], [85, 10, 5]
                    )[0],
                    gross_amount=gross,
                    net_amount=net,
                )
            )
        ins(db, "orders", orders)
        ins(db, "order_items", items)
        payments = [
            dict(
                payment_id=i,
                order_id=o["order_id"],
                payment_date=o["order_date"],
                status="successful" if o["status"] == "completed" else "failed",
                amount=o["net_amount"] if o["status"] == "completed" else Decimal(0),
            )
            for i, o in enumerate(orders, 1)
        ]
        for i in range(len(payments) + 1, sizes["payments"] + 1):
            o = rng.choice(orders)
            payments.append(
                dict(
                    payment_id=i,
                    order_id=o["order_id"],
                    payment_date=o["order_date"],
                    status="failed",
                    amount=Decimal(0),
                )
            )
        ins(db, "payments", payments)
        eligible = [o for o in orders if o["status"] == "completed"]
        ins(
            db,
            "returns",
            [
                dict(
                    return_id=i,
                    order_id=o["order_id"],
                    return_date=min(anchor, o["order_date"] + timedelta(days=2)),
                    status="approved",
                    amount=(o["net_amount"] * Decimal(".1")).quantize(Decimal(".01")),
                )
                for i, o in enumerate(rng.sample(eligible, sizes["returns"]), 1)
            ],
        )
        ins(
            db,
            "visits",
            [
                dict(
                    visit_id=i,
                    customer_id=rng.randint(1, sizes["customers"]),
                    visit_date=anchor - timedelta(days=rng.randint(0, 365)),
                    is_valid=rng.random() > 0.05,
                )
                for i in range(1, sizes["visits"] + 1)
            ],
        )
        ins(
            db,
            "inventory",
            [
                dict(
                    inventory_id=i,
                    product_id=((i - 1) % sizes["products"]) + 1,
                    store_id=((i - 1) // sizes["products"]) % sizes["stores"] + 1,
                    quantity=rng.randrange(0, 300),
                )
                for i in range(1, sizes["inventory"] + 1)
            ],
        )
        counts = {
            name: db.execute(select(func.count()).select_from(t)).scalar_one()
            for name, t in meta.tables.items()
        }
    engine.dispose()
    return {
        "profile": profile,
        "anchor": str(anchor),
        "seed": 20261217,
        "counts": counts,
        "total": sum(counts.values()),
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    ap.add_argument("--profile", choices=["small", "large"], default="small")
    ap.add_argument("--anchor", type=date.fromisoformat)
    a = ap.parse_args()
    print(
        json.dumps(
            seed(a.url or Settings().business_database_url, a.profile, a.anchor),
            indent=2,
        )
    )
