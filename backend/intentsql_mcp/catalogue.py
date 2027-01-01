"""Single source of truth for protocol discovery, invocation and the web explorer."""

from mcp import types as t
from jsonschema import Draft202012Validator

DESCRIPTIONS = {
    "list_databases": "Discover authorized database connections",
    "get_database_info": "Retrieve approved database information",
    "get_database_health": "Check authorized connection health",
    "list_schemas": "Discover authorized database schemas",
    "list_tables": "Discover authorized tables and views",
    "describe_table": "Retrieve approved table metadata",
    "explore_schema": "Understand relevant schemas and relationships",
    "get_relationships": "Retrieve approved join relationships",
    "search_schema": "Search relevant tables and columns",
    "list_metrics": "Discover approved business metrics",
    "get_metric_definition": "Retrieve metric formulas and business definitions",
    "search_glossary": "Understand organization-specific terminology",
    "get_business_context": "Retrieve approved analytical context",
    "get_metric_lineage": "Identify metric source tables and relationships",
    "suggest_questions": "Suggest supported analytical questions",
    "analyze_question": "Interpret a natural-language question",
    "get_clarification": "Retrieve pending clarification requirements",
    "clarify_intent": "Submit answers to clarification questions",
    "get_resolved_intent": "Retrieve the validated analytical interpretation",
    "revise_intent": "Revise previously confirmed assumptions",
    "cancel_clarification": "Cancel an unresolved analytical request",
    "generate_sql": "Compile validated structured intent into SQL",
    "validate_query": "Verify query safety, scope and permissions",
    "estimate_query_cost": "Estimate analytical execution cost",
    "execute_query": "Execute an authorized validated query",
    "get_query_status": "Retrieve current query-processing status",
    "get_query_result": "Retrieve completed analytical results",
    "cancel_query": "Cancel an active authorized query",
    "explain_query": "Explain SQL logic and analytical interpretation",
    "ask_data": "Perform the complete natural-language analytical workflow",
    "continue_analysis": "Continue an existing analysis after clarification",
    "compare_results": "Compare authorized analytical results",
    "get_analysis_trace": "Retrieve analytical traceability",
    "suggest_followups": "Suggest relevant follow-up questions",
    "generate_report": "Create an authorized analytical report",
    "get_report_status": "Retrieve report-generation progress",
    "get_report": "Retrieve an authorized report",
    "get_chart_data": "Return structured visualization data",
    "export_results": "Generate an authorized result export",
    "list_saved_queries": "Discover accessible saved queries",
    "run_saved_query": "Execute a previously validated saved query",
    "check_data_quality": "Perform controlled read-only quality checks",
    "get_data_quality_summary": "Retrieve existing quality findings",
    "check_data_freshness": "Retrieve approved freshness information",
    "detect_schema_changes": "Compare approved schema versions",
}
PROMPTS = {
    "analyze_business_performance": "Ask which measure defines performance and which reporting window to compare.",
    "compare_reporting_periods": "Confirm calendar boundaries and compare matching intervals. Explain incomplete periods.",
    "identify_top_customers": "Confirm the ranking measure, limit and period. Do not infer a ranking from customer names.",
    "analyze_revenue_trends": "Inspect revenue definitions. Compare supported periods and distinguish gross from net revenue.",
    "investigate_data_quality": "Run approved quality checks and summarize missing values and broken links.",
    "explore_database_schema": "Describe permitted tables, fields and links before suggesting questions.",
    "create_management_report": "Confirm audience, measures and dates. Request approval before persisting a report.",
    "analyze_operational_performance": "Ask for an operational KPI and target before summarizing actual values.",
    "explain_business_metric": "Read the metric definition and lineage. State aggregation, grain and exclusions.",
    "perform_root_cause_analysis": "Compare authorized breakdowns. Separate evidence from hypotheses and avoid causal claims.",
}
GROUPS = {
    "databases:read": "list_databases get_database_info get_database_health",
    "schema:read": "list_schemas list_tables describe_table explore_schema get_relationships search_schema detect_schema_changes",
    "metrics:read": "list_metrics get_metric_definition get_business_context get_metric_lineage suggest_questions suggest_followups",
    "glossary:read": "search_glossary",
    "analysis:create": "analyze_question revise_intent ask_data",
    "analysis:read": "get_clarification get_resolved_intent get_query_status",
    "clarification:write": "clarify_intent continue_analysis",
    "sql:generate": "generate_sql validate_query estimate_query_cost explain_query",
    "query:execute": "execute_query",
    "query:cancel": "cancel_clarification cancel_query",
    "results:read": "get_query_result get_chart_data compare_results",
    "reports:create": "generate_report",
    "reports:read": "get_report_status get_report",
    "exports:create": "export_results",
    "data_quality:read": "check_data_quality get_data_quality_summary check_data_freshness",
    "saved_queries:read": "list_saved_queries",
    "saved_queries:execute": "run_saved_query",
    "audit:read": "get_analysis_trace",
}
NEEDS = {k: {scope} for scope, names in GROUPS.items() for k in names.split()}
assert NEEDS.keys() == DESCRIPTIONS.keys()
for k in "run_saved_query".split():
    NEEDS[k].update(["saved_queries:read", "analysis:create", "query:execute"])
