from __future__ import annotations

import dataclasses
import json
import sys

import click

from newgov.client import NewGovClient
from newgov.enumerate import PREFIXES, enumerate_records


def _resolve_record_id(client: NewGovClient, arg: str) -> int:
    """Resolve a record ID or record number string to a numeric record ID."""
    if "-" in arg:
        rec = client.find_record(arg)
        if rec is None:
            raise click.ClickException(f"Record '{arg}' not found")
        return rec.record_id
    try:
        return int(arg)
    except ValueError:
        raise click.ClickException(f"Invalid record ID or number: {arg}")


def _output(ctx: click.Context, obj) -> None:
    """Print an object or list in the selected format."""
    fmt = ctx.obj.get("format")
    if fmt == "json":
        if isinstance(obj, list):
            data = [dataclasses.asdict(o) for o in obj]
        else:
            data = dataclasses.asdict(obj)
        click.echo(json.dumps(data, indent=2, default=str))
    elif fmt == "jsonl":
        items = obj if isinstance(obj, list) else [obj]
        for item in items:
            click.echo(json.dumps(dataclasses.asdict(item), default=str))
    else:
        if isinstance(obj, list):
            for item in obj:
                _print_human(item)
        else:
            _print_human(obj)


def _print_human(obj) -> None:
    """Print a dataclass in a simple human-readable format."""
    fields = dataclasses.fields(obj)
    for f in fields:
        val = getattr(obj, f.name)
        if val is None or f.name == "raw":
            continue
        if f.name == "html":
            click.echo(f"  {f.name}: ({len(val)} chars)")
            continue
        if isinstance(val, list):
            click.echo(f"  {f.name}: {', '.join(str(v) for v in val)}")
            continue
        click.echo(f"  {f.name}: {val}")
    click.echo()


@click.group()
@click.option("--format", "-f", "fmt", type=click.Choice(["json", "jsonl"]),
              default=None, help="Output format (default: human-readable)")
@click.option("--base-url", default=None, help="API base URL override")
@click.pass_context
def cli(ctx, fmt, base_url):
    """Newton MA permit and record lookup."""
    ctx.ensure_object(dict)
    ctx.obj["format"] = fmt
    kwargs = {}
    if base_url:
        kwargs["base_url"] = base_url
    ctx.obj["client"] = NewGovClient(**kwargs)


@cli.command()
@click.argument("query")
@click.option("--location", is_flag=True, help="Search by address/location instead of keyword")
@click.pass_context
def search(ctx, query, location):
    """Search for records by keyword or location."""
    client: NewGovClient = ctx.obj["client"]
    if location:
        results = client.search_location(query)
    else:
        results = client.search(query)
    if not results:
        click.echo("No results found.", err=True)
        sys.exit(1)
    _output(ctx, results)


@cli.command()
@click.argument("record_ids_or_nos", nargs=-1, required=True)
@click.pass_context
def record(ctx, record_ids_or_nos):
    """Get full record detail by ID or record number (e.g. SP-26-11)."""
    client: NewGovClient = ctx.obj["client"]
    records = []
    for arg in record_ids_or_nos:
        rid = _resolve_record_id(client, arg)
        records.append(client.record(rid))
    _output(ctx, records)


@cli.command()
@click.argument("addr")
@click.pass_context
def address(ctx, addr):
    """List all records at an address."""
    client: NewGovClient = ctx.obj["client"]
    locations = client.search_location(addr)
    if not locations:
        click.echo("No location found.", err=True)
        sys.exit(1)
    loc = locations[0]
    click.echo(f"Location: {loc.result_text} (ID {loc.entity_id})", err=True)
    records = client.records_at_location(loc.entity_id)
    if not records:
        click.echo("No records at this location.", err=True)
        sys.exit(1)
    _output(ctx, records)


@cli.command()
@click.argument("record_id_or_no")
@click.option("--save-html", type=click.Path(), help="Save HTML docs to this directory")
@click.pass_context
def docs(ctx, record_id_or_no, save_html):
    """List issued documents (permits, licenses) for a record."""
    client: NewGovClient = ctx.obj["client"]
    rid = _resolve_record_id(client, record_id_or_no)
    doc_list = client.documents(rid)
    if not doc_list:
        click.echo("No documents found.", err=True)
        sys.exit(1)
    if save_html:
        from pathlib import Path

        out = Path(save_html)
        out.mkdir(parents=True, exist_ok=True)
        for d in doc_list:
            fname = f"{d.doc_id}_{d.doc_title}.html".replace("/", "_").replace(" ", "_")
            (out / fname).write_text(d.html)
            click.echo(f"Saved {out / fname}", err=True)
    _output(ctx, doc_list)


@cli.command()
@click.argument("record_id_or_no")
@click.option("--descriptions", "-d", is_flag=True, help="Include attachment descriptions")
@click.pass_context
def attachments(ctx, record_id_or_no, descriptions):
    """List attachment slots and file IDs for a record."""
    client: NewGovClient = ctx.obj["client"]
    rid = _resolve_record_id(client, record_id_or_no)
    att_list = client.attachments(rid)
    if not att_list:
        click.echo("No attachments found.", err=True)
        sys.exit(1)
    if not descriptions:
        for att in att_list:
            att.description = None
    _output(ctx, att_list)


@cli.command()
@click.argument("file_id", type=int)
@click.option("-o", "--output", "output_dir", type=click.Path(), default=".",
              help="Output directory")
@click.pass_context
def download(ctx, file_id, output_dir):
    """Download a file by file ID."""
    client: NewGovClient = ctx.obj["client"]
    path = client.download_file(file_id, output_dir)
    click.echo(f"Downloaded: {path}")


@cli.command()
@click.argument("file_id", type=int)
@click.pass_context
def url(ctx, file_id):
    """Get a fresh download URL for a file."""
    client: NewGovClient = ctx.obj["client"]
    fresh_url = client.download_url(file_id)
    click.echo(fresh_url)


@cli.command("enumerate")
@click.argument("prefix")
@click.argument("year", type=int)
@click.option("--start", default=1, help="Starting sequence number")
@click.option("--max-gap", default=3, help="Stop after N consecutive misses")
@click.pass_context
def enumerate_cmd(ctx, prefix, year, start, max_gap):
    """Enumerate all records of a type for a year (e.g. newgov enumerate SP 26)."""
    client: NewGovClient = ctx.obj["client"]
    prefix = prefix.upper()
    found = 0
    for rec in enumerate_records(client, prefix, year, start=start, max_gap=max_gap):
        _output(ctx, rec)
        found += 1
    if not found:
        click.echo(f"No {prefix}-{year} records found.", err=True)


@cli.command()
@click.pass_context
def categories(ctx):
    """List department categories."""
    client: NewGovClient = ctx.obj["client"]
    cats = client.categories()
    _output(ctx, cats)


@cli.command("record-types")
@click.option("--category", "category_id", type=int, help="Filter by category ID")
@click.pass_context
def record_types(ctx, category_id):
    """List all record types."""
    client: NewGovClient = ctx.obj["client"]
    rts = client.record_types()
    if category_id is not None:
        rts = [rt for rt in rts if rt.category_id == category_id]
    _output(ctx, rts)
