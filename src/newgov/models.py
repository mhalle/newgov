from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Category:
    category_id: int
    name: str
    content: str
    photo: str | None = None


@dataclass
class RecordType:
    record_type_id: int
    name: str
    category_id: int
    description_label: str | None = None
    view_access_id: int | None = None


@dataclass
class SearchResult:
    entity_id: int
    entity_type: str
    result_text: str
    secondary_text: str
    filter: int | None = None
    matched_fields: list[dict] = field(default_factory=list)
    score: float | None = None


@dataclass
class LocationResult:
    entity_id: int
    result_text: str
    secondary_text: str


@dataclass
class Record:
    record_id: int
    record_no: str
    record_type_id: int
    record_type_name: str
    prefix: str
    # Location
    full_address: str | None = None
    street_no: str | None = None
    street_name: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    # Parcel
    mbl: str | None = None
    zoning: str | None = None
    lot_area: str | None = None
    year_built: str | None = None
    # Owner
    owner_name: str | None = None
    # Applicant
    applicant_full_name: str | None = None
    # Dates
    date_created: str | None = None
    date_submitted: str | None = None
    last_updated_date: str | None = None
    expiration_date: str | None = None
    # Status
    status: int | None = None
    # Location link
    location_id: int | None = None
    # Escape hatch
    raw: dict = field(default_factory=dict, repr=False)


@dataclass
class Location:
    location_id: int
    full_address: str
    street_no: str | None = None
    street_name: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    mbl: str | None = None
    zoning: str | None = None
    lot_area: str | None = None
    year_built: int | None = None
    building_type: str | None = None
    owner_name: str | None = None
    book_page: str | None = None
    notes: str | None = None
    gis_id: str | None = None
    flags: list[str] = field(default_factory=list)


@dataclass
class Document:
    doc_id: int
    doc_title: str
    html: str
    date_issued: str | None = None
    expires: str | None = None
    doc_type: str | None = None
    record_no: str | None = None


@dataclass
class Attachment:
    attachment_id: int
    name: str
    description: str | None = None
    required: bool = False
    file_ids: list[int] = field(default_factory=list)


@dataclass
class UploadedFile:
    file_id: int
    file_name: str
    container_name: str
    blob_name: str
    file_date: str | None = None
    shared_url: str | None = None
