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
