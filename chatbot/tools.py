import json
import re

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementState

_IDENTIFIER_RE = re.compile(r"^[a-zA-Z0-9_]+$")
_SELECT_RE = re.compile(r"^\s*(WITH|SELECT)\b", re.IGNORECASE)
_SAFE_SEARCH_RE = re.compile(r"[^a-zA-Z0-9_ \-]")
TABLE_SENTINEL = "__TABLE__:"
CHART_SENTINEL = "__CHART__:"
DIAGRAM_SENTINEL = "__DIAGRAM__:"
_ALLOWED_CHART_TYPES = {"bar", "line", "area", "scatter"}

_WAREHOUSE_ID_PARAM = {
    "warehouse_id": {
        "type": "string",
        "description": "SQL warehouse ID to run the query on. Call list_warehouses first if unknown.",
    }
}


def validate_identifier(name: str) -> str:
    """Reject any name that contains characters beyond letters, digits, and underscores."""
    if not _IDENTIFIER_RE.match(name):
        raise ValueError(
            f"Invalid identifier {name!r}: only letters, digits, and underscores are allowed."
        )
    return name


def validate_limit(value) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError("Limit must be an integer.")
    if not (1 <= n <= 100):
        raise ValueError("Limit must be between 1 and 100.")
    return n


def _run_sql(statement: str, warehouse_id: str) -> str:
    if not warehouse_id or "<" in warehouse_id or ">" in warehouse_id:
        return (
            "Error: warehouse_id is missing or is a placeholder. "
            "Call list_warehouses to get real warehouse IDs, then retry with an actual ID."
        )
    try:
        client = WorkspaceClient()
        result = client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=statement,
            wait_timeout="30s",
        )
    except Exception as e:
        return f"Error executing SQL: {e}"
    if result.status.state != StatementState.SUCCEEDED:
        return f"Error: {result.status.error.message}"
    if not result.result or not result.result.data_array:
        return "No results."
    cols = [c.name for c in result.manifest.schema.columns]
    rows = [dict(zip(cols, row)) for row in result.result.data_array]
    return json.dumps(rows, indent=2)


def show_catalogs(warehouse_id: str) -> str:
    return _run_sql("SHOW CATALOGS", warehouse_id)


def show_schemas(catalog: str, warehouse_id: str) -> str:
    return _run_sql(f"SHOW SCHEMAS IN {validate_identifier(catalog)}", warehouse_id)


def show_tables(catalog: str, schema: str, warehouse_id: str) -> str:
    c, s = validate_identifier(catalog), validate_identifier(schema)
    return _run_sql(f"SHOW TABLES IN {c}.{s}", warehouse_id)


def describe_table(catalog: str, schema: str, table: str, warehouse_id: str) -> str:
    c, s, t = validate_identifier(catalog), validate_identifier(schema), validate_identifier(table)
    return _run_sql(f"DESCRIBE TABLE {c}.{s}.{t}", warehouse_id)


def select_data(catalog: str, schema: str, table: str, warehouse_id: str, limit: int = 10) -> str:
    c, s, t = validate_identifier(catalog), validate_identifier(schema), validate_identifier(table)
    n = validate_limit(limit)
    return _run_sql(f"SELECT * FROM {c}.{s}.{t} LIMIT {n}", warehouse_id)


def search_tables(pattern: str, catalog: str, warehouse_id: str) -> str:
    safe = _SAFE_SEARCH_RE.sub("", pattern).strip()
    if not safe:
        return "Error: pattern contains no searchable characters."
    cat = validate_identifier(catalog)
    sql = (
        "SELECT table_schema, table_name "
        f"FROM {cat}.information_schema.tables "
        f"WHERE lower(table_name) LIKE lower('%{safe}%') "
        f"   OR lower(table_schema) LIKE lower('%{safe}%') "
        "ORDER BY table_schema, table_name "
        "LIMIT 20"
    )
    return _run_sql(sql, warehouse_id)


