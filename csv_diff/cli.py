import click
import codecs
import json as std_json
from . import RepeatedKeyError, load_csv, load_json, compare, human_text


def _open(filename, **kwargs):
    # Files that start with a UTF-8 byte order mark, such as those saved by Excel,
    # are UTF-8 whatever the default encoding of this computer is
    with open(filename, "rb") as fp:
        has_bom = fp.read(len(codecs.BOM_UTF8)) == codecs.BOM_UTF8
    return open(filename, encoding="utf-8-sig" if has_bom else None, **kwargs)


@click.command()
@click.version_option()
@click.argument(
    "previous",
    type=click.Path(exists=True, file_okay=True, dir_okay=False, allow_dash=False),
)
@click.argument(
    "current",
    type=click.Path(exists=True, file_okay=True, dir_okay=False, allow_dash=False),
)
@click.option(
    "--key", type=str, default=None, help="Column to use as a unique ID for each row"
)
@click.option(
    "--format",
    type=click.Choice(["csv", "tsv", "json"]),
    default=None,
    help="Explicitly specify input format (csv, tsv, json) instead of auto-detecting",
)
@click.option(
    "--json", type=bool, default=False, help="Output changes as JSON", is_flag=True
)
@click.option(
    "--singular",
    type=str,
    default=None,
    help="Singular word to use, e.g. 'tree' for '1 tree'",
)
@click.option(
    "--plural",
    type=str,
    default=None,
    help="Plural word to use, e.g. 'trees' for '2 trees'",
)
@click.option(
    "--show-unchanged",
    is_flag=True,
    help="Show unchanged fields for rows with at least one change",
)
@click.option(
    "extras",
    "--extra",
    type=(str, str),
    multiple=True,
    help="key: format string - define extra fields to display",
)
def cli(previous, current, key, format, json, singular, plural, show_unchanged, extras):
    "Diff two CSV or JSON files"
    dialect = {
        "csv": "excel",
        "tsv": "excel-tab",
    }

    if extras and json:
        raise click.UsageError(
            "Extra fields are not supported in JSON output mode",
            ctx=click.get_current_context(),
        )

    def load(filename):
        try:
            if format == "json":
                return load_json(_open(filename), key=key)
            else:
                return load_csv(
                    _open(filename, newline=""), key=key, dialect=dialect.get(format)
                )
        except RepeatedKeyError as ex:
            raise click.ClickException(
                "{}: {}. Use a --key column where every value is different, "
                "or leave out --key.".format(filename, ex)
            )

    previous_data = load(previous)
    current_data = load(current)

    diff = compare(previous_data, current_data, show_unchanged)
    if json:
        print(std_json.dumps(diff, indent=4))
    else:
        print(
            human_text(diff, key, singular, plural, current=current_data, extras=extras)
        )
