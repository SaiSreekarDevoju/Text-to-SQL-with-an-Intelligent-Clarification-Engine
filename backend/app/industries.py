"""Domain specifications. A star marks a dimension, @ a foreign key, # a unit count and $ a monetary amount."""

specs = {
    "banking": """
*branches region branch_code
*customers region risk_band:low/medium/high
*accounts @customers @branches region account_type:savings/current $balance
transactions @accounts payment_rail:transfer/card/cash $amount
loans @accounts $principal $outstanding #term_months #defaulted
repayments @loans $paid #late
cards @accounts card_type:credit/debit #limit_units
deposits @accounts $deposit_value #term_days
applications @customers @branches decision:approved/declined/pending
""",
    "healthcare": """
*departments specialty:oncology/cardiology/neurology/orthopedics #beds
*patients region insurance:private/public/self
*doctors @departments grade:consultant/resident
appointments @patients @doctors region status:completed/cancelled check_in seen_at #wait_minutes #cancelled
admissions @patients @departments #stay_days
discharges @admissions destination:home/rehabilitation
treatments @admissions @doctors $cost
prescriptions @treatments #days_supply
billing @treatments $billed
claims @billing decision:accepted/denied/pending
""",
    "ecommerce": """
*customers region channel:organic/search/direct
*categories category:apparel/electronics/home
*products @categories $unit_price
orders @customers region $order_total #delivered
order_items @orders @products #units $line_total
payments @orders $paid
shipments @orders #transit_days
returns @order_items reason:damaged/size/other
refunds @returns $refunded
reviews @products @customers #stars
carts @customers #converted
""",
    "manufacturing": """
*factories region #capacity
*lines @factories shift:morning/night
*machines @lines machine_type:press/lathe/mill
work_orders @lines #target
batches @machines @work_orders #output #rejected #accepted
defects @batches defect_type:surface/fit/weight #defect_count
inspections @batches #sample_size
materials @factories $material_cost
maintenance @machines $repair_cost
downtime @machines #lost_minutes
inventory @materials #available
""",
    "education": """
*students region program:science/design/business
*instructors discipline:science/design/business
*courses @instructors #credit_hours
enrollments @students @courses status:completed/active/withdrawn #completed #withdrawn
assessments @enrollments #score
attendance @enrollments #present
completions @enrollments #credits
sessions @enrollments #study_minutes
fees @enrollments $tuition
""",
    "human_resources": """
*departments division:finance/product/operations
*roles track:individual/management
employees @departments @roles region #resigned
employment_history @employees #tenure_months
attendance @employees #absent
payroll @employees $base_pay $adjustment
recruitment @roles #hiring_days
reviews @employees #rating
promotions @employees $raise_value
resignations @employees reason:career/relocation/retirement
""",
    "logistics": """
*suppliers region #lead_days
*warehouses region #capacity
*products @suppliers #weight_kg
*vehicles vehicle_type:truck/van
*routes @warehouses #distance_km
inventory @products @warehouses #stock
shipments @routes @vehicles #promised_days #transit_days #on_time
shipment_items @shipments @products #units
deliveries @shipments #delay_days
costs @shipments $freight_cost
""",
    "it_services": """
*clients region tier:standard/premium
*agreements @clients #sla_hours
projects @clients $budget
assets @projects asset_type:server/workstation/router
tickets @agreements severity:low/medium/high #resolution_hours #breached
incidents @assets priority:p1/p2/p3
vulnerabilities @assets #remediation_days
resolutions @incidents #hours
findings @assets #unresolved
""",
    "retail": """
*stores region store_format:urban/outlet
*customers region tier:standard/gold
*categories department:food/clothing/household
*products @categories $unit_price $unit_cost
promotions @stores #discount_pct
sales @stores @customers region $amount $gross_profit
order_items @sales @products #units $line_total
inventory @stores @products #stock
returns @order_items reason:damaged/size/other
refunds @returns $refunded
visits @stores @customers #duration_minutes
""",
    "fintech": """
*merchants region segment:travel/retail/services
*customers region risk_band:low/medium/high
*methods rail:card/transfer/wallet
transactions @merchants @customers @methods $amount #successful #disputed #charged_back
settlements @transactions #settlement_days $settled
disputes @transactions reason:duplicate/fraud/service
refunds @transactions $refunded
chargebacks @disputes $chargeback
failures @transactions reason:declined/timeout
risk_events @transactions #risk_score
""",
}
definitions = {
    "banking": "loan default rate|loans|percent|defaulted;outstanding loan balance|loans|sum|outstanding;transaction volume|transactions|count;deposit value|deposits|sum|deposit_value;late repayment rate|repayments|percent|late",
    "healthcare": "average waiting time|appointments|avg|wait_minutes;appointment cancellation rate|appointments|percent|cancelled;average length of stay|admissions|avg|stay_days;treatment costs|treatments|sum|cost",
    "ecommerce": "average order value|orders|avg|order_total;gross revenue|orders|sum|order_total;conversion rate|carts|percent|converted;delivery rate|orders|percent|delivered",
    "manufacturing": "production yield|batches|ratio|accepted|output;defect rate|batches|ratio|rejected|output;machine downtime|downtime|sum|lost_minutes;maintenance cost|maintenance|sum|repair_cost",
    "education": "completion rate|enrollments|percent|completed;dropout rate|enrollments|percent|withdrawn;attendance rate|attendance|percent|present;average assessment score|assessments|avg|score",
    "human_resources": "employee attrition|employees|percent|resigned;absenteeism|attendance|percent|absent;hiring duration|recruitment|avg|hiring_days;headcount|employees|count",
    "logistics": "on time delivery rate|shipments|percent|on_time;average delivery duration|shipments|avg|transit_days;transportation cost|costs|sum|freight_cost;shipment delays|deliveries|avg|delay_days",
    "it_services": "sla breach rate|tickets|percent|breached;mean time to resolution|tickets|avg|resolution_hours;incident volume|incidents|count;unresolved findings|findings|sum|unresolved",
    "retail": "net sales|sales|sum|amount;gross profit|sales|sum|gross_profit;average basket|sales|avg|amount;stock on hand|inventory|sum|stock",
    "fintech": "payment success rate|transactions|percent|successful;dispute rate|transactions|percent|disputed;chargeback rate|transactions|percent|charged_back;settlement duration|settlements|avg|settlement_days;transaction volume|transactions|count",
}


def metrics(key):
    result = {}
    for entry in definitions.get(key, "").split(";"):
        if not entry:
            continue
        label, table, op, *fields = entry.split("|")
        result[label] = dict(table=table, op=op, column=fields[0] if fields else None)
        if len(fields) > 1:
            result[label]["denominator"] = fields[1]
    return result


industries = {
    key: " ".join(row.split()[0].strip("*") for row in spec.strip().splitlines())
    for key, spec in specs.items()
}