def run_query(sql: str, warehouse_id: str) -> str:
    if not _SELECT_RE.match(sql):
        return "Error: only SELECT (or WITH ... SELECT) queries are allowed."
    return _run_sql(sql, warehouse_id)


def display_table(data_json: str) -> str:
    try:
        data = json.loads(data_json)
    except json.JSONDecodeError as e:
        return f"Error: invalid JSON: {e}"
    if not isinstance(data, list):
        return "Error: data must be a JSON array."
    return f"{TABLE_SENTINEL}{data_json}"


def plot_chart(data_json: str, chart_type: str, x_column: str, y_columns: list, title: str = "") -> str:
    if chart_type not in _ALLOWED_CHART_TYPES:
        return f"Error: chart_type must be one of {sorted(_ALLOWED_CHART_TYPES)}."
    try:
        data = json.loads(data_json)
    except json.JSONDecodeError as e:
        return f"Error: invalid JSON: {e}"
    if not isinstance(data, list):
        return "Error: data must be a JSON array."
    if isinstance(y_columns, str):
        y_columns = [y_columns]
    payload = {
        "data": data,
        "chart_type": chart_type,
        "x_column": x_column,
        "y_columns": y_columns,
        "title": title,
    }
    return f"{CHART_SENTINEL}{json.dumps(payload)}"


_KEY_ATTR_RE = re.compile(r'id$', re.IGNORECASE)


def _filter_key_attrs(attrs: list) -> list:
    """Keep only key columns (ending in id/ID). Falls back to the first attr if none match."""
    if not attrs:
        return attrs
    key = [a for a in attrs if _KEY_ATTR_RE.search(a.get("name", ""))]
    return key if key else attrs[:1]


_CARDINALITY_MAP = {
    "one_to_many": "||--o{",
    "one_to_many_required": "||--|{",
    "one_to_one": "||--||",
    "many_to_many": "}o--o{",
}


def _build_er_mermaid(entities: list, relationships: list) -> str:
    lines = ["%%{init: {'er': {'layoutDirection': 'LR'}}}%%", "erDiagram"]
    for entity in entities:
        name = entity.get("name", "").strip()
        if not name:
            continue
        attrs = entity.get("attributes", [])
        if attrs:
            lines.append(f"    {name} {{")
            for attr in attrs:
                a_type = attr.get("type", "string")
                a_name = attr.get("name", "")
                if a_name:
                    lines.append(f"        {a_type} {a_name}")
            lines.append("    }")
        else:
            lines.append(f"    {name}")
    for rel in relationships:
        from_e = rel.get("from", "")
        to_e = rel.get("to", "")
        cardinality = _CARDINALITY_MAP.get(rel.get("cardinality", ""), "||--o{")
        label = rel.get("label", "has")
        if from_e and to_e:
            lines.append(f'    {from_e} {cardinality} {to_e} : "{label}"')
    return "\n".join(lines)


def render_er_diagram(entities: list, relationships: list, title: str = "", detailed: bool = False) -> str:
    if not entities or not isinstance(entities, list):
        return "Error: entities must be a non-empty array."
    if not isinstance(relationships, list):
        return "Error: relationships must be an array."
    if not detailed:
        entities = [
            {**e, "attributes": _filter_key_attrs(e.get("attributes", []))}
            for e in entities
        ]
    mermaid_code = _build_er_mermaid(entities, relationships)
    payload = {"mermaid_code": mermaid_code, "title": title}
    return f"{DIAGRAM_SENTINEL}{json.dumps(payload)}"


def list_warehouses() -> str:
    client = WorkspaceClient()
    warehouses = [
        {
            "id": w.id,
            "name": w.name,
            "state": w.state.value if w.state else None,
            "cluster_size": w.cluster_size,
            "warehouse_type": w.warehouse_type.value if w.warehouse_type else None,
        }
        for w in client.warehouses.list()
    ]
    return json.dumps(warehouses, indent=2) if warehouses else "No warehouses found."


