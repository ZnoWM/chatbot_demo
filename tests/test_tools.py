import sys
import os
import json
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "chatbot"))

import pytest
from tools import (validate_identifier, validate_limit, execute_tool, list_warehouses,
                   display_table, plot_chart, render_er_diagram, run_query, search_tables,
                   TABLE_SENTINEL, CHART_SENTINEL, DIAGRAM_SENTINEL,
                   _build_er_mermaid, _CARDINALITY_MAP, _filter_key_attrs)

WH = "warehouse-abc"


# --- validate_identifier ---

@pytest.mark.parametrize("name", ["my_catalog", "CATALOG1", "_private", "abc123", "A"])
def test_valid_identifiers(name):
    assert validate_identifier(name) == name


@pytest.mark.parametrize("bad", [
    "catalog; DROP TABLE foo",
    "cat'alog",
    "cat.alog",
    "cat alog",
    "cat-alog",
    "",
    "cat`alog",
    "cat/*comment*/alog",
    "1=1--",
])
def test_invalid_identifiers_rejected(bad):
    with pytest.raises(ValueError, match="Invalid identifier"):
        validate_identifier(bad)


# --- validate_limit ---

@pytest.mark.parametrize("val,expected", [(1, 1), (10, 10), (100, 100), ("50", 50)])
def test_valid_limits(val, expected):
    assert validate_limit(val) == expected


@pytest.mark.parametrize("bad", [0, -1, 101, 1000, "abc", None])
def test_invalid_limits_rejected(bad):
    with pytest.raises(ValueError):
        validate_limit(bad)


# --- display_table ---

def test_display_table_valid_array():
    data = [{"id": 1, "name": "Alice"}]
    result = display_table(json.dumps(data))
    assert result.startswith(TABLE_SENTINEL)
    assert json.loads(result[len(TABLE_SENTINEL):]) == data


def test_display_table_invalid_json():
    result = display_table("not json")
    assert "Error" in result


def test_display_table_non_array():
    result = display_table(json.dumps({"key": "value"}))
    assert "Error" in result


def test_execute_tool_display_table():
    with patch("tools.display_table", return_value="sentinel") as m:
        execute_tool("display_table", {"data_json": "[]"})
    m.assert_called_once_with("[]")


# --- plot_chart ---

def test_plot_chart_valid():
    data = [{"x": 1, "y": 10}, {"x": 2, "y": 20}]
    result = plot_chart(json.dumps(data), "bar", "x", ["y"], "My Chart")
    assert result.startswith(CHART_SENTINEL)
    payload = json.loads(result[len(CHART_SENTINEL):])
    assert payload["chart_type"] == "bar"
    assert payload["x_column"] == "x"
    assert payload["y_columns"] == ["y"]
    assert payload["title"] == "My Chart"
    assert payload["data"] == data


def test_plot_chart_invalid_chart_type():
    result = plot_chart("[]", "pie", "x", ["y"])
    assert "Error" in result


def test_plot_chart_invalid_json():
    result = plot_chart("not json", "bar", "x", ["y"])
    assert "Error" in result


def test_plot_chart_non_array_data():
    result = plot_chart('{"key": "val"}', "bar", "x", ["y"])
    assert "Error" in result


def test_plot_chart_string_y_coerced_to_list():
    data = [{"x": 1, "y": 5}]
    result = plot_chart(json.dumps(data), "line", "x", "y")
    payload = json.loads(result[len(CHART_SENTINEL):])
    assert payload["y_columns"] == ["y"]


def test_execute_tool_plot_chart():
    with patch("tools.plot_chart", return_value="chart") as m:
        execute_tool("plot_chart", {"data_json": "[]", "chart_type": "bar", "x_column": "x", "y_columns": ["y"]})
    m.assert_called_once_with("[]", "bar", "x", ["y"], "")


# --- run_query ---

@pytest.mark.parametrize("sql", [
    "SELECT * FROM main.default.users",
    "select count(*) from orders",
    "WITH cte AS (SELECT 1) SELECT * FROM cte",
    "  SELECT id, COUNT(*) FROM orders GROUP BY id",
])
def test_run_query_allows_select(sql):
    with patch("tools._run_sql", return_value="[]") as mock_sql:
        result = run_query(sql, "wh-1")
    mock_sql.assert_called_once_with(sql, "wh-1")
    assert result == "[]"


@pytest.mark.parametrize("sql", [
    "DROP TABLE users",
    "INSERT INTO t VALUES (1)",
    "UPDATE t SET x=1",
    "DELETE FROM t",
    "; SELECT 1",
])
def test_run_query_blocks_non_select(sql):
    result = run_query(sql, "wh-1")
    assert "Error" in result


def test_execute_tool_run_query():
    with patch("tools.run_query", return_value="rows") as m:
        execute_tool("run_query", {"sql": "SELECT 1", "warehouse_id": "wh-1"})
    m.assert_called_once_with("SELECT 1", "wh-1")


# --- _filter_key_attrs ---

