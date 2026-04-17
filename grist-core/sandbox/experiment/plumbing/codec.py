"""
Decode marshal-encoded table data from the Grist server.

The server sends table data as marshal bytes (from SQLite's allMarshal).
This module converts them to plain Python dicts with parallel arrays.
"""
import marshal


def decode_table_data(table_data_repr):
    """Decode a table data blob into {colId: [values]}.

    Handles three cases:
      - None → empty table
      - dict → already decoded (empty doc sends plain dicts)
      - bytes → marshal-encoded blob from SQLite
    """
    if table_data_repr is None:
        return {"id": []}
    if isinstance(table_data_repr, dict):
        return table_data_repr
    if isinstance(table_data_repr, bytes):
        parsed = marshal.loads(table_data_repr)
        result = {}
        for key, value in parsed.items():
            col_name = key.decode("utf8") if isinstance(key, bytes) else key
            if isinstance(value, list):
                result[col_name] = [_decode_cell(v) for v in value]
            else:
                result[col_name] = value
        return result
    return table_data_repr


def _decode_cell(value):
    """Decode a single cell value from marshal format."""
    if isinstance(value, bytes):
        try:
            decoded = marshal.loads(value)
            return _decode_object(decoded)
        except Exception:
            return value.decode("utf8", errors="replace")
    return value


def _decode_object(value):
    """Decode Grist's internal object encoding (marshal nested tuples)."""
    if not isinstance(value, (list, tuple)):
        return value
    if len(value) == 0:
        return value
    code = value[0]
    args = value[1:]
    if code == 'L':
        return [_decode_object(item) for item in args]
    return value
