import csv
from dictdiffer import diff
import json
import hashlib
import itertools
from contextlib import contextmanager


class RepeatedKeyError(ValueError):
    "Two rows have the same value in the key column"


def load_csv(fp, key=None, dialect=None):
    if dialect is None and fp.seekable():
        # Peek at first 1MB to sniff the delimiter and other dialect details
        peek = _strip_bom(fp.read(1024**2))
        fp.seek(0)
        try:
            dialect = csv.Sniffer().sniff(peek, delimiters=",\t;")
        except csv.Error:
            # Oh well, we tried. Fallback to the default.
            pass
    fp = iter(fp)
    first = [_strip_bom(line) for line in itertools.islice(fp, 1)]
    fp = csv.reader(itertools.chain(first, fp), dialect=(dialect or "excel"))
    # csv.reader returns [] for a blank line
    lines = (line for line in fp if line)
    with _allow_long_cells():
        headings = next(lines, [])
        rows = [_make_row(headings, line) for line in lines]
    return _index_rows(rows, key)


@contextmanager
def _allow_long_cells():
    # The csv module refuses cells over 131,072 characters by default. The limit
    # is shared by the whole program, so put it back afterwards. It has to fit in
    # a C long, which is 32 bits on Windows.
    previous = csv.field_size_limit()
    csv.field_size_limit(max(previous, 2**31 - 1))
    try:
        yield
    finally:
        csv.field_size_limit(previous)


def _strip_bom(text):
    # Excel puts a byte order mark at the start of the UTF-8 files it saves
    return text[1:] if text.startswith("\ufeff") else text


def _make_row(headings, line):
    # Cells missing from the end of a short row count as empty
    missing = [""] * (len(headings) - len(line))
    return dict(zip(headings, line + missing))


def _index_rows(rows, key):
    indexed = {}
    copies = {}
    for i, row in enumerate(rows, 1):
        if key:
            row_key = row[key]
            if row_key in indexed:
                raise RepeatedKeyError(
                    "row {} has the same '{}' as an earlier row: {}".format(
                        i, key, row_key
                    )
                )
        else:
            row_key = hashlib.sha1(
                json.dumps(row, sort_keys=True).encode("utf8")
            ).hexdigest()
            # Count identical rows, so that adding or removing a copy is noticed
            copies[row_key] = copies.get(row_key, 0) + 1
            if copies[row_key] > 1:
                row_key = "{}-{}".format(row_key, copies[row_key])
        indexed[row_key] = row
    return indexed


def load_json(fp, key=None):
    raw_list = json.load(fp)
    assert isinstance(raw_list, list)
    common_keys = set()
    for item in raw_list:
        common_keys.update(item.keys())
    return {
        row_key: _simplify_json_row(r, common_keys)
        for row_key, r in _index_rows(raw_list, key).items()
    }


def _simplify_json_row(r, common_keys):
    # Convert list/dict values into JSON serialized strings
    for key, value in r.items():
        if isinstance(value, (dict, tuple, list)):
            r[key] = json.dumps(value)
    for key in common_keys:
        if key not in r:
            r[key] = None
    return r


def compare(previous, current, show_unchanged=False):
    result = {
        "added": [],
        "removed": [],
        "changed": [],
        "columns_added": [],
        "columns_removed": [],
    }
    # Have the columns changed?
    previous_columns = set(next(iter(previous.values()), {}).keys())
    current_columns = set(next(iter(current.values()), {}).keys())
    ignore_columns = None
    # A side with no rows says nothing about its columns
    if previous and current and previous_columns != current_columns:
        result["columns_added"] = [
            c for c in current_columns if c not in previous_columns
        ]
        result["columns_removed"] = [
            c for c in previous_columns if c not in current_columns
        ]
        ignore_columns = current_columns.symmetric_difference(previous_columns)
    # Have any rows been removed or added?
    removed = [id for id in previous if id not in current]
    added = [id for id in current if id not in previous]
    # How about changed?
    removed_or_added = set(removed) | set(added)
    potential_changes = [id for id in current if id not in removed_or_added]
    changed = [id for id in potential_changes if current[id] != previous[id]]
    if added:
        result["added"] = [current[id] for id in added]
    if removed:
        result["removed"] = [previous[id] for id in removed]
    if changed:
        for id in changed:
            diffs = list(diff(previous[id], current[id], ignore=ignore_columns))
            if diffs:
                changes = {
                    "key": id,
                    "changes": {
                        # field can be a list if id contained '.' - #7
                        field[0] if isinstance(field, list) else field: [
                            prev_value,
                            current_value,
                        ]
                        for _, field, (prev_value, current_value) in diffs
                    },
                }
                if show_unchanged:
                    changes["unchanged"] = {
                        field: value
                        for field, value in previous[id].items()
                        if field not in changes["changes"] and field != "id"
                    }
                result["changed"].append(changes)
    return result


