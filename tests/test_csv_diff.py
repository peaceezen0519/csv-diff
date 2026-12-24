from csv_diff import RepeatedKeyError, load_csv, load_json, compare
import csv
import io
import pytest

ONE = """id,name,age
1,Cleo,4
2,Pancakes,2"""

ONE_TSV = """id\tname\tage
1\tCleo\t4
2\tPancakes\t2"""

TWO = """id,name,age
1,Cleo,5
2,Pancakes,2"""

TWO_TSV = """id\tname\tage
1\tCleo\t5
2\tPancakes\t2"""

THREE = """id,name,age
1,Cleo,5"""

FOUR = """id,name,age
1,Cleo,5
2,Pancakes,2,
3,Bailey,1"""

FIVE = """id,name,age
1,Cleo,5
2,Pancakes,2,
3,Bailey,1
4,Carl,7"""

SIX = """id,name,age
1,Cleo,5
3,Bailey,1"""

SEVEN = """id,name,weight
1,Cleo,48
3,Bailey,20"""

EIGHT = """id,name,age,length
3,Bailee,1,100
4,Bob,7,422"""

NINE = """id,name,age
1,Cleo,5
2,Pancakes,4"""

TEN = """id,name,age
1,Cleo,5
2,Pancakes,3"""


def test_row_changed():
    diff = compare(
        load_csv(io.StringIO(ONE), key="id"), load_csv(io.StringIO(TWO), key="id")
    )
    assert {
        "added": [],
        "removed": [],
        "changed": [{"key": "1", "changes": {"age": ["4", "5"]}}],
        "columns_added": [],
        "columns_removed": [],
    } == diff


def test_row_added():
    diff = compare(
        load_csv(io.StringIO(THREE), key="id"), load_csv(io.StringIO(TWO), key="id")
    )
    assert {
        "changed": [],
        "removed": [],
        "added": [{"age": "2", "id": "2", "name": "Pancakes"}],
        "columns_added": [],
        "columns_removed": [],
    } == diff


def test_row_removed():
    diff = compare(
        load_csv(io.StringIO(TWO), key="id"), load_csv(io.StringIO(THREE), key="id")
    )
    assert {
        "changed": [],
        "removed": [{"age": "2", "id": "2", "name": "Pancakes"}],
        "added": [],
        "columns_added": [],
        "columns_removed": [],
    } == diff


def test_columns_changed():
    diff = compare(
        load_csv(io.StringIO(SIX), key="id"), load_csv(io.StringIO(SEVEN), key="id")
    )
    assert {
        "changed": [],
        "removed": [],
        "added": [],
        "columns_added": ["weight"],
        "columns_removed": ["age"],
    } == diff


def test_tsv():
    diff = compare(
        load_csv(io.StringIO(ONE), key="id"), load_csv(io.StringIO(TWO_TSV), key="id")
    )
    assert {
        "added": [],
        "removed": [],
        "changed": [{"key": "1", "changes": {"age": ["4", "5"]}}],
        "columns_added": [],
        "columns_removed": [],
    } == diff


@pytest.mark.parametrize("empty", ["", "id,name,age\n"])
def test_empty_file_against_rows(empty):
    rows = load_csv(io.StringIO(ONE), key="id")
    nothing = load_csv(io.StringIO(empty), key="id")
    assert nothing == {}
    unchanged = {"changed": [], "columns_added": [], "columns_removed": []}
    expected = [
        {"id": "1", "name": "Cleo", "age": "4"},
        {"id": "2", "name": "Pancakes", "age": "2"},
    ]
    assert compare(nothing, rows) == {"added": expected, "removed": [], **unchanged}
    assert compare(rows, nothing) == {"added": [], "removed": expected, **unchanged}
    assert compare(nothing, nothing) == {"added": [], "removed": [], **unchanged}


def test_empty_json_list_against_rows():
    nothing = load_json(io.StringIO("[]"), key="id")
    rows = load_json(io.StringIO('[{"id": 1}]'), key="id")
    assert compare(nothing, rows)["added"] == [{"id": 1}]
    assert compare(rows, nothing)["removed"] == [{"id": 1}]


def test_blank_lines_are_skipped():
    with_blanks = "\n" + ONE.replace("\n", "\n\n") + "\n\n\n"
    assert load_csv(io.StringIO(with_blanks), key="id") == load_csv(
        io.StringIO(ONE), key="id"
    )
    assert load_csv(io.StringIO(with_blanks)) == load_csv(io.StringIO(ONE))


def test_short_first_row_shows_the_real_change():
    short = load_csv(io.StringIO("id,name,age\n1,Cleo\n2,Pancakes,2"), key="id")
    full = load_csv(io.StringIO(ONE), key="id")
    diff = compare(short, full)
    assert diff["columns_added"] == []
    assert diff["changed"] == [{"key": "1", "changes": {"age": ["", "4"]}}]
    diff = compare(full, short)
    assert diff["columns_removed"] == []
    assert diff["changed"] == [{"key": "1", "changes": {"age": ["4", ""]}}]


@pytest.mark.parametrize("header", ["id,name,age", '"id","name","age"'])
@pytest.mark.parametrize("dialect", [None, "excel"])
def test_byte_order_mark_is_not_part_of_the_first_heading(header, dialect):
    text = "\ufeff" + ONE.replace("id,name,age", header)
    assert load_csv(io.StringIO(text), key="id", dialect=dialect) == load_csv(
        io.StringIO(ONE), key="id"
    )


def test_cells_over_the_csv_module_limit():
    limit = csv.field_size_limit()
    text = "x" * (limit + 1)
    rows = load_csv(io.StringIO("id,text\n1," + text), key="id")
    assert rows == {"1": {"id": "1", "text": text}}
    assert csv.field_size_limit() == limit


def test_repeated_key_is_an_error():
    with pytest.raises(RepeatedKeyError) as ex:
        load_csv(io.StringIO("id,name\n1,Cleo\n2,Bo\n1,Dog"), key="id")
    assert str(ex.value) == "row 3 has the same 'id' as an earlier row: 1"
    with pytest.raises(RepeatedKeyError):
        load_json(io.StringIO('[{"id": 1, "a": 1}, {"id": 1, "a": 2}]'), key="id")


def test_identical_rows_are_counted_without_a_key():
    two_copies = load_csv(io.StringIO("name\nCleo\nCleo\nBo"))
    one_copy = load_csv(io.StringIO("name\nCleo\nBo"))
    diff = compare(two_copies, one_copy)
    assert diff["removed"] == [{"name": "Cleo"}]
    assert diff["added"] == []
    assert compare(one_copy, two_copies)["added"] == [{"name": "Cleo"}]
