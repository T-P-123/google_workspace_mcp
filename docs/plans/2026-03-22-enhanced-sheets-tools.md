# Enhanced Sheets Tools Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add 16 missing Sheets tools to the taylorwilsdon fork, making it the most complete Google Workspace MCP server for Sheets operations.

**Architecture:** All new tools follow the existing 3-decorator pattern (`@server.tool()` → `@handle_http_errors()` → `@require_google_service()`). New tools go into a new file `gsheets/sheets_tools_extended.py` to keep changes isolated from upstream and maintain merge-ability. Helper functions go into `gsheets/sheets_helpers.py`. Tool tiers updated in `core/tool_tiers.yaml`.

**Tech Stack:** Python 3.10+, Google Sheets API v4, Google Drive API v3, FastMCP, asyncio

---

## Pre-work: Branch Setup

**Step 1: Create feature branch**

```bash
cd /Users/tomas/claude/Google-mcp/google_workspace_mcp
git checkout -b feat/enhanced-sheets-tools
```

**Step 2: Verify existing tools work**

```bash
python -c "from gsheets.sheets_tools import *; print('OK')"
```

---

## Task 1: Scaffold — New tools file + helpers

**Files:**
- Create: `gsheets/sheets_tools_extended.py`
- Modify: `gsheets/__init__.py`
- Modify: `gsheets/sheets_helpers.py` (add `_resolve_sheet_id` and `_index_to_column_letter`)

**Step 1: Add helper functions to sheets_helpers.py**

Add these at the end of `gsheets/sheets_helpers.py`:

```python
def _index_to_column_letter(index: int) -> str:
    """Convert zero-based column index to A1 column letter(s). 0->A, 25->Z, 26->AA."""
    result = ""
    idx = index
    while True:
        result = chr(idx % 26 + ord("A")) + result
        idx = idx // 26 - 1
        if idx < 0:
            break
    return result


async def _resolve_sheet_id(service, spreadsheet_id: str, sheet_name: str = None) -> int:
    """Resolve numeric sheet ID from sheet name. Returns first sheet ID if name is None."""
    import asyncio
    metadata = await asyncio.to_thread(
        service.spreadsheets()
        .get(
            spreadsheetId=spreadsheet_id,
            fields="sheets.properties(sheetId,title)",
        )
        .execute
    )
    sheets = metadata.get("sheets", [])
    if not sheets:
        raise UserInputError(f"Spreadsheet {spreadsheet_id} has no sheets.")
    if sheet_name is None:
        return sheets[0]["properties"]["sheetId"]
    for sheet in sheets:
        if sheet["properties"]["title"] == sheet_name:
            return sheet["properties"]["sheetId"]
    raise UserInputError(
        f"Sheet '{sheet_name}' not found. Available: {[s['properties']['title'] for s in sheets]}"
    )
```

**Step 2: Create sheets_tools_extended.py scaffold**

Create `gsheets/sheets_tools_extended.py`:

```python
"""
Extended Google Sheets MCP Tools

Additional Sheets tools: charts, batch operations, formatting, validation,
search, sharing, and more. Kept in a separate file for upstream merge-ability.
"""

import logging
import asyncio
import json
from typing import List, Optional

from auth.service_decorator import require_google_service, require_multiple_services
from core.server import server
from core.utils import handle_http_errors, UserInputError
from gsheets.sheets_helpers import (
    _index_to_column_letter,
    _parse_a1_range,
    _parse_hex_color,
    _resolve_sheet_id,
    _split_sheet_and_range,
)

logger = logging.getLogger(__name__)
```

**Step 3: Update gsheets/__init__.py**

Add import of the new module at the end:

```python
from .sheets_tools_extended import *  # noqa: F401, F403
```

**Step 4: Commit**

```bash
git add gsheets/sheets_tools_extended.py gsheets/__init__.py gsheets/sheets_helpers.py
git commit -m "feat: scaffold extended sheets tools module"
```

---

## Task 2: batch_write_values — Write to multiple ranges at once

**Files:**
- Modify: `gsheets/sheets_tools_extended.py`
- Modify: `core/tool_tiers.yaml`

**Step 1: Implement the tool**

Add to `gsheets/sheets_tools_extended.py`:

```python
@server.tool()
@handle_http_errors("batch_write_values", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def batch_write_values(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    data: str,
    value_input_option: str = "USER_ENTERED",
) -> str:
    """
    Write values to multiple ranges in a single API call. Efficient for updating
    several areas of a spreadsheet at once.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        data (str): JSON array of objects with 'range' and 'values' keys.
            Example: [{"range": "Sheet1!A1:B2", "values": [["a","b"],["c","d"]]},
                       {"range": "Sheet1!D1:E2", "values": [["x","y"],["z","w"]]}]
        value_input_option (str): How to interpret input. "USER_ENTERED" (default, parses
            formulas/numbers) or "RAW" (stores as-is).

    Returns:
        str: Summary of updated ranges.
    """
    logger.info(
        f"[batch_write_values] Invoked. Email: '{user_google_email}', Spreadsheet: {spreadsheet_id}"
    )

    try:
        parsed_data = json.loads(data)
    except json.JSONDecodeError as e:
        raise UserInputError(f"Invalid JSON for 'data': {e}")

    if not isinstance(parsed_data, list) or not parsed_data:
        raise UserInputError("'data' must be a non-empty JSON array.")

    for i, item in enumerate(parsed_data):
        if not isinstance(item, dict) or "range" not in item or "values" not in item:
            raise UserInputError(
                f"Item {i} must be an object with 'range' and 'values' keys."
            )

    if value_input_option not in ("USER_ENTERED", "RAW"):
        raise UserInputError("value_input_option must be 'USER_ENTERED' or 'RAW'.")

    result = await asyncio.to_thread(
        service.spreadsheets()
        .values()
        .batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={
                "valueInputOption": value_input_option,
                "data": parsed_data,
            },
        )
        .execute
    )

    total_cells = result.get("totalUpdatedCells", 0)
    total_rows = result.get("totalUpdatedRows", 0)
    total_sheets = result.get("totalUpdatedSheets", 0)
    ranges_count = len(parsed_data)

    return (
        f"Batch write complete for spreadsheet {spreadsheet_id} "
        f"({user_google_email}):\n"
        f"  Ranges updated: {ranges_count}\n"
        f"  Total cells: {total_cells}\n"
        f"  Total rows: {total_rows}\n"
        f"  Total sheets affected: {total_sheets}"
    )
```

