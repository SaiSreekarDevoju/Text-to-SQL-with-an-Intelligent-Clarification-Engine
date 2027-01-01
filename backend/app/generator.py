from .industries import specs, metrics
from datetime import datetime, timedelta
import csv, json, random, sqlite3


def generate(size, output):
    for index, (key, spec) in enumerate(specs.items(), 1):
        folder = output / key
        folder.mkdir(exist_ok=True, parents=True)
        rng = random.Random(820 + index)
        scale = {"small": 1, "medium": 20, "large": 500}[size]
        rows = {}
        ddl = []
        tables = {}
        for line in spec.strip().splitlines():
            name, *tokens = line.split()
            dimension = name.startswith("*")
            name = name.strip("*")
            columns = {"id": "INTEGER PRIMARY KEY"}
            if not dimension:
                columns["occurred"] = "DATE NOT NULL"
            refs = {}
            choices = {}
            indexes = []
            for token in tokens:
                field, _, options = (
                    token[1:].partition(":")
                    if token[0] in "@$#"
                    else token.partition(":")
                )
                if token.startswith("@"):
                    target = field
                    field = target + "_id"
                    refs[field] = target
                    columns[field] = f'INTEGER NOT NULL REFERENCES "{target}"(id)'
                    indexes.append(field)
                elif token.startswith(("$", "#")):
                    columns[field] = "INTEGER"
                else:
                    columns[field] = "TEXT"
                    if options:
                        choices[field] = options.split("/")
            if dimension:
                columns["reference_code"] = "TEXT NOT NULL UNIQUE"
            indexes.extend(field for field in choices if field not in indexes)
            if "region" in columns:
                indexes.append("region")
            if "occurred" in columns:
                indexes.append("occurred")
            ddl.append(
                f'CREATE TABLE "{name}" ('
                + ", ".join(f'"{field}" {kind}' for field, kind in columns.items())
                + ");"
            )
            for field in indexes:
                ddl.append(f'CREATE INDEX "ix_{name}_{field}" ON "{name}"("{field}");')
            data = []
            rows[name] = data
            n = (20 if dimension else 100) * scale
            linked = {
                "completions": "completed",
                "resignations": "resigned",
                "disputes": "disputed",
                "failures": "successful",
                "settlements": "successful",
                "chargebacks": "charged_back",
            }
            parent = next(iter(refs.values()), None)
            candidates = rows.get(parent, [])
            if name in linked:
                candidates = [
                    r for r in candidates if r[linked[name]] == int(name != "failures")
                ]
                n = len(candidates)
            if name == "refunds" and key == "fintech":
                candidates = [
                    r for r in candidates if r["successful"] and not r["disputed"]
                ]
            if name in ("refunds", "returns"):
                n = min(len(candidates), 8 * scale)
            if name == "order_items":
                n *= 3
            if name in ("returns", "refunds") and candidates:
                candidates = rng.sample(candidates, n)
            for i in range(n):
                row = {"id": i + 1}
                when = datetime(2026, 12, 31) - timedelta(days=rng.randrange(720))
                if not dimension:
                    row["occurred"] = when.date()
                parents = {}
                for f in list(columns)[1:]:
                    if f == "occurred":
                        continue
                    if f in refs:
                        dest = refs[f]
                        pool = candidates if dest == parent else rows[dest]
                        record = (
                            pool[i % len(pool)] if dest == parent else rng.choice(pool)
                        )
                        parents[dest] = record
                        row[f] = record["id"]
                        if "occurred" in record:
                            row["occurred"] = record["occurred"]
                    elif f == "region":
                        row[f] = rng.choices(["East", "West", "North", "South"], [17, 38, 25, 20])[0]
                    elif f in choices:
                        row[f] = rng.choice(choices[f])
                    else:
                        row[f] = rng.randint(1, 100)
                r = parents.get(parent, {})
                for flag, prob in [
                    ("resigned", 0.14),
                    ("absent", 0.09),
                    ("present", 0.91),
                    ("converted", 0.32),
                    ("late", 0.08),
                    ("defaulted", 0.07),
                    ("delivered", 0.94),
                    ("unresolved", 0.27),
                ]:
                    if flag in row:
                        row[flag] = int(rng.random() < prob)
                if dimension:
                    row["reference_code"] = f"{key[:3].upper()}-{name[:4].upper()}-{i+1:07d}"
                if name == "accounts":
                    row.update(region=parents["branches"]["region"], balance=int(rng.lognormvariate(9,1.2)))
                if name == "transactions":
                    row["amount"] = max(1, int(rng.lognormvariate(5.6,1.25)))
                if name == "orders":
                    row.update(order_total=0, region=r["region"])
                if name == "sales":
                    row.update(amount=0,gross_profit=0,region=r["region"])
                if name == "products" and "unit_price" in row:
                    row["unit_price"] = max(5,int(rng.lognormvariate(4.2,0.85)))
                if name == "promotions" and "discount_pct" in row:
                    row["discount_pct"] = rng.choice([5,10,15,20,25,30])
                if name == "assessments":
                    row["score"] = max(0,min(100,round(rng.gauss(74,14))))
                if name == "agreements":
                    row["sla_hours"] = rng.choice([4,8,24,48,72])
                if name == "tickets":
                    row["resolution_hours"] = max(1,round(rng.expovariate(1/14)))
                if name == "loans":
                    principal = rng.randint(10, 150) * 10000
                    row.update(
                        principal=principal,
                        outstanding=principal - rng.randrange(principal),
                        term_months=rng.choice([12, 24, 36, 60]),
                    )
                if name == "repayments":
                    row["paid"] = r["principal"] - r["outstanding"]
                if name=="admissions":
                    row["stay_days"]=1+int(20*(row["stay_days"]/100)**3)
                    row["occurred"]=min(row["occurred"],datetime(2026,12,31).date()-timedelta(days=row["stay_days"]))
                if name=="discharges":row["occurred"]=r["occurred"]+timedelta(days=r["stay_days"])
                if name=="branches":row["branch_code"]=f"BR-{i+1:04d}"
                if name=="settlements":row["settlement_days"]=1+row["settlement_days"]%5
                if name=="completions":row["credits"]=rows["courses"][r["courses_id"]-1]["credit_hours"]
                if name=="courses":row["credit_hours"]=1+row["credit_hours"]%5
                if name == "appointments":
                    start = when.replace(
                        hour=rng.randrange(8, 18), minute=rng.randrange(60)
                    )
                    wait = int(rng.expovariate(0.045))
                    cancelled = rng.random() < 0.12
                    row.update(
                        region=r["region"],
                        status="cancelled" if cancelled else "completed",
                        cancelled=int(cancelled),
                        wait_minutes=None if cancelled else wait,
                        check_in=None if cancelled else start,
                        seen_at=None if cancelled else start + timedelta(minutes=wait),
                    )
                if name == "enrollments":
                    row.update(
                        completed=int(row["status"] == "completed"),
                        withdrawn=int(row["status"] == "withdrawn"),
                    )
                if name == "payroll":
                    row.update(
                        base_pay=rng.randrange(20000, 120000),
                        adjustment=rng.randrange(-500, 500),
                    )
                if name == "batches":
                    output_count = rng.randint(250, 1500)
                    rejected = rng.randint(0, 30)
                    row.update(
                        output=output_count,
                        rejected=rejected,
                        accepted=output_count - rejected,
                    )
                if name == "defects":
                    row["defect_count"] = r["rejected"]
                if name == "tickets":
                    row["breached"] = int(row["resolution_hours"] > r["sla_hours"])
                if name == "products" and "unit_cost" in row:
                    row["unit_cost"] = int(row["unit_price"] * 0.68)
                if name == "order_items":
                    units = rng.randint(1, 5)
                    total = units * parents["products"]["unit_price"]
                    row.update(units=units, line_total=total)
                    if key == "ecommerce":
                        r["order_total"] += total
                    else:
                        r.update(
                            amount=r["amount"] + total,
                            gross_profit=r["gross_profit"] + total
                            - units * parents["products"]["unit_cost"],
                        )
                if name == "payments":
                    row["paid"] = r["order_total"]
                if name == "shipments" and key == "logistics":
                    row.update(
                        occurred=min(row["occurred"],datetime(2026,12,24).date()), promised_days=5, transit_days=rng.randrange(1, 8), on_time=0
                    )
                    row["on_time"] = int(row["transit_days"] <= 5)
                if name == "deliveries":
                    row["occurred"] += timedelta(days=r["transit_days"])
                    row["delay_days"] = max(0, r["transit_days"] - r["promised_days"])
                if name == "transactions" and key == "fintech":
                    row["occurred"] = min(row["occurred"],datetime(2026,12,26).date())
                    ok = rng.random() < 0.88
                    dispute = ok and rng.random() < 0.12
                    row.update(
                        successful=int(ok),
                        disputed=int(dispute),
                        charged_back=int(dispute and rng.random() < 0.5),
                    )
                if name == "settlements":
                    row["settled"] = r["amount"]
                    row["occurred"] += timedelta(days=row["settlement_days"])
                if name == "disputes":
                    row["charged_back"] = r["charged_back"]
                if name == "chargebacks":
                    row["chargeback"] = rows["transactions"][r["transactions_id"] - 1][
                        "amount"
                    ]
                if name == "refunds":
                    row["refunded"] = (
                        r["amount"]
                        if key == "fintech"
                        else rows["order_items"][r["order_items_id"] - 1]["line_total"]
                    )
                if name == "reviews":
                    row["stars" if key == "ecommerce" else "rating"] = rng.randint(1, 5)
                data.append(row)
            tables[name] = dict(rows=len(data), columns=columns, relationships=refs)
        for name, data in rows.items():
            with (folder / (name + ".csv")).open("w", newline="") as f:
                writer = csv.DictWriter(
                    f, fieldnames=tables[name]["columns"], extrasaction="ignore"
                )
                writer.writeheader()
                writer.writerows(data)
        (folder / "schema.sql").write_text("\n".join(ddl))
        (folder / "catalog.json").write_text(
            json.dumps(
                dict(
                    id=f"DEMO-{index:03}",
                    industry=key,
                    tables=tables,
                    metrics=metrics(key),
                    seed=820 + index,
                ),
                indent=2,
            )
        )