for k in "get_report generate_report export_results".split():
    NEEDS[k].add("results:read")
for k in "analyze_question ask_data revise_intent clarify_intent continue_analysis run_saved_query".split():
    NEEDS[k].add("analysis:read")
NEEDS["get_metric_lineage"].add("schema:read")
NEEDS["generate_sql"].add("schema:read")
NEEDS["execute_query"].add("analysis:read")
NEEDS["get_analysis_trace"].add("analysis:read")
NEEDS["get_business_context"].add("schema:read")
NEEDS["suggest_questions"].add("schema:read")
NEEDS["suggest_followups"].add("schema:read")
CHANGE = set(
    "analyze_question ask_data clarify_intent continue_analysis execute_query generate_report export_results cancel_query cancel_clarification revise_intent run_saved_query check_data_quality detect_schema_changes".split()
)
PARAMS = {
    "describe_table": "table_id",
    "search_schema": "search",
    "search_glossary": "search",
    "get_metric_definition": "metric",
    "get_metric_lineage": "metric",
    "ask_data": "question ?request_id",
    "analyze_question": "question ?request_id",
    "revise_intent": "analysis_id question ?request_id",
    "clarify_intent": "analysis_id clarification_id answer ?request_id",
    "continue_analysis": "analysis_id ?clarification_id ?answer ?question ?request_id",
    "execute_query": "plan_id",
    "get_query_result": "analysis_id ?offset ?limit",
    "compare_results": "analysis_id other_id",
    "generate_report": "analysis_id title",
    "get_report": "report_id",
    "get_report_status": "report_id",
    "run_saved_query": "saved_id ?request_id",
}
for name in "get_clarification get_resolved_intent cancel_clarification generate_sql validate_query estimate_query_cost get_query_status cancel_query explain_query get_analysis_trace suggest_followups get_chart_data export_results".split():
    PARAMS[name] = "analysis_id"


def schema(name):
    args = PARAMS.get(name, "").split() + ["?database_id"]
    props = {}
    for item in args:
        k = item.lstrip("?")
        if k in ("offset", "limit"):
            props[k] = dict(
                type="integer",
                minimum=int(k == "limit"),
                maximum=500 if k == "offset" else 100,
            )
        else:
            props[k] = dict(
                type="string",
                minLength=1,
                maxLength={"question": 800, "answer": 120, "title": 120}.get(k, 90),
            )
            if k.endswith("_id"):
                props[k]["pattern"] = "^[a-zA-Z0-9_-]{1,90}$"
    return dict(
        type="object",
        properties=props,
        required=[k for k in args if not k.startswith("?")],
        additionalProperties=False,
    )


OUTPUT = dict(
    type="object",
    required=["status"],
    properties={
        "status": {"type": "string"},
        "execution_permitted": {"type": "boolean"},
        "analysis_id": {"type": "string"},
        "result": {"type": "object"},
        "options": {"type": "array"},
    },
)


def tool(name):
    return t.Tool(
        name=name,
        title=name.replace("_", " ").title(),
        description=DESCRIPTIONS[name]
        + ". Requires "
        + ", ".join(sorted(NEEDS[name]))
        + ". Use identifiers returned by this server. Never supply SQL or secrets.",
        inputSchema=schema(name),
        outputSchema=OUTPUT,
        annotations=t.ToolAnnotations(
            readOnlyHint=name not in CHANGE,
            destructiveHint=name.startswith("cancel_"),
            idempotentHint=name not in CHANGE or name == "execute_query",
            openWorldHint=True,
        ),
    )


validators = {k: Draft202012Validator(schema(k)) for k in NEEDS}
