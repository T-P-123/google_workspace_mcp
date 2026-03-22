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
    _column_to_index,
)

logger = logging.getLogger(__name__)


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
