from __future__ import annotations

import re
from datetime import datetime

from bs4 import BeautifulSoup, NavigableString
from markdownify import markdownify as md


def extract_doc_fields(html: str) -> dict[str, str]:
    """Extract filled-in fields from a permit/license HTML document.

    Returns a dict with snake_case keys and string values.

    Handles multiple layout patterns:
    1. Sibling-td: label in one <td>, value in next <td> (building, electrical, plumbing)
    2. Same-cell: "LABEL:value" in a single <td> (tree permits, simpler forms)
    3. Strong-label: <strong>LABEL:</strong> value <br> within a <td> (FADU applicant info)
    4. Project/permit number patterns
    """
    soup = BeautifulSoup(html, "html.parser")
    fields: dict[str, str] = {}

    for td in soup.find_all("td"):
        text = td.get_text(" ", strip=True)
        if not text:
            continue

        # Pattern 3: <strong>LABEL:</strong> value sequences within a single cell
        # Must check before patterns 1/2 since those operate on full cell text
        strongs = td.find_all("strong")
        if len(strongs) >= 2:
            _extract_strong_label_pairs(td, fields)

        # Pattern 1: label cell ending with ":" → value in next sibling td
        if text.endswith(":") and len(text) < 50:
            nxt = td.find_next_sibling("td")
            if nxt:
                val = nxt.get_text(" ", strip=True)
                if val:
                    _add(fields, text.rstrip(":"), val)
            continue

        # Pattern 2: "LABEL: value" in same cell (but not a big block of text)
        if ":" in text and len(text) < 300:
            if text.count(":") <= 3 and not _is_boilerplate(text):
                for m in re.finditer(
                    r"([A-Z][A-Za-z\s#]+?):\s*(.+?)(?=\s+[A-Z][A-Za-z\s#]+?:|$)", text
                ):
                    label, val = m.group(1).strip(), m.group(2).strip()
                    if val and len(label) < 40:
                        _add(fields, label, val)

    # Extract PERMIT # / PROJECT # specifically
    for td in soup.find_all("td"):
        text = td.get_text(" ", strip=True)
        m = re.search(r"(?:PERMIT|PROJECT)\s*(?:#|NUMBER)\s*(\S+)", text, re.IGNORECASE)
        if m and "permit_no" not in fields and "project_no" not in fields:
            key = "PROJECT #" if "PROJECT" in m.group(0).upper() else "PERMIT #"
            _add(fields, key, m.group(1))

    return fields


def doc_to_markdown(html: str) -> str:
    """Convert a permit/license HTML document to markdown with YAML front matter.

    Extracted fields become front matter; full document becomes the markdown body.
    """
    fields = extract_doc_fields(html)
    body = md(html, strip=["img"])
    body = re.sub(r"\n{3,}", "\n\n", body).strip()

    parts = ["---"]
    for key, val in fields.items():
        # Quote values that could cause YAML issues
        if any(c in val for c in ":#{}[]|>&*!") or val.startswith(("'", '"')):
            val = '"' + val.replace("\\", "\\\\").replace('"', '\\"') + '"'
        parts.append(f"{key}: {val}")
    parts.append("---")
    parts.append("")
    parts.append(body)
    return "\n".join(parts)


def _extract_strong_label_pairs(td, fields: dict[str, str]) -> None:
    """Extract LABEL: value pairs where labels are in <strong> tags.

    Handles patterns like:
        <strong>NAME:</strong> Karl Martel <br>
        <strong>PHONE NUMBER:</strong> 617-945-3573 <br>
    """
    strongs = td.find_all("strong")
    for strong in strongs:
        label_text = strong.get_text(strip=True)
        if not label_text.endswith(":"):
            continue
        label = label_text.rstrip(":")
        if len(label) > 50 or _is_boilerplate(label):
            continue

        # Collect text nodes after this <strong> until next <strong> or <br>
        parts = []
        node = strong.next_sibling
        while node:
            if hasattr(node, "name") and node.name in ("strong", "br"):
                break
            if isinstance(node, NavigableString):
                t = node.strip()
                if t:
                    parts.append(t)
            elif hasattr(node, "get_text"):
                t = node.get_text(strip=True)
                if t:
                    parts.append(t)
            node = node.next_sibling

        val = " ".join(parts).strip()
        if val:
            _add(fields, label, val)


