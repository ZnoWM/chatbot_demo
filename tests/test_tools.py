import sys
import os
import json
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "chatbot"))

import pytest
from tools import (validate_identifier, validate_limit, execute_tool, list_warehouses,
                   display_table, plot_chart, render_diagram, run_query,
                   TABLE_SENTINEL, CHART_SENTINEL, DIAGRAM_SENTINEL)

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


# --- render_diagram ---

def test_render_diagram_valid():
    code = "erDiagram\n  CUSTOMER ||--o{ ORDER : places"
    result = render_diagram(code, "My ER")
    assert result.startswith(DIAGRAM_SENTINEL)
    payload = json.loads(result[len(DIAGRAM_SENTINEL):])
    assert payload["mermaid_code"] == code
    assert payload["title"] == "My ER"


def test_render_diagram_no_title():
    code = "erDiagram\n  A ||--o{ B : has"
    result = render_diagram(code)
    payload = json.loads(result[len(DIAGRAM_SENTINEL):])
    assert payload["title"] == ""


def test_render_diagram_empty_code():
    result = render_diagram("   ")
    assert "Error" in result


def test_render_diagram_empty_string():
    result = render_diagram("")
    assert "Error" in result


def test_execute_tool_render_diagram():
    with patch("tools.render_diagram", return_value="diag") as m:
        execute_tool("render_diagram", {"mermaid_code": "erDiagram\n  A ||--o{ B : has", "title": "T"})
    m.assert_called_once_with("erDiagram\n  A ||--o{ B : has", "T")


def test_execute_tool_render_diagram_no_title():
    with patch("tools.render_diagram", return_value="diag") as m:
        execute_tool("render_diagram", {"mermaid_code": "erDiagram"})
    m.assert_called_once_with("erDiagram", "")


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
