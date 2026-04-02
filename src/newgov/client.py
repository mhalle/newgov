from __future__ import annotations

import dataclasses
import re
from pathlib import Path
from typing import Any

import httpx
from markdownify import markdownify as md

from newgov.models import (
    Attachment,
    Category,
    Document,
    Location,
    LocationResult,
    Record,
    RecordType,
    SearchResult,
    UploadedFile,
)

DEFAULT_BASE_URL = "https://api-east.viewpointcloud.com/v2/newtonma"


def _norm(val: Any) -> Any:
    """Normalize whitespace in string values. Pass through non-strings."""
    if isinstance(val, str):
        return re.sub(r"\s+", " ", val).strip()
    return val


def _html_to_md(html: str | None) -> str:
    """Convert HTML to clean markdown. Returns empty string for None/empty input."""
    if not html:
        return ""
    text = md(html, strip=["img"])
    # Collapse excessive whitespace/newlines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _jsonapi_attrs(data: dict) -> dict:
    """Extract attributes from a JSON:API resource object, merging in the ID."""
    attrs = dict(data.get("attributes", {}))
    attrs["id"] = data.get("id")
    return attrs


def _jsonapi_list(response: httpx.Response) -> list[dict]:
    """Parse a JSON:API list response into a list of attribute dicts."""
    body = response.json()
    items = body if isinstance(body, list) else body.get("data", [])
    if items and isinstance(items[0], dict) and "attributes" in items[0]:
        return [_jsonapi_attrs(item) for item in items]
    return items


def _jsonapi_single(response: httpx.Response) -> dict:
    """Parse a JSON:API single-resource response into an attribute dict."""
    body = response.json()
    data = body.get("data", body)
    if isinstance(data, dict) and "attributes" in data:
        return _jsonapi_attrs(data)
    return data