# Words that indicate boilerplate / template text
_BOILERPLATE = re.compile(
    r"(responsibility|inspection|shall not|ordinance|compliance|"
    r"permitted under|certificate of occupancy|REQUIRED INSPECTIONS|"
    r"SCHEDULING|GUARANTY FUND|must comply|refer to|"
    r"THIS IS NOT A PERMIT|FAILURE TO UPLOAD|STAMPED PLANS)",
    re.IGNORECASE,
)


def _is_boilerplate(text: str) -> bool:
    return bool(_BOILERPLATE.search(text))


# Normalize field labels to snake_case keys
_KEY_ALIASES = {
    "PERMIT #": "permit_no",
    "PROJECT #": "project_no",
    "PERMIT NUMBER": "permit_no",
    "PROJECT NUMBER": "project_no",
    "Date Issued": "date_issued",
    "Date Issues": "date_issued",  # typo in tree permits
    "DATE": "date",
    "Date of Review": "date_reviewed",
    "Date Abutter Notifications were sent": "abutter_notification_date",
    "Expiration Date": "expiration_date",
    "Permit Fee": "permit_fee",
    "Fee Paid": "fee_paid",
    "PAID AMOUNT": "fee_paid",
    "PAID DATE": "date_paid",
    "Estimated Cost": "estimated_cost",
    "Location": "location",
    "LOCATION": "location",
    "ADDRESS": "address",
    "ADDRESS OF PROJECT": "address",
    "Owner": "owner",
    "OWNER": "owner",
    "Owner of Record": "owner",
    "OWNER NAME": "owner",
    "Owner of Property": "owner_of_property",
    "OWNER EMAIL": "owner_email",
    "OWNER ADDRESS": "owner_address",
    "Purpose": "purpose",
    "PURPOSE": "purpose",
    "DESCRIPTION OF WORK": "purpose",
    "Description of work": "purpose",
    "Approved By": "approved_by",
    "District Inspector": "inspector",
    "Inspector": "inspector",
    "Reviewed by": "reviewed_by",
    "Issued To": "issued_to",
    "ISSUED TO": "issued_to",
    "License No.": "license_no",
    "SBL": "sbl",
    "MBL": "mbl",
    "Zoning District": "zoning",
    "NAME": "applicant_name",
    "Name": "applicant_name",
    "PHONE NUMBER": "applicant_phone",
    "Phone": "phone",
    "EMAIL": "applicant_email",
    "Email": "email",
    "RE": "re",
    "Fax": "fax",
    "APPLICANT IS GENERAL CONTRACTOR": "applicant_is_gc",
    "CONTRACTOR/FIRM": "contractor",
    "CONTRACTOR EMAIL": "contractor_email",
    "BUSINESS ADDRESS": "contractor_address",
    "CONTRACTOR TEL #": "contractor_phone",
    "CONTRACTOR SIGNATURE": "contractor_signature",
    "CONTRACTOR BOND EXPIRATION DATE": "contractor_bond_expiration",
    "DIGSAFE CONFIRMATION#": "digsafe_no",
    "SEWER LINE LOCATION CALL": "sewer_line_phone",
    "Delay of Demolition": "demolition_delay",
    "Deed recorded at": "deed_registry",
    "Please Note": "note",
}


def _normalize_key(key: str) -> str:
    """Convert a field label to a snake_case key."""
    if key in _KEY_ALIASES:
        return _KEY_ALIASES[key]
    # Fallback: lowercase, replace spaces/special chars with underscore
    k = key.lower().strip()
    k = re.sub(r"[^a-z0-9]+", "_", k)
    k = k.strip("_")
    return k


_DATE_KEYS = {
    "date", "date_issued", "date_reviewed", "date_paid",
    "expiration_date", "abutter_notification_date",
    "contractor_bond_expiration",
}

_DATE_FORMATS = [
    "%B %d, %Y",       # "February 7, 2025"
    "%b %d, %Y",       # "Feb 7, 2025"
    "%m/%d/%Y",         # "02/07/2025"
    "%m-%d-%Y",         # "02-07-2025"
]


def _try_parse_date(value: str) -> str:
    """Try to parse a date string to ISO 8601. Returns original if unparseable."""
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value.strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return value


def _add(fields: dict[str, str], key: str, value: str) -> None:
    """Add a field, normalizing the key and skipping empties."""
    key = key.strip()
    value = value.strip()
    if not key or not value:
        return
    # Skip if value is just another label
    if value.endswith(":") and len(value) < 30:
        return
    key = _normalize_key(key)
    if key in _DATE_KEYS:
        value = _try_parse_date(value)
    if key not in fields:
        fields[key] = value