def test_filter_key_attrs_keeps_id_columns():
    attrs = [
        {"type": "bigint", "name": "customerID"},
        {"type": "string", "name": "name"},
        {"type": "bigint", "name": "franchise_id"},
        {"type": "string", "name": "email"},
    ]
    result = _filter_key_attrs(attrs)
    names = [a["name"] for a in result]
    assert "customerID" in names
    assert "franchise_id" in names
    assert "name" not in names
    assert "email" not in names


def test_filter_key_attrs_fallback_to_first_when_no_id_cols():
    attrs = [{"type": "string", "name": "city"}, {"type": "string", "name": "country"}]
    result = _filter_key_attrs(attrs)
    assert result == [attrs[0]]


def test_filter_key_attrs_empty_list():
    assert _filter_key_attrs([]) == []


# --- render_er_diagram ---

ENTITIES = [
    {"name": "CUSTOMER", "attributes": [{"type": "int", "name": "id"}, {"type": "string", "name": "name"}]},
    {"name": "ORDER", "attributes": [{"type": "int", "name": "order_id"}, {"type": "int", "name": "customer_id"}]},
]
RELATIONSHIPS = [{"from": "CUSTOMER", "to": "ORDER", "cardinality": "one_to_many", "label": "places"}]


def test_build_er_mermaid_starts_with_erdiagram():
    result = _build_er_mermaid(ENTITIES, RELATIONSHIPS)
    assert "erDiagram" in result
    assert "layoutDirection" in result


def test_build_er_mermaid_lr_layout_directive():
    result = _build_er_mermaid(ENTITIES, RELATIONSHIPS)
    assert result.startswith("%%{init:")
    assert "'LR'" in result


def test_build_er_mermaid_contains_entity_names():
    result = _build_er_mermaid(ENTITIES, RELATIONSHIPS)
    assert "CUSTOMER" in result
    assert "ORDER" in result


def test_build_er_mermaid_contains_attributes():
    result = _build_er_mermaid(ENTITIES, RELATIONSHIPS)
    assert "int id" in result
    assert "string name" in result


def test_build_er_mermaid_relationship_line():
    result = _build_er_mermaid(ENTITIES, RELATIONSHIPS)
    assert 'CUSTOMER ||--o{ ORDER : "places"' in result


def test_build_er_mermaid_no_fused_braces():
    result = _build_er_mermaid(ENTITIES, RELATIONSHIPS)
    for line in result.splitlines():
        assert not (line.rstrip().endswith("}") and "||" in line), \
            f"Fused brace/relationship on same line: {line!r}"


@pytest.mark.parametrize("cardinality,expected", list(_CARDINALITY_MAP.items()))
def test_build_er_mermaid_cardinality_map(cardinality, expected):
    rels = [{"from": "A", "to": "B", "cardinality": cardinality, "label": "ref"}]
    result = _build_er_mermaid([{"name": "A"}, {"name": "B"}], rels)
    assert expected in result


def test_build_er_mermaid_unknown_cardinality_defaults():
    rels = [{"from": "A", "to": "B", "cardinality": "unknown", "label": "ref"}]
    result = _build_er_mermaid([{"name": "A"}, {"name": "B"}], rels)
    assert "||--o{" in result


def test_build_er_mermaid_entity_without_attributes():
    result = _build_er_mermaid([{"name": "THING"}], [])
    assert "THING" in result
    # init directive uses braces; entity itself should have no attribute block
    lines = [l for l in result.splitlines() if "THING" in l]
    assert all("{" not in l for l in lines)


def test_render_er_diagram_simplified_strips_non_key_attrs():
    entities = [{"name": "CUSTOMER", "attributes": [
        {"type": "bigint", "name": "customerID"},
        {"type": "string", "name": "name"},
        {"type": "string", "name": "email"},
    ]}]
    result = render_er_diagram(entities, [])
    code = json.loads(result[len(DIAGRAM_SENTINEL):])["mermaid_code"]
    assert "customerID" in code
    assert "email" not in code
    assert "name" not in code.split("customerID", 1)[-1]


def test_render_er_diagram_detailed_keeps_all_attrs():
    entities = [{"name": "CUSTOMER", "attributes": [
        {"type": "bigint", "name": "customerID"},
        {"type": "string", "name": "name"},
    ]}]
    result = render_er_diagram(entities, [], detailed=True)
    code = json.loads(result[len(DIAGRAM_SENTINEL):])["mermaid_code"]
    assert "customerID" in code
    assert "name" in code


def test_render_er_diagram_returns_sentinel():
    result = render_er_diagram(ENTITIES, RELATIONSHIPS, "My ER")
    assert result.startswith(DIAGRAM_SENTINEL)
    payload = json.loads(result[len(DIAGRAM_SENTINEL):])
    assert payload["title"] == "My ER"
    assert "erDiagram" in payload["mermaid_code"]
    assert payload["mermaid_code"].startswith("%%{init:")


def test_render_er_diagram_no_title():
    result = render_er_diagram(ENTITIES, RELATIONSHIPS)
    payload = json.loads(result[len(DIAGRAM_SENTINEL):])
    assert payload["title"] == ""


