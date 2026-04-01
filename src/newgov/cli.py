from __future__ import annotations

import dataclasses
import json
import sys

import click

from newgov.client import NewGovClient
from newgov.enumerate import enumerate_records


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


def _output_dict(ctx: click.Context, data) -> None:
    """Print a plain dict (comprehensive output) in the selected format."""
    fmt = ctx.obj.get("format")
    if fmt == "jsonl":
        if isinstance(data, list):
            for item in data:
                click.echo(json.dumps(item, default=str))
        else:
            click.echo(json.dumps(data, default=str))
    else:
        click.echo(json.dumps(data, indent=2, default=str))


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


def _download_record(client: NewGovClient, record_id: int, base_dir: str) -> None:
    """Download everything for a record into a directory tree."""
    from pathlib import Path
    from newgov.extract import doc_to_markdown

    data = client.comprehensive(record_id)
    rec = data["record"]
    record_no = rec["record_no"]

    root = Path(base_dir) / record_no
    root.mkdir(parents=True, exist_ok=True)

    # record.json
    (root / "record.json").write_text(json.dumps(rec, indent=2, default=str))
    click.echo(f"  {root / 'record.json'}", err=True)

    # docs/
    if data["documents"]:
        docs_dir = root / "docs"
        docs_dir.mkdir(exist_ok=True)
        for d in data["documents"]:
            slug = d["doc_title"].replace("/", "_").replace(" ", "_")
            # Save extracted fields as JSON if any
            if d["fields"]:
                (docs_dir / f"{slug}.json").write_text(
                    json.dumps(d["fields"], indent=2, default=str)
                )
            # Fetch the full HTML and convert to markdown with front matter
            doc_list = client.documents(record_id)
            for full_doc in doc_list:
                if full_doc.doc_id == d["doc_id"]:
                    (docs_dir / f"{slug}.md").write_text(doc_to_markdown(full_doc.html))
                    break
        click.echo(f"  {docs_dir}/ ({len(data['documents'])} docs)", err=True)

    # attachments/
    if data["attachments"]:
        for att in data["attachments"]:
            slug = att["name"].replace("/", "_").replace(" ", "_")
            att_dir = root / "attachments" / slug
            att_dir.mkdir(parents=True, exist_ok=True)
            for f in att["files"]:
                dest = att_dir / f["file_name"]
                try:
                    client.download_file(f["file_id"], att_dir)
                    click.echo(f"  {dest}", err=True)
                except Exception as e:
                    click.echo(f"  {dest} FAILED: {e}", err=True)
        total_files = sum(len(a["files"]) for a in data["attachments"])
        click.echo(
            f"  {root / 'attachments'}/ ({len(data['attachments'])} slots, {total_files} files)",
            err=True,
        )

    click.echo(f"Saved {record_no} to {root}", err=True)


@cli.command()
@click.argument("record_ids_or_nos", nargs=-1, required=False)
@click.option("--type", "-t", "rec_type", help="Record type prefix (e.g. SP, BP, TR)")
@click.option("--year", "-y", type=int, help="Year (2-digit or 4-digit) for --type enumeration")
@click.option("--start", default=1, help="Starting sequence number for --type enumeration")
@click.option("--max-gap", default=3, help="Stop after N consecutive misses for --type enumeration")
@click.option("--full", is_flag=True, help="Include documents, extracted fields, and attachments")
@click.option("--download", "-d", "download_dir", type=click.Path(),
              help="Download everything to a directory tree")
@click.pass_context
def record(ctx, record_ids_or_nos, rec_type, year, start, max_gap, full, download_dir):
    """Look up records by ID, number, or type.

    \b
    Examples:
      newgov record SP-26-1                  # single record
      newgov record SP-26-1 SP-26-2 900117   # multiple records
      newgov record -t SP -y 26              # all 2026 special permits
      newgov record SP-26-1 --full           # comprehensive with docs & attachments
      newgov record SP-26-1 -d ./out         # download everything to ./out/SP-26-1/
    """
    client: NewGovClient = ctx.obj["client"]

    if rec_type:
        if year is None:
            raise click.ClickException("--year is required with --type")
        rec_type = rec_type.upper()
        found = 0
        for rec in enumerate_records(client, rec_type, year, start=start, max_gap=max_gap):
            if download_dir:
                _download_record(client, rec.record_id, download_dir)
            elif full:
                _output_dict(ctx, client.comprehensive(rec.record_id))
            else:
                _output(ctx, rec)
            found += 1
        if not found:
            yr = year % 100
            click.echo(f"No {rec_type}-{yr} records found.", err=True)
            sys.exit(1)
        return

    if not record_ids_or_nos:
        raise click.ClickException("Provide record IDs/numbers, or use --type/-t with --year/-y")

    if download_dir:
        for arg in record_ids_or_nos:
            rid = _resolve_record_id(client, arg)
            _download_record(client, rid, download_dir)
    elif full:
        results = []
        for arg in record_ids_or_nos:
            rid = _resolve_record_id(client, arg)
            results.append(client.comprehensive(rid))
        if len(results) == 1:
            _output_dict(ctx, results[0])
        else:
            _output_dict(ctx, results)
    else:
        records = []
        for arg in record_ids_or_nos:
            rid = _resolve_record_id(client, arg)
            records.append(client.record(rid))
        _output(ctx, records)


def _parse_file_id(raw: str) -> int:
    """Extract a numeric file ID from a raw string, which may be a URL or path."""
    # Grab the last numeric segment
    import re
    nums = re.findall(r"\d+", raw)
    if not nums:
        raise click.ClickException(f"Could not find file ID in: {raw}")
    return int(nums[-1])


@cli.command()
@click.argument("file_id_or_url")
@click.option("-o", "--output", "output_dir", type=click.Path(), default=".",
              help="Output directory")
@click.option("--url", "url_only", is_flag=True, help="Print download URL instead of downloading")
@click.pass_context
def download(ctx, file_id_or_url, output_dir, url_only):
    """Download a file by file ID or URL, or get its download URL."""
    client: NewGovClient = ctx.obj["client"]
    file_id = _parse_file_id(file_id_or_url)
    if url_only:
        click.echo(client.download_url(file_id))
    else:
        path = client.download_file(file_id, output_dir)
        click.echo(f"Downloaded: {path}")


@cli.command("types")
@click.option("--categories", is_flag=True, help="List department categories instead of record types")
@click.option("--category", "category_id", type=int, help="Filter record types by category ID")
@click.pass_context
def types_cmd(ctx, categories, category_id):
    """List record types or department categories."""
    client: NewGovClient = ctx.obj["client"]
    if categories:
        _output(ctx, client.categories())
    else:
        rts = client.record_types()
        if category_id is not None:
            rts = [rt for rt in rts if rt.category_id == category_id]
        _output(ctx, rts)