def human_text(result, key=None, singular=None, plural=None, current=None, extras=None):
    singular = singular or "row"
    plural = plural or "rows"
    title = []
    summary = []
    show_headers = sum(1 for key in result if result[key]) > 1
    if result["columns_added"]:
        fragment = "{} {} added".format(
            len(result["columns_added"]),
            "column" if len(result["columns_added"]) == 1 else "columns",
        )
        title.append(fragment)
        summary.extend(
            [fragment, ""]
            + ["  {}".format(c) for c in sorted(result["columns_added"])]
            + [""]
        )
    if result["columns_removed"]:
        fragment = "{} {} removed".format(
            len(result["columns_removed"]),
            "column" if len(result["columns_removed"]) == 1 else "columns",
        )
        title.append(fragment)
        summary.extend(
            [fragment, ""]
            + ["  {}".format(c) for c in sorted(result["columns_removed"])]
            + [""]
        )
    if result["changed"]:
        fragment = "{} {} changed".format(
            len(result["changed"]), singular if len(result["changed"]) == 1 else plural
        )
        title.append(fragment)
        if show_headers:
            summary.append(fragment + "\n")
        change_blocks = []
        for details in result["changed"]:
            block = []
            block.append("  {}: {}".format(key, details["key"]))
            for field, (prev_value, current_value) in details["changes"].items():
                block.append(
                    '    {}: "{}" => "{}"'.format(field, prev_value, current_value)
                )
            if extras:
                current_item = current[details["key"]]
                block.append(human_extras(current_item, extras))
            block.append("")
            change_blocks.append("\n".join(block))
            if details.get("unchanged"):
                block = []
                block.append("    Unchanged:")
                for field, value in details["unchanged"].items():
                    block.append('      {}: "{}"'.format(field, value))
                block.append("")
                change_blocks.append("\n".join(block))
        summary.append("\n".join(change_blocks))
    if result["added"]:
        fragment = "{} {} added".format(
            len(result["added"]), singular if len(result["added"]) == 1 else plural
        )
        title.append(fragment)
        if show_headers:
            summary.append(fragment + "\n")
        rows = []
        for row in result["added"]:
            to_append = human_row(row, prefix="  ")
            if extras:
                to_append += "\n" + human_extras(row, extras)
            rows.append(to_append)
        summary.append("\n\n".join(rows))
        summary.append("")
    if result["removed"]:
        fragment = "{} {} removed".format(
            len(result["removed"]), singular if len(result["removed"]) == 1 else plural
        )
        title.append(fragment)
        if show_headers:
            summary.append(fragment + "\n")
        rows = []
        for row in result["removed"]:
            to_append = human_row(row, prefix="  ")
            if extras:
                to_append += "\n" + human_extras(row, extras)
            rows.append(to_append)
        summary.append("\n\n".join(rows))
        summary.append("")
    return (", ".join(title) + "\n\n" + ("\n".join(summary))).strip()


def human_row(row, prefix=""):
    bits = []
    for key, value in row.items():
        bits.append("{}{}: {}".format(prefix, key, value))
    return "\n".join(bits)


def human_extras(row, extras):
    bits = []
    bits.append("  extras:")
    for key, fmt in extras:
        bits.append("    {}: {}".format(key, fmt.format(**row)))
    return "\n".join(bits)