**Step 2: Add to tool_tiers.yaml**

In `core/tool_tiers.yaml`, under `sheets.core`, add:

```yaml
    - batch_write_values
```

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add batch_write_values sheets tool"
```

---

## Task 3: get_sheet_formulas — Read raw formulas

**Files:**
- Modify: `gsheets/sheets_tools_extended.py`
- Modify: `core/tool_tiers.yaml`

**Step 1: Implement the tool**

```python
@server.tool()
@handle_http_errors("get_sheet_formulas", is_read_only=True, service_type="sheets")
@require_google_service("sheets", "sheets_read")
async def get_sheet_formulas(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    range_name: str = "A1:Z1000",
) -> str:
    """
    Read raw formulas (not computed values) from a range. Cells without formulas
    show their plain values.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        range_name (str): A1 notation range. Defaults to "A1:Z1000".

    Returns:
        str: Formatted rows showing formulas.
    """
    logger.info(
        f"[get_sheet_formulas] Invoked. Email: '{user_google_email}', "
        f"Spreadsheet: {spreadsheet_id}, Range: {range_name}"
    )

    result = await asyncio.to_thread(
        service.spreadsheets()
        .values()
        .get(
            spreadsheetId=spreadsheet_id,
            range=range_name,
            valueRenderOption="FORMULA",
        )
        .execute
    )

    values = result.get("values", [])
    if not values:
        return f"No data found in range '{range_name}' for {user_google_email}."

    formatted_rows = []
    for i, row in enumerate(values, 1):
        formatted_rows.append(f"Row {i:2d}: {row}")

    return (
        f"Formulas from range '{range_name}' in spreadsheet {spreadsheet_id} "
        f"({user_google_email}):\n"
        + "\n".join(formatted_rows[:50])
        + (f"\n... and {len(values) - 50} more rows" if len(values) > 50 else "")
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.core**

```yaml
    - get_sheet_formulas
```

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add get_sheet_formulas sheets tool"
```

---

## Task 4: find_in_spreadsheet — Search cells by text

**Files:**
- Modify: `gsheets/sheets_tools_extended.py`
- Modify: `core/tool_tiers.yaml`

**Step 1: Implement the tool**

```python
@server.tool()
@handle_http_errors("find_in_spreadsheet", is_read_only=True, service_type="sheets")
@require_google_service("sheets", "sheets_read")
async def find_in_spreadsheet(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    query: str,
    sheet_name: Optional[str] = None,
    case_sensitive: bool = False,
    max_results: int = 50,
) -> str:
    """
    Search for text across all cells in a spreadsheet. Returns matching cell
    references and values.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        query (str): Text to search for. Required.
        sheet_name (str): Limit search to a specific sheet. Optional.
        case_sensitive (bool): Whether to match case. Defaults to False.
        max_results (int): Maximum matches to return. Defaults to 50.

    Returns:
        str: List of matching cells with sheet, cell reference, and value.
    """
    logger.info(
        f"[find_in_spreadsheet] Invoked. Email: '{user_google_email}', "
        f"Spreadsheet: {spreadsheet_id}, Query: '{query}'"
    )

    if not query:
        raise UserInputError("'query' is required.")

    # Get sheet names
    metadata = await asyncio.to_thread(
        service.spreadsheets()
        .get(
            spreadsheetId=spreadsheet_id,
            fields="sheets.properties.title",
        )
        .execute
    )

    sheets = [s["properties"]["title"] for s in metadata.get("sheets", [])]
    if sheet_name:
        if sheet_name not in sheets:
            raise UserInputError(
                f"Sheet '{sheet_name}' not found. Available: {sheets}"
            )
        sheets = [sheet_name]

    search_query = query if case_sensitive else query.lower()
    results = []

    for sname in sheets:
        if len(results) >= max_results:
            break

        response = await asyncio.to_thread(
            service.spreadsheets()
            .values()
            .get(spreadsheetId=spreadsheet_id, range=sname)
            .execute
        )

        values = response.get("values", [])
        for row_idx, row in enumerate(values):
            for col_idx, cell_value in enumerate(row):
                if len(results) >= max_results:
                    break
                cell_str = str(cell_value)
                compare = cell_str if case_sensitive else cell_str.lower()
                if search_query in compare:
                    col_letter = _index_to_column_letter(col_idx)
                    cell_ref = f"{col_letter}{row_idx + 1}"
                    results.append(
                        f"  {sname}!{cell_ref}: {cell_str}"
                    )

    if not results:
        return (
            f"No matches for '{query}' in spreadsheet {spreadsheet_id} "
            f"({user_google_email})."
        )

    return (
        f"Found {len(results)} match(es) for '{query}' in spreadsheet "
        f"{spreadsheet_id} ({user_google_email}):\n"
        + "\n".join(results)
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

```yaml
    - find_in_spreadsheet
```

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add find_in_spreadsheet sheets tool"
```

---

## Task 5: read_cell_format — Read formatting metadata

**Files:**
- Modify: `gsheets/sheets_tools_extended.py`
- Modify: `core/tool_tiers.yaml`

**Step 1: Implement the tool**

```python
@server.tool()
@handle_http_errors("read_cell_format", is_read_only=True, service_type="sheets")
@require_google_service("sheets", "sheets_read")
async def read_cell_format(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    range_name: str,
) -> str:
    """
    Read cell formatting metadata (bold, italic, colors, fonts, borders,
    alignment, number format) for a range.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        range_name (str): A1 notation range to inspect. Required.

    Returns:
        str: Formatted description of cell styles.
    """
    logger.info(
        f"[read_cell_format] Invoked. Email: '{user_google_email}', "
        f"Spreadsheet: {spreadsheet_id}, Range: {range_name}"
    )

    response = await asyncio.to_thread(
        service.spreadsheets()
        .get(
            spreadsheetId=spreadsheet_id,
            ranges=[range_name],
            includeGridData=True,
            fields="sheets.data(startRow,startColumn,rowData.values.userEnteredFormat)",
        )
        .execute
    )

    sheets_data = response.get("sheets", [])
    if not sheets_data or not sheets_data[0].get("data"):
        return f"No formatting data found for range '{range_name}'."

    grid_data = sheets_data[0]["data"][0]
    start_row = grid_data.get("startRow", 0)
    start_col = grid_data.get("startColumn", 0)
    rows = grid_data.get("rowData", [])

    def _rgba_to_hex(color_dict):
        if not color_dict:
            return None
        r = int(color_dict.get("red", 0) * 255)
        g = int(color_dict.get("green", 0) * 255)
        b = int(color_dict.get("blue", 0) * 255)
        return f"#{r:02x}{g:02x}{b:02x}"

    cell_formats = []
    for r_idx, row in enumerate(rows):
        for c_idx, cell in enumerate(row.get("values", [])):
            fmt = cell.get("userEnteredFormat")
            if not fmt:
                continue
            col_letter = _index_to_column_letter(start_col + c_idx)
            cell_ref = f"{col_letter}{start_row + r_idx + 1}"

            parts = []
            tf = fmt.get("textFormat", {})
            if tf.get("bold"):
                parts.append("bold")
            if tf.get("italic"):
                parts.append("italic")
            if tf.get("strikethrough"):
                parts.append("strikethrough")
            if tf.get("underline"):
                parts.append("underline")
            if tf.get("fontSize"):
                parts.append(f"fontSize={tf['fontSize']}")
            if tf.get("fontFamily"):
                parts.append(f"font={tf['fontFamily']}")
            fg = _rgba_to_hex(tf.get("foregroundColorStyle", {}).get("rgbColor") or tf.get("foregroundColor"))
            if fg:
                parts.append(f"textColor={fg}")

            bg = _rgba_to_hex(fmt.get("backgroundColorStyle", {}).get("rgbColor") or fmt.get("backgroundColor"))
            if bg and bg != "#ffffff":
                parts.append(f"bgColor={bg}")

            ha = fmt.get("horizontalAlignment")
            if ha:
                parts.append(f"align={ha}")

            nf = fmt.get("numberFormat")
            if nf:
                parts.append(f"numberFormat={nf.get('type', '')}({nf.get('pattern', '')})")

            if parts:
                cell_formats.append(f"  {cell_ref}: {', '.join(parts)}")

    if not cell_formats:
        return f"No custom formatting in range '{range_name}' ({user_google_email})."

    return (
        f"Cell formatting for range '{range_name}' in spreadsheet "
        f"{spreadsheet_id} ({user_google_email}):\n"
        + "\n".join(cell_formats)
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

```yaml
    - read_cell_format
```

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add read_cell_format sheets tool"
```

---

## Task 6: insert_chart — Create charts

**Files:**
- Modify: `gsheets/sheets_tools_extended.py`
- Modify: `core/tool_tiers.yaml`

**Step 1: Implement the tool**

```python
@server.tool()
@handle_http_errors("insert_chart", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def insert_chart(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    sheet_name: str,
    chart_type: str,
    data_range: str,
    title: Optional[str] = None,
    x_axis_label: Optional[str] = None,
    y_axis_label: Optional[str] = None,
    stacked_type: str = "NOT_STACKED",
    header_row: bool = True,
    anchor_row: int = 0,
    anchor_column: int = 0,
    width_pixels: int = 600,
    height_pixels: int = 400,
) -> str:
    """
    Create a chart in a spreadsheet. Supports 8 chart types.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        sheet_name (str): Name of the sheet containing the data. Required.
        chart_type (str): Chart type: COLUMN, BAR, LINE, AREA, SCATTER, PIE, COMBO, HISTOGRAM. Required.
        data_range (str): A1 notation of data range (e.g. "A1:C10"). Required.
        title (str): Chart title. Optional.
        x_axis_label (str): X-axis label. Optional.
        y_axis_label (str): Y-axis label. Optional.
        stacked_type (str): NOT_STACKED, STACKED, or PERCENT_STACKED. Defaults to NOT_STACKED.
        header_row (bool): Whether first row contains headers. Defaults to True.
        anchor_row (int): Row index (0-based) for chart placement. Defaults to 0.
        anchor_column (int): Column index (0-based) for chart placement. Defaults to 0.
        width_pixels (int): Chart width in pixels. Defaults to 600.
        height_pixels (int): Chart height in pixels. Defaults to 400.

    Returns:
        str: Confirmation with chart ID.
    """
    logger.info(
        f"[insert_chart] Invoked. Email: '{user_google_email}', "
        f"Spreadsheet: {spreadsheet_id}, Type: {chart_type}"
    )

    valid_types = {"COLUMN", "BAR", "LINE", "AREA", "SCATTER", "PIE", "COMBO", "HISTOGRAM"}
    if chart_type.upper() not in valid_types:
        raise UserInputError(f"Invalid chart_type '{chart_type}'. Must be one of: {', '.join(sorted(valid_types))}")

    chart_type = chart_type.upper()
    sheet_id = await _resolve_sheet_id(service, spreadsheet_id, sheet_name)

    # Parse data range to get grid coordinates
    _, a1_part = _split_sheet_and_range(data_range) if "!" in data_range else (None, data_range)
    metadata = await asyncio.to_thread(
        service.spreadsheets()
        .get(spreadsheetId=spreadsheet_id, fields="sheets.properties(sheetId,title)")
        .execute
    )
    sheets_list = metadata.get("sheets", [])
    grid_range = _parse_a1_range(
        f"{sheet_name}!{a1_part}" if "!" not in data_range else data_range,
        sheets_list,
    )

    start_row = grid_range.get("startRowIndex", 0)
    end_row = grid_range.get("endRowIndex", 100)
    start_col = grid_range.get("startColumnIndex", 0)
    end_col = grid_range.get("endColumnIndex", 10)
    num_data_cols = end_col - start_col - 1  # first col = labels/domain

    position = {
        "overlayPosition": {
            "anchorCell": {
                "sheetId": sheet_id,
                "rowIndex": anchor_row,
                "columnIndex": anchor_column,
            },
            "widthPixels": width_pixels,
            "heightPixels": height_pixels,
        }
    }

    if chart_type == "PIE":
        spec = {
            "title": title or "",
            "pieChart": {
                "legendPosition": "LABELED_LEGEND",
                "domain": {
                    "sourceRange": {
                        "sources": [{
                            "sheetId": sheet_id,
                            "startRowIndex": start_row,
                            "endRowIndex": end_row,
                            "startColumnIndex": start_col,
                            "endColumnIndex": start_col + 1,
                        }]
                    }
                },
                "series": {
                    "sourceRange": {
                        "sources": [{
                            "sheetId": sheet_id,
                            "startRowIndex": start_row,
                            "endRowIndex": end_row,
                            "startColumnIndex": start_col + 1,
                            "endColumnIndex": start_col + 2,
                        }]
                    }
                },
            },
        }
    else:
        series = []
        for i in range(max(1, num_data_cols)):
            series.append({
                "series": {
                    "sourceRange": {
                        "sources": [{
                            "sheetId": sheet_id,
                            "startRowIndex": start_row,
                            "endRowIndex": end_row,
                            "startColumnIndex": start_col + 1 + i,
                            "endColumnIndex": start_col + 2 + i,
                        }]
                    }
                },
                "targetAxis": "LEFT_AXIS",
            })

        spec = {
            "title": title or "",
            "basicChart": {
                "chartType": chart_type,
                "stackedType": stacked_type,
                "legendPosition": "BOTTOM_LEGEND",
                "axis": [
                    {"position": "BOTTOM_AXIS", "title": x_axis_label or ""},
                    {"position": "LEFT_AXIS", "title": y_axis_label or ""},
                ],
                "domains": [{
                    "domain": {
                        "sourceRange": {
                            "sources": [{
                                "sheetId": sheet_id,
                                "startRowIndex": start_row,
                                "endRowIndex": end_row,
                                "startColumnIndex": start_col,
                                "endColumnIndex": start_col + 1,
                            }]
                        }
                    }
                }],
                "series": series,
                "headerCount": 1 if header_row else 0,
            },
        }

    request = {"addChart": {"chart": {"spec": spec, "position": position}}}

    result = await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": [request]})
        .execute
    )

    chart_id = result["replies"][0]["addChart"]["chart"]["chartId"]

    return (
        f"Chart created in spreadsheet {spreadsheet_id} ({user_google_email}):\n"
        f"  Type: {chart_type}\n"
        f"  Title: {title or '(none)'}\n"
        f"  Chart ID: {chart_id}\n"
        f"  Data range: {data_range}"
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

```yaml
    - insert_chart
```

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add insert_chart sheets tool"
```

---

## Task 7: delete_chart

**Files:**
- Modify: `gsheets/sheets_tools_extended.py`
- Modify: `core/tool_tiers.yaml`

**Step 1: Implement**

```python
@server.tool()
@handle_http_errors("delete_chart", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def delete_chart(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    chart_id: int,
) -> str:
    """
    Delete a chart from a spreadsheet by its chart ID.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        chart_id (int): The ID of the chart to delete. Required.

    Returns:
        str: Confirmation message.
    """
    logger.info(
        f"[delete_chart] Invoked. Email: '{user_google_email}', "
        f"Spreadsheet: {spreadsheet_id}, Chart: {chart_id}"
    )

    await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": [{"deleteEmbeddedObject": {"objectId": chart_id}}]},
        )
        .execute
    )

    return (
        f"Chart {chart_id} deleted from spreadsheet {spreadsheet_id} "
        f"({user_google_email})."
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

```yaml
    - delete_chart
```

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add delete_chart sheets tool"
```

---

## Task 8: freeze_rows_columns

**Step 1: Implement**

```python
@server.tool()
@handle_http_errors("freeze_rows_columns", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def freeze_rows_columns(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    sheet_name: Optional[str] = None,
    frozen_rows: Optional[int] = None,
    frozen_columns: Optional[int] = None,
) -> str:
    """
    Freeze (pin) rows and/or columns so they stay visible when scrolling.
    Set to 0 to unfreeze.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        sheet_name (str): Name of the sheet. Defaults to first sheet.
        frozen_rows (int): Number of rows to freeze. 0 to unfreeze. Optional.
        frozen_columns (int): Number of columns to freeze. 0 to unfreeze. Optional.

    Returns:
        str: Confirmation message.
    """
    logger.info(f"[freeze_rows_columns] Invoked. Email: '{user_google_email}'")

    if frozen_rows is None and frozen_columns is None:
        raise UserInputError("At least one of 'frozen_rows' or 'frozen_columns' is required.")

    sheet_id = await _resolve_sheet_id(service, spreadsheet_id, sheet_name)

    grid_properties = {}
    fields = []
    if frozen_rows is not None:
        grid_properties["frozenRowCount"] = frozen_rows
        fields.append("gridProperties.frozenRowCount")
    if frozen_columns is not None:
        grid_properties["frozenColumnCount"] = frozen_columns
        fields.append("gridProperties.frozenColumnCount")

    request = {
        "updateSheetProperties": {
            "properties": {
                "sheetId": sheet_id,
                "gridProperties": grid_properties,
            },
            "fields": ",".join(fields),
        }
    }

    await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": [request]})
        .execute
    )

    parts = []
    if frozen_rows is not None:
        parts.append(f"{frozen_rows} row(s)")
    if frozen_columns is not None:
        parts.append(f"{frozen_columns} column(s)")

    return (
        f"Frozen {' and '.join(parts)} in spreadsheet {spreadsheet_id} "
        f"({user_google_email})."
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add freeze_rows_columns sheets tool"
```

---

## Task 9: auto_resize_columns

**Step 1: Implement**

```python
@server.tool()
@handle_http_errors("auto_resize_columns", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def auto_resize_columns(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    sheet_name: Optional[str] = None,
    start_column: Optional[str] = None,
    end_column: Optional[str] = None,
) -> str:
    """
    Auto-resize columns to fit their content.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        sheet_name (str): Name of the sheet. Defaults to first sheet.
        start_column (str): Start column letter (e.g. "A"). Defaults to first column.
        end_column (str): End column letter (e.g. "Z"). Defaults to last column.

    Returns:
        str: Confirmation message.
    """
    logger.info(f"[auto_resize_columns] Invoked. Email: '{user_google_email}'")

    sheet_id = await _resolve_sheet_id(service, spreadsheet_id, sheet_name)

    from gsheets.sheets_helpers import _column_to_index

    dimension_range = {"sheetId": sheet_id, "dimension": "COLUMNS"}
    if start_column:
        dimension_range["startIndex"] = _column_to_index(start_column)
    if end_column:
        idx = _column_to_index(end_column)
        dimension_range["endIndex"] = idx + 1 if idx is not None else None

    request = {"autoResizeDimensions": {"dimensions": dimension_range}}

    await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": [request]})
        .execute
    )

    col_desc = f"{start_column or 'A'} to {end_column or 'end'}"
    return (
        f"Auto-resized columns {col_desc} in spreadsheet {spreadsheet_id} "
        f"({user_google_email})."
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add auto_resize_columns sheets tool"
```

---

## Task 10: set_column_widths

**Step 1: Implement**

```python
@server.tool()
@handle_http_errors("set_column_widths", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def set_column_widths(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    column_widths: str,
    sheet_name: Optional[str] = None,
) -> str:
    """
    Set specific pixel widths for columns.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        column_widths (str): JSON array of {"column": "A", "width": 150} objects. Required.
        sheet_name (str): Name of the sheet. Defaults to first sheet.

    Returns:
        str: Confirmation message.
    """
    logger.info(f"[set_column_widths] Invoked. Email: '{user_google_email}'")

    try:
        parsed = json.loads(column_widths)
    except json.JSONDecodeError as e:
        raise UserInputError(f"Invalid JSON for 'column_widths': {e}")

    if not isinstance(parsed, list) or not parsed:
        raise UserInputError("'column_widths' must be a non-empty JSON array.")

    from gsheets.sheets_helpers import _column_to_index
    sheet_id = await _resolve_sheet_id(service, spreadsheet_id, sheet_name)

    requests = []
    for item in parsed:
        col = item.get("column")
        width = item.get("width")
        if not col or width is None:
            raise UserInputError(f"Each item needs 'column' and 'width'. Got: {item}")
        col_idx = _column_to_index(col)
        if col_idx is None:
            raise UserInputError(f"Invalid column letter: '{col}'")
        requests.append({
            "updateDimensionProperties": {
                "range": {
                    "sheetId": sheet_id,
                    "dimension": "COLUMNS",
                    "startIndex": col_idx,
                    "endIndex": col_idx + 1,
                },
                "properties": {"pixelSize": width},
                "fields": "pixelSize",
            }
        })

    await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": requests})
        .execute
    )

    return (
        f"Set widths for {len(requests)} column(s) in spreadsheet {spreadsheet_id} "
        f"({user_google_email})."
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add set_column_widths sheets tool"
```

---

## Task 11: set_dropdown_validation

**Step 1: Implement**

```python
@server.tool()
@handle_http_errors("set_dropdown_validation", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def set_dropdown_validation(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    range_name: str,
    values: Optional[str] = None,
    strict: bool = True,
    input_message: Optional[str] = None,
) -> str:
    """
    Add or remove a dropdown validation on a range. Omit 'values' to clear.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        range_name (str): A1 notation range (e.g. "Sheet1!B2:B100"). Required.
        values (str): JSON array of allowed dropdown values (e.g. '["Yes","No","Maybe"]').
            Omit or null to remove the dropdown. Optional.
        strict (bool): If True, reject values not in the list. Defaults to True.
        input_message (str): Help text shown when cell is selected. Optional.

    Returns:
        str: Confirmation message.
    """
    logger.info(f"[set_dropdown_validation] Invoked. Email: '{user_google_email}'")

    metadata = await asyncio.to_thread(
        service.spreadsheets()
        .get(spreadsheetId=spreadsheet_id, fields="sheets.properties(sheetId,title)")
        .execute
    )
    sheets_list = metadata.get("sheets", [])
    grid_range = _parse_a1_range(range_name, sheets_list)

    rule = None
    if values:
        try:
            parsed_values = json.loads(values)
        except json.JSONDecodeError as e:
            raise UserInputError(f"Invalid JSON for 'values': {e}")
        if not isinstance(parsed_values, list):
            raise UserInputError("'values' must be a JSON array of strings.")

        rule = {
            "condition": {
                "type": "ONE_OF_LIST",
                "values": [{"userEnteredValue": str(v)} for v in parsed_values],
            },
            "showCustomUi": True,
            "strict": strict,
        }
        if input_message:
            rule["inputMessage"] = input_message

    request = {"setDataValidation": {"range": grid_range, "rule": rule}}

    await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": [request]})
        .execute
    )

    action = "Set" if values else "Cleared"
    return (
        f"{action} dropdown validation on range '{range_name}' in spreadsheet "
        f"{spreadsheet_id} ({user_google_email})."
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add set_dropdown_validation sheets tool"
```

---

## Task 12: copy_formatting

**Step 1: Implement**

```python
@server.tool()
@handle_http_errors("copy_formatting", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def copy_formatting(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    source_range: str,
    destination_range: str,
) -> str:
    """
    Copy only formatting (not values) from one range to another.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        source_range (str): Source A1 notation (e.g. "Sheet1!A1:C3"). Required.
        destination_range (str): Destination A1 notation. Required.

    Returns:
        str: Confirmation message.
    """
    logger.info(f"[copy_formatting] Invoked. Email: '{user_google_email}'")

    metadata = await asyncio.to_thread(
        service.spreadsheets()
        .get(spreadsheetId=spreadsheet_id, fields="sheets.properties(sheetId,title)")
        .execute
    )
    sheets_list = metadata.get("sheets", [])
    source_grid = _parse_a1_range(source_range, sheets_list)
    dest_grid = _parse_a1_range(destination_range, sheets_list)

    request = {
        "copyPaste": {
            "source": source_grid,
            "destination": dest_grid,
            "pasteType": "PASTE_FORMAT",
        }
    }

    await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": [request]})
        .execute
    )

    return (
        f"Copied formatting from '{source_range}' to '{destination_range}' "
        f"in spreadsheet {spreadsheet_id} ({user_google_email})."
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add copy_formatting sheets tool"
```

---

## Task 13: duplicate_sheet

**Step 1: Implement**

```python
@server.tool()
@handle_http_errors("duplicate_sheet", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def duplicate_sheet(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    sheet_name: str,
    new_name: Optional[str] = None,
) -> str:
    """
    Duplicate a sheet within the same spreadsheet, including values, formulas,
    formatting, and validation rules.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        sheet_name (str): Name of the sheet to duplicate. Required.
        new_name (str): Name for the copy. Auto-generated if omitted.

    Returns:
        str: Confirmation with new sheet name and ID.
    """
    logger.info(f"[duplicate_sheet] Invoked. Email: '{user_google_email}'")

    sheet_id = await _resolve_sheet_id(service, spreadsheet_id, sheet_name)

    request = {"duplicateSheet": {"sourceSheetId": sheet_id}}
    if new_name:
        request["duplicateSheet"]["newSheetName"] = new_name

    result = await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": [request]})
        .execute
    )

    props = result["replies"][0]["duplicateSheet"]["properties"]
    return (
        f"Duplicated sheet '{sheet_name}' in spreadsheet {spreadsheet_id} "
        f"({user_google_email}):\n"
        f"  New name: {props['title']}\n"
        f"  New sheet ID: {props['sheetId']}"
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add duplicate_sheet sheets tool"
```

---

## Task 14: share_spreadsheet

**Step 1: Implement**

```python
@server.tool()
@handle_http_errors("share_spreadsheet", is_read_only=False, service_type="sheets")
@require_multiple_services([
    {"service_type": "drive", "scopes": "drive_file", "param_name": "drive_service"},
])
async def share_spreadsheet(
    drive_service,
    user_google_email: str,
    spreadsheet_id: str,
    recipients: str,
    send_notification: bool = True,
) -> str:
    """
    Share a spreadsheet with one or more users.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        recipients (str): JSON array of {"email": "user@example.com", "role": "reader|commenter|writer"}.
            Required.
        send_notification (bool): Whether to send email notification. Defaults to True.

    Returns:
        str: Summary of shared permissions.
    """
    logger.info(f"[share_spreadsheet] Invoked. Email: '{user_google_email}'")

    try:
        parsed = json.loads(recipients)
    except json.JSONDecodeError as e:
        raise UserInputError(f"Invalid JSON for 'recipients': {e}")

    if not isinstance(parsed, list) or not parsed:
        raise UserInputError("'recipients' must be a non-empty JSON array.")

    valid_roles = {"reader", "commenter", "writer"}
    results = []
    for item in parsed:
        email = item.get("email")
        role = item.get("role", "reader")
        if not email:
            raise UserInputError(f"Each recipient needs 'email'. Got: {item}")
        if role not in valid_roles:
            raise UserInputError(f"Invalid role '{role}'. Must be: {', '.join(valid_roles)}")

        await asyncio.to_thread(
            drive_service.permissions()
            .create(
                fileId=spreadsheet_id,
                body={"type": "user", "role": role, "emailAddress": email},
                sendNotificationEmail=send_notification,
                fields="id",
            )
            .execute
        )
        results.append(f"  {email}: {role}")

    return (
        f"Shared spreadsheet {spreadsheet_id} ({user_google_email}):\n"
        + "\n".join(results)
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.extended**

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add share_spreadsheet sheets tool"
```

---

## Task 15: group_rows + ungroup_rows

**Step 1: Implement both**

```python
@server.tool()
@handle_http_errors("group_rows", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def group_rows(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    groups: str,
    sheet_name: Optional[str] = None,
) -> str:
    """
    Create collapsible row groups (like outlining/grouping in Sheets UI).

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        groups (str): JSON array of {"start_row": 2, "end_row": 5} objects (1-based inclusive). Required.
        sheet_name (str): Name of the sheet. Defaults to first sheet.

    Returns:
        str: Confirmation message.
    """
    logger.info(f"[group_rows] Invoked. Email: '{user_google_email}'")

    try:
        parsed = json.loads(groups)
    except json.JSONDecodeError as e:
        raise UserInputError(f"Invalid JSON for 'groups': {e}")

    if not isinstance(parsed, list) or not parsed:
        raise UserInputError("'groups' must be a non-empty JSON array.")

    sheet_id = await _resolve_sheet_id(service, spreadsheet_id, sheet_name)

    requests = []
    for g in parsed:
        start = g.get("start_row")
        end = g.get("end_row")
        if start is None or end is None:
            raise UserInputError(f"Each group needs 'start_row' and 'end_row'. Got: {g}")
        requests.append({
            "addDimensionGroup": {
                "range": {
                    "sheetId": sheet_id,
                    "dimension": "ROWS",
                    "startIndex": start - 1,
                    "endIndex": end,
                }
            }
        })

    await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": requests})
        .execute
    )

    return (
        f"Created {len(requests)} row group(s) in spreadsheet {spreadsheet_id} "
        f"({user_google_email})."
    )


@server.tool()
@handle_http_errors("ungroup_rows", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def ungroup_rows(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    start_row: int = 1,
    end_row: int = 500,
    sheet_name: Optional[str] = None,
) -> str:
    """
    Remove row grouping from a range. Removes one nesting level per call.

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        start_row (int): Start row (1-based). Defaults to 1.
        end_row (int): End row (1-based). Defaults to 500.
        sheet_name (str): Name of the sheet. Defaults to first sheet.

    Returns:
        str: Confirmation message.
    """
    logger.info(f"[ungroup_rows] Invoked. Email: '{user_google_email}'")

    sheet_id = await _resolve_sheet_id(service, spreadsheet_id, sheet_name)

    request = {
        "deleteDimensionGroup": {
            "range": {
                "sheetId": sheet_id,
                "dimension": "ROWS",
                "startIndex": start_row - 1,
                "endIndex": end_row,
            }
        }
    }

    removed = 0
    while True:
        try:
            await asyncio.to_thread(
                service.spreadsheets()
                .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": [request]})
                .execute
            )
            removed += 1
        except Exception:
            break

    return (
        f"Removed {removed} grouping level(s) from rows {start_row}-{end_row} "
        f"in spreadsheet {spreadsheet_id} ({user_google_email})."
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.complete**

```yaml
    - group_rows
    - ungroup_rows
```

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add group_rows and ungroup_rows sheets tools"
```

---

## Task 16: raw_batch_update — Pass-through to full Sheets API

**Step 1: Implement**

```python
@server.tool()
@handle_http_errors("raw_batch_update", is_read_only=False, service_type="sheets")
@require_google_service("sheets", "sheets_write")
async def raw_batch_update(
    service,
    user_google_email: str,
    spreadsheet_id: str,
    requests: str,
) -> str:
    """
    Execute raw Google Sheets batchUpdate requests. This gives direct access to the
    full Sheets API for any operation not covered by other tools (merge cells,
    pivot tables, data validation, advanced formatting, etc.).

    See: https://developers.google.com/sheets/api/reference/rest/v4/spreadsheets/request

    Args:
        user_google_email (str): The user's Google email address. Required.
        spreadsheet_id (str): The ID of the spreadsheet. Required.
        requests (str): JSON array of Sheets API request objects. Required.
            Example: [{"mergeCells": {"range": {"sheetId": 0, "startRowIndex": 0,
            "endRowIndex": 2, "startColumnIndex": 0, "endColumnIndex": 3},
            "mergeType": "MERGE_ALL"}}]

    Returns:
        str: JSON response from the API.
    """
    logger.info(f"[raw_batch_update] Invoked. Email: '{user_google_email}'")

    try:
        parsed = json.loads(requests)
    except json.JSONDecodeError as e:
        raise UserInputError(f"Invalid JSON for 'requests': {e}")

    if not isinstance(parsed, list) or not parsed:
        raise UserInputError("'requests' must be a non-empty JSON array.")

    result = await asyncio.to_thread(
        service.spreadsheets()
        .batchUpdate(spreadsheetId=spreadsheet_id, body={"requests": parsed})
        .execute
    )

    replies = result.get("replies", [])
    return (
        f"Executed {len(parsed)} request(s) on spreadsheet {spreadsheet_id} "
        f"({user_google_email}).\n"
        f"Replies: {json.dumps(replies, indent=2, default=str)}"
    )
```

**Step 2: Add to tool_tiers.yaml under sheets.complete**

```yaml
    - raw_batch_update
```

**Step 3: Commit**

```bash
git add gsheets/sheets_tools_extended.py core/tool_tiers.yaml
git commit -m "feat: add raw_batch_update sheets tool"
```

---

## Task 17: Final — Update __init__.py exports + verify imports

**Step 1: Update gsheets/__init__.py**

Ensure `__init__.py` exports all new tools:

```python
"""
Google Sheets MCP Integration

This module provides MCP tools for interacting with Google Sheets API.
"""

from .sheets_tools import (
    list_spreadsheets,
    get_spreadsheet_info,
    read_sheet_values,
    modify_sheet_values,
    create_spreadsheet,
    create_sheet,
)

from .sheets_tools_extended import (
    batch_write_values,
    get_sheet_formulas,
    find_in_spreadsheet,
    read_cell_format,
    insert_chart,
    delete_chart,
    freeze_rows_columns,
    auto_resize_columns,
    set_column_widths,
    set_dropdown_validation,
    copy_formatting,
    duplicate_sheet,
    share_spreadsheet,
    group_rows,
    ungroup_rows,
    raw_batch_update,
)

__all__ = [
    "list_spreadsheets",
    "get_spreadsheet_info",
    "read_sheet_values",
    "modify_sheet_values",
    "create_spreadsheet",
    "create_sheet",
    "batch_write_values",
    "get_sheet_formulas",
    "find_in_spreadsheet",
    "read_cell_format",
    "insert_chart",
    "delete_chart",
    "freeze_rows_columns",
    "auto_resize_columns",
    "set_column_widths",
    "set_dropdown_validation",
    "copy_formatting",
    "duplicate_sheet",
    "share_spreadsheet",
    "group_rows",
    "ungroup_rows",
    "raw_batch_update",
]
```

**Step 2: Verify complete tool_tiers.yaml sheets section**

Final state should be:

```yaml
sheets:
  core:
    - create_spreadsheet
    - read_sheet_values
    - modify_sheet_values
    - batch_write_values
    - get_sheet_formulas
  extended:
    - list_spreadsheets
    - get_spreadsheet_info
    - format_sheet_range
    - find_in_spreadsheet
    - read_cell_format
    - insert_chart
    - delete_chart
    - freeze_rows_columns
    - auto_resize_columns
    - set_column_widths
    - set_dropdown_validation
    - copy_formatting
    - duplicate_sheet
    - share_spreadsheet
  complete:
    - create_sheet
    - list_spreadsheet_comments
    - manage_spreadsheet_comment
    - manage_conditional_formatting
    - group_rows
    - ungroup_rows
    - raw_batch_update
```

**Step 3: Verify import works**

```bash
cd /Users/tomas/claude/Google-mcp/google_workspace_mcp
python -c "from gsheets import *; print('All tools imported OK')"
```

**Step 4: Commit**

```bash
git add gsheets/__init__.py core/tool_tiers.yaml
git commit -m "feat: finalize extended sheets tools exports and tiers"
```

---

## Summary

| Task | Tool(s) | Tier | API Method |
|------|---------|------|------------|
| 1 | Scaffold | — | — |
| 2 | batch_write_values | core | values().batchUpdate() |
| 3 | get_sheet_formulas | core | values().get(FORMULA) |
| 4 | find_in_spreadsheet | extended | values().get() + client search |
| 5 | read_cell_format | extended | spreadsheets().get(includeGridData) |
| 6 | insert_chart | extended | batchUpdate(addChart) |
| 7 | delete_chart | extended | batchUpdate(deleteEmbeddedObject) |
| 8 | freeze_rows_columns | extended | batchUpdate(updateSheetProperties) |
| 9 | auto_resize_columns | extended | batchUpdate(autoResizeDimensions) |
| 10 | set_column_widths | extended | batchUpdate(updateDimensionProperties) |
| 11 | set_dropdown_validation | extended | batchUpdate(setDataValidation) |
| 12 | copy_formatting | extended | batchUpdate(copyPaste) |
| 13 | duplicate_sheet | extended | batchUpdate(duplicateSheet) |
| 14 | share_spreadsheet | extended | Drive permissions().create() |
| 15 | group_rows + ungroup_rows | complete | batchUpdate(add/deleteDimensionGroup) |
| 16 | raw_batch_update | complete | batchUpdate() pass-through |
| 17 | Final exports + verify | — | — |

**Total: 16 new tools, 17 tasks, ~600 lines of new code.**