def execute_tool(name: str, args: dict) -> str:
    if name == "search_tables":
        return search_tables(args["pattern"], args["catalog"], args["warehouse_id"])
    if name == "run_query":
        return run_query(args["sql"], args["warehouse_id"])
    if name == "render_er_diagram":
        return render_er_diagram(args["entities"], args["relationships"], args.get("title", ""), args.get("detailed", False))
    if name == "plot_chart":
        return plot_chart(
            args["data_json"],
            args["chart_type"],
            args["x_column"],
            args["y_columns"],
            args.get("title", ""),
        )
    if name == "display_table":
        return display_table(args["data_json"])
    if name == "list_warehouses":
        return list_warehouses()
    if name == "show_catalogs":
        return show_catalogs(args["warehouse_id"])
    if name == "show_schemas":
        return show_schemas(args["catalog"], args["warehouse_id"])
    if name == "show_tables":
        return show_tables(args["catalog"], args["schema"], args["warehouse_id"])
    if name == "describe_table":
        return describe_table(args["catalog"], args["schema"], args["table"], args["warehouse_id"])
    if name == "select_data":
        return select_data(args["catalog"], args["schema"], args["table"], args["warehouse_id"], args.get("limit", 10))
    return f"Unknown tool: {name}"


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "run_query",
            "description": (
                "Execute a custom SELECT SQL query and return the results as JSON. "
                "Use this (not select_data) when building chart or aggregated data: "
                "write a query with GROUP BY, COUNT, SUM, AVG, etc. suited to the visualization. "
                "Only SELECT and WITH...SELECT (CTE) statements are allowed."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {
                        "type": "string",
                        "description": "A SELECT SQL statement, optionally with GROUP BY / aggregations.",
                    },
                    **_WAREHOUSE_ID_PARAM,
                },
                "required": ["sql", "warehouse_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "display_table",
            "description": (
                "Render a JSON array as an interactive table in the UI. "
                "Call this for EVERY list of objects or rows — select_data results, schemas, tables, "
                "warehouses, columns, catalogs. This tool owns all data display: after calling it, "
                "your text response must only add a brief one-sentence summary, never list the items again. "
                "Pass the raw JSON string exactly as returned by the data tool. "
                "Do NOT call this when you are about to call plot_chart with the same data — the chart replaces the table."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "data_json": {
                        "type": "string",
                        "description": "A JSON array string to render as a table.",
                    }
                },
                "required": ["data_json"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plot_chart",
            "description": (
                "Render data as an interactive chart in the UI. "
                "Use this ONLY when the user explicitly asks to visualize, plot, draw a graph, or create a chart. "
                "Do NOT call it automatically — use display_table by default. "
                "After calling it, add only a brief sentence in your text response."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "data_json": {
                        "type": "string",
                        "description": "JSON array of row objects to plot.",
                    },
                    "chart_type": {
                        "type": "string",
                        "enum": ["bar", "line", "area", "scatter"],
                        "description": "Type of chart to render.",
                    },
                    "x_column": {
                        "type": "string",
                        "description": "Column name for the x-axis.",
                    },
                    "y_columns": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "One or more column names for the y-axis.",
                    },
                    "title": {
                        "type": "string",
                        "description": "Optional chart title.",
                    },
                },
                "required": ["data_json", "chart_type", "x_column", "y_columns"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "render_er_diagram",
            "description": (
                "Render an ER diagram from a structured schema definition. "
                "Use ONLY when the user explicitly asks for a diagram or ER diagram. "
                "Call describe_table on EVERY table to be included before calling this tool. "
                "Include ALL tables that belong to the schema — never drop tables to save space. "
                "Per entity always include the primary key column (usually first column or ending in ID/_id). "
                "Also include FK columns (ending in ID, _id, Id, or _ID). "
                "Omit all other regular attributes to keep entities compact. "
                "Add other columns only when the user explicitly asks for full detail. "
                "Infer foreign keys from those columns; "
                "use 'one_to_many' cardinality for a nullable FK, 'one_to_many_required' for non-nullable. "
                "NEVER output or echo Mermaid code as text — always use this tool. "
                "After calling, write only one brief sentence in your text response."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entities": {
                        "type": "array",
                        "description": "Tables to include in the diagram.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string", "description": "Table name (uppercase)."},
                                "attributes": {
                                    "type": "array",
                                    "description": "Columns of the table.",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "type": {"type": "string", "description": "Data type (e.g. int, string, date)."},
                                            "name": {"type": "string", "description": "Column name."},
                                        },
                                        "required": ["type", "name"],
                                    },
                                },
                            },
                            "required": ["name"],
                        },
                    },
                    "relationships": {
                        "type": "array",
                        "description": "Foreign-key relationships between tables.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "from": {"type": "string", "description": "Parent entity name."},
                                "to": {"type": "string", "description": "Child entity name."},
                                "cardinality": {
                                    "type": "string",
                                    "enum": ["one_to_many", "one_to_many_required", "one_to_one", "many_to_many"],
                                },
                                "label": {"type": "string", "description": "Relationship verb (e.g. 'places', 'contains')."},
                            },
                            "required": ["from", "to", "cardinality", "label"],
                        },
                    },
                    "title": {
                        "type": "string",
                        "description": "Optional diagram title.",
                    },
                    "detailed": {
                        "type": "boolean",
                        "description": "If true, show all columns. Default false shows only key columns (ending in id/ID) to keep entities compact.",
                    },
                },
                "required": ["entities", "relationships"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_tables",
            "description": (
                "Search for tables matching a name pattern ACROSS ALL SCHEMAS in a catalog in one call. "
                "Use this — not show_tables — whenever the user asks to find tables by name "
                "(e.g. 'find tables with transaction in the name', 'list all order-related tables'). "
                "show_tables only covers one schema; this covers the whole catalog. "
                "Returns up to 20 matches."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {
                        "type": "string",
                        "description": "Search term — matched against table and schema names (case-insensitive).",
                    },
                    "catalog": {
                        "type": "string",
                        "description": "Catalog to search in.",
                    },
                    **_WAREHOUSE_ID_PARAM,
                },
                "required": ["pattern", "catalog", "warehouse_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_warehouses",
            "description": "List all SQL warehouses in the Databricks workspace with their IDs, names, states, sizes, and types.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "show_catalogs",
            "description": "List all catalogs available in the Databricks workspace.",
            "parameters": {
                "type": "object",
                "properties": _WAREHOUSE_ID_PARAM,
                "required": ["warehouse_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "show_schemas",
            "description": "List all schemas inside a catalog.",
            "parameters": {
                "type": "object",
                "properties": {
                    "catalog": {"type": "string", "description": "Catalog name."},
                    **_WAREHOUSE_ID_PARAM,
                },
                "required": ["catalog", "warehouse_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "show_tables",
            "description": "List all tables inside a catalog schema.",
            "parameters": {
                "type": "object",
                "properties": {
                    "catalog": {"type": "string", "description": "Catalog name."},
                    "schema": {"type": "string", "description": "Schema name."},
                    **_WAREHOUSE_ID_PARAM,
                },
                "required": ["catalog", "schema", "warehouse_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "describe_table",
            "description": "Describe the columns, data types, and comments of a table.",
            "parameters": {
                "type": "object",
                "properties": {
                    "catalog": {"type": "string", "description": "Catalog name."},
                    "schema": {"type": "string", "description": "Schema name."},
                    "table": {"type": "string", "description": "Table name."},
                    **_WAREHOUSE_ID_PARAM,
                },
                "required": ["catalog", "schema", "table", "warehouse_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "select_data",
            "description": "Preview rows from a table (max 100 rows).",
            "parameters": {
                "type": "object",
                "properties": {
                    "catalog": {"type": "string", "description": "Catalog name."},
                    "schema": {"type": "string", "description": "Schema name."},
                    "table": {"type": "string", "description": "Table name."},
                    "limit": {
                        "type": "integer",
                        "description": "Number of rows to return (1–100, default 10).",
                    },
                    **_WAREHOUSE_ID_PARAM,
                },
                "required": ["catalog", "schema", "table", "warehouse_id"],
            },
        },
    },
]