def test_render_er_diagram_empty_entities():
    result = render_er_diagram([], RELATIONSHIPS)
    assert "Error" in result


def test_render_er_diagram_non_list_entities():
    result = render_er_diagram("not a list", RELATIONSHIPS)
    assert "Error" in result


def test_render_er_diagram_non_list_relationships():
    result = render_er_diagram(ENTITIES, "not a list")
    assert "Error" in result


def test_execute_tool_render_er_diagram():
    with patch("tools.render_er_diagram", return_value="diag") as m:
        execute_tool("render_er_diagram", {"entities": ENTITIES, "relationships": RELATIONSHIPS, "title": "T"})
    m.assert_called_once_with(ENTITIES, RELATIONSHIPS, "T", False)


def test_execute_tool_render_er_diagram_no_title():
    with patch("tools.render_er_diagram", return_value="diag") as m:
        execute_tool("render_er_diagram", {"entities": ENTITIES, "relationships": RELATIONSHIPS})
    m.assert_called_once_with(ENTITIES, RELATIONSHIPS, "", False)


# --- search_tables ---

def test_search_tables_valid():
    with patch("tools._run_sql", return_value="[]") as mock_sql:
        result = search_tables("orders", "main", WH)
    assert mock_sql.called
    sql_arg = mock_sql.call_args[0][0]
    assert "information_schema.tables" in sql_arg
    assert "orders" in sql_arg


def test_search_tables_strips_unsafe_chars():
    with patch("tools._run_sql", return_value="[]") as mock_sql:
        search_tables("orders'; DROP TABLE--", "main", WH)
    sql_arg = mock_sql.call_args[0][0]
    # single quote and semicolon are the real injection vectors; both must be gone
    assert ";" not in sql_arg
    assert "'" not in sql_arg.split("lower('%")[1].split("%')")[0]


def test_search_tables_empty_after_strip():
    result = search_tables("!@#$%^&*()", "main", WH)
    assert "Error" in result


def test_execute_tool_search_tables():
    with patch("tools.search_tables", return_value="rows") as m:
        execute_tool("search_tables", {"pattern": "orders", "catalog": "main", "warehouse_id": WH})
    m.assert_called_once_with("orders", "main", WH)


# --- list_warehouses ---

def test_list_warehouses_returns_json():
    mock_w = MagicMock()
    mock_w.id = "abc123"
    mock_w.name = "My Warehouse"
    mock_w.state.value = "RUNNING"
    mock_w.cluster_size = "Small"
    mock_w.warehouse_type.value = "PRO"

    with patch("tools.WorkspaceClient") as mock_client_cls:
        mock_client_cls.return_value.warehouses.list.return_value = [mock_w]
        result = list_warehouses()

    data = json.loads(result)
    assert len(data) == 1
    assert data[0]["id"] == "abc123"
    assert data[0]["name"] == "My Warehouse"
    assert data[0]["state"] == "RUNNING"


def test_list_warehouses_empty():
    with patch("tools.WorkspaceClient") as mock_client_cls:
        mock_client_cls.return_value.warehouses.list.return_value = []
        result = list_warehouses()
    assert "No warehouses found" in result


# --- execute_tool dispatcher ---

def test_execute_tool_list_warehouses():
    with patch("tools.list_warehouses", return_value="whs") as m:
        assert execute_tool("list_warehouses", {}) == "whs"
    m.assert_called_once_with()


def test_execute_tool_show_catalogs():
    with patch("tools.show_catalogs", return_value="cats") as m:
        assert execute_tool("show_catalogs", {"warehouse_id": WH}) == "cats"
    m.assert_called_once_with(WH)


def test_execute_tool_show_schemas():
    with patch("tools.show_schemas", return_value="schemas") as m:
        execute_tool("show_schemas", {"catalog": "main", "warehouse_id": WH})
    m.assert_called_once_with("main", WH)


def test_execute_tool_show_tables():
    with patch("tools.show_tables", return_value="tables") as m:
        execute_tool("show_tables", {"catalog": "main", "schema": "default", "warehouse_id": WH})
    m.assert_called_once_with("main", "default", WH)


def test_execute_tool_describe_table():
    with patch("tools.describe_table", return_value="cols") as m:
        execute_tool("describe_table", {"catalog": "main", "schema": "default", "table": "users", "warehouse_id": WH})
    m.assert_called_once_with("main", "default", "users", WH)


def test_execute_tool_select_data_default_limit():
    with patch("tools.select_data", return_value="rows") as m:
        execute_tool("select_data", {"catalog": "main", "schema": "default", "table": "users", "warehouse_id": WH})
    m.assert_called_once_with("main", "default", "users", WH, 10)


def test_execute_tool_select_data_custom_limit():
    with patch("tools.select_data", return_value="rows") as m:
        execute_tool("select_data", {"catalog": "main", "schema": "default", "table": "users", "warehouse_id": WH, "limit": 25})
    m.assert_called_once_with("main", "default", "users", WH, 25)


def test_execute_tool_unknown():
    result = execute_tool("drop_everything", {})
    assert "Unknown tool" in result