class NewGovClient:
    """Client for Newton MA OpenGov permitting portal API."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL, timeout: float = 30.0):
        self._base_url = base_url
        self._http = httpx.Client(base_url=base_url, timeout=timeout)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> NewGovClient:
        return self

    def __exit__(self, *args) -> None:
        self.close()

    # --- Catalog ---

    def categories(self) -> list[Category]:
        resp = self._http.get("/categories")
        resp.raise_for_status()
        return [
            Category(
                category_id=a["categoryID"],
                name=a["name"],
                content=_html_to_md(a.get("content", "")),
                photo=a.get("photo"),
            )
            for a in _jsonapi_list(resp)
        ]

    def record_types(self) -> list[RecordType]:
        resp = self._http.get("/record_types")
        resp.raise_for_status()
        return [
            RecordType(
                record_type_id=a["recordTypeID"],
                name=a["name"],
                category_id=a["categoryID"],
                description_label=a.get("descriptionLabel"),
                view_access_id=a.get("ViewAccessID"),
            )
            for a in _jsonapi_list(resp)
        ]

    # --- Search ---

    def search(self, query: str, *, skip: int = 0) -> list[SearchResult]:
        params: dict = {
            "criteria": "record",
            "key": query,
            "ignoreCommunity": "true",
        }
        if skip:
            params["$skip"] = str(skip)
        resp = self._http.get("/search_results", params=params)
        resp.raise_for_status()
        results = resp.json()
        if not isinstance(results, list):
            results = results.get("data", [])
        return [
            SearchResult(
                entity_id=r["entityID"],
                entity_type=r.get("entityType", "record"),
                result_text=r.get("resultText", ""),
                secondary_text=r.get("secondaryText", ""),
                filter=r.get("filter"),
                matched_fields=r.get("searchableField", []),
                score=r.get("@search.score"),
            )
            for r in results
        ]

    def search_location(self, address: str) -> list[LocationResult]:
        params = {
            "criteria": "location",
            "key": address,
            "ignoreCommunity": "true",
        }
        resp = self._http.get("/search_results", params=params)
        resp.raise_for_status()
        results = resp.json()
        if not isinstance(results, list):
            results = results.get("data", [])
        return [
            LocationResult(
                entity_id=r["entityID"],
                result_text=r.get("resultText", ""),
                secondary_text=r.get("secondaryText", ""),
            )
            for r in results
        ]

    # --- Locations ---

    def location(self, location_id: int) -> Location:
        """Fetch full location detail including flags."""
        resp = self._http.get(f"/locations/{location_id}")
        resp.raise_for_status()
        a = _jsonapi_single(resp)
        # Fetch flags
        flags = []
        body = resp.json()
        flag_refs = (
            body.get("data", {})
            .get("relationships", {})
            .get("flags", {})
            .get("data", [])
        )
        for ref in flag_refs:
            try:
                fr = self._http.get(f"/flags/{ref['id']}")
                fr.raise_for_status()
                fa = _jsonapi_single(fr)
                flags.append(fa.get("flagText", ""))
            except Exception:
                pass
        return Location(
            location_id=a.get("locationID") or a.get("id", 0),
            full_address=a.get("fullAddress", ""),
            street_no=a.get("streetNo"),
            street_name=a.get("streetName"),
            city=a.get("city"),
            state=a.get("state"),
            postal_code=a.get("postalCode"),
            latitude=a.get("latitude"),
            longitude=a.get("longitude"),
            mbl=a.get("mbl"),
            zoning=a.get("zoning"),
            lot_area=a.get("lotArea"),
            year_built=a.get("yearBuilt"),
            building_type=a.get("buildingType"),
            owner_name=a.get("ownerName"),
            book_page=a.get("bookPage"),
            notes=_html_to_md(a.get("notes")),
            gis_id=a.get("gisID"),
            flags=flags,
        )

    def resolve_location(self, query: str) -> Location | None:
        """Resolve an address, MBL, or location ID to a full Location.

        Accepts: '124394' (location ID), '33024 0011A' (MBL), or '58 cherry st' (address).
        """
        # Try as numeric location ID
        try:
            lid = int(query)
            return self.location(lid)
        except (ValueError, Exception):
            pass
        # Search as location/MBL
        results = self.search_location(query)
        if results:
            return self.location(results[0].entity_id)
        return None

    # --- Records ---

    def records_at_location(self, location_id: int) -> list[Record]:
        resp = self._http.get("/records", params={"locationID": str(location_id)})
        resp.raise_for_status()
        return [self._parse_record(a) for a in _jsonapi_list(resp)]

    def record(self, record_id: int) -> Record:
        resp = self._http.get(f"/records/{record_id}")
        resp.raise_for_status()
        return self._parse_record(_jsonapi_single(resp))

    def find_record(self, record_no: str) -> Record | None:
        """Search for a record by number (e.g. 'SP-26-11') and return its full detail."""
        results = self.search(record_no)
        expected = record_no.upper()
        for r in results:
            # Match "Record SP-26-11" or "Record SP-15-5 (15010065)" with legacy ID
            text = r.result_text.upper()
            if text.startswith("RECORD "):
                text = text[7:]
            # Strip parenthetical legacy ID if present
            paren = text.find("(")
            if paren != -1:
                text = text[:paren]
            if text.strip() == expected:
                return self.record(r.entity_id)
        return None

    # --- Documents & Attachments ---

    def documents(self, record_id: int) -> list[Document]:
        resp = self._http.get("/docs", params={"recordID": str(record_id)})
        resp.raise_for_status()
        items = _jsonapi_list(resp)
        return [
            Document(
                doc_id=a.get("docID") or a.get("id", 0),
                doc_title=a.get("docTitle", ""),
                html=a.get("html", ""),
                date_issued=a.get("dateIssued"),
                expires=a.get("expires"),
                doc_type=a.get("doc_type"),
                record_no=a.get("recordNo"),
            )
            for a in items
        ]

    def attachments(self, record_id: int) -> list[Attachment]:
        resp = self._http.get("/record_attachments", params={"recordID": str(record_id)})
        resp.raise_for_status()
        items = _jsonapi_list(resp)
        result = []
        for a in items:
            file_ids = []
            # Parse from recordFiles comma-separated string
            rf = a.get("recordFiles", "")
            if rf:
                file_ids = [int(x.strip()) for x in str(rf).split(",") if x.strip().isdigit()]
            result.append(
                Attachment(
                    attachment_id=a.get("record_attachmentID") or a.get("id", 0),
                    name=a.get("name", ""),
                    description=_html_to_md(a.get("description")),
                    required=bool(a.get("required")),
                    file_ids=file_ids,
                )
            )
        return result

    def file_info(self, file_id: int) -> UploadedFile:
        resp = self._http.get(f"/uploaded_files/{file_id}")
        resp.raise_for_status()
        a = _jsonapi_single(resp)
        return UploadedFile(
            file_id=a.get("id") or file_id,
            file_name=a.get("fileName", ""),
            container_name=a.get("containerName", ""),
            blob_name=a.get("blobName", ""),
            file_date=a.get("fileDate"),
            shared_url=a.get("sharedUrl"),
        )

    def download_url(self, file_id: int) -> str:
        """Get a fresh SAS download URL for a file."""
        info = self.file_info(file_id)
        resp = self._http.get(
            "/storage/download_url",
            params={
                "containerName": info.container_name,
                "blobName": info.blob_name,
            },
        )
        resp.raise_for_status()
        return resp.text.strip()

    def download_file(self, file_id: int, dest: str | Path = ".") -> Path:
        """Download a file to disk. Returns the path written."""
        info = self.file_info(file_id)
        url = self._get_fresh_url(info)
        dest_path = Path(dest)
        if dest_path.is_dir():
            dest_path = dest_path / info.file_name
        with httpx.stream("GET", url) as stream:
            stream.raise_for_status()
            with open(dest_path, "wb") as f:
                for chunk in stream.iter_bytes():
                    f.write(chunk)
        return dest_path

    # --- Comprehensive ---

    def comprehensive(self, record_id: int) -> dict[str, Any]:
        """Fetch everything for a record: metadata, documents with extracted
        fields, and attachments with fresh download URLs.

        Returns a plain dict suitable for JSON serialization.
        """
        from newgov.extract import extract_doc_fields

        rec = self.record(record_id)

        # Record metadata without raw, with normalized spaces
        rec_dict = {
            k: _norm(v) for k, v in dataclasses.asdict(rec).items() if k != "raw"
        }

        # Documents with extracted fields
        doc_list = []
        for d in self.documents(record_id):
            fields = extract_doc_fields(d.html)
            doc_list.append({
                "doc_id": d.doc_id,
                "doc_title": _norm(d.doc_title),
                "date_issued": d.date_issued,
                "expires": d.expires,
                "doc_type": d.doc_type,
                "fields": {k: _norm(v) for k, v in fields.items()},
            })

        # Attachments — only those with files, with fresh download URLs
        att_list = []
        for a in self.attachments(record_id):
            if not a.file_ids:
                continue
            files = []
            for fid in a.file_ids:
                info = self.file_info(fid)
                files.append({
                    "file_id": fid,
                    "file_name": _norm(info.file_name),
                    "file_date": info.file_date,
                    "download_url": self._get_fresh_url(info),
                })
            att_list.append({
                "name": _norm(a.name),
                "required": a.required,
                "files": files,
            })

        return {
            "record": rec_dict,
            "documents": doc_list,
            "attachments": att_list,
        }

    # --- Private helpers ---

    def _get_fresh_url(self, info: UploadedFile) -> str:
        resp = self._http.get(
            "/storage/download_url",
            params={
                "containerName": info.container_name,
                "blobName": info.blob_name,
            },
        )
        resp.raise_for_status()
        return resp.text.strip()

    @staticmethod
    def _parse_record(a: dict) -> Record:
        return Record(
            record_id=a.get("recordID") or a.get("id", 0),
            record_no=a.get("recordNo", ""),
            record_type_id=a.get("recordTypeID", 0),
            record_type_name=a.get("recordTypeName", ""),
            prefix=a.get("prefix", ""),
            full_address=a.get("fullAddress"),
            street_no=a.get("streetNo"),
            street_name=a.get("streetName"),
            city=a.get("city"),
            state=a.get("state"),
            postal_code=a.get("postalCode"),
            latitude=a.get("latitude"),
            longitude=a.get("longitude"),
            mbl=a.get("mbl"),
            zoning=a.get("zoning"),
            lot_area=a.get("lotArea"),
            year_built=a.get("yearBuilt"),
            owner_name=a.get("ownerName"),
            applicant_full_name=a.get("applicantFullName"),
            date_created=a.get("dateCreated"),
            date_submitted=a.get("dateSubmitted"),
            last_updated_date=a.get("lastUpdatedDate"),
            expiration_date=a.get("expirationDate"),
            status=a.get("status"),
            location_id=a.get("locationID"),
            raw=a,
        )
