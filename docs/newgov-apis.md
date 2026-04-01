# Newton OpenGov Portal — Undocumented REST API Reference

Newton, MA uses OpenGov (formerly ViewpointCloud) for permitting, licensing, and public records at [newtonma.portal.opengov.com](https://newtonma.portal.opengov.com/). The portal is an Ember.js SPA backed by a REST API that is largely accessible without authentication.

This document describes the unauthenticated API endpoints discovered by inspecting the portal's source code and testing requests against the backend.

## Base URL

```
https://api-east.viewpointcloud.com/v2/newtonma/
```

All endpoints below are relative to this base. Responses are JSON, following the [JSON:API](https://jsonapi.org/) convention (`data`, `attributes`, `relationships`).

## API Endpoints

### 1. Categories

List all department categories (Planning, ISD, Fire, Conservation, etc.).

```
GET /categories
```

Returns an array of 16 categories with `categoryID`, `name`, `content` (HTML description), `photo`, and `ApplyAccessID`.

**Example:**
```bash
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/categories"
```

### 2. Record Types

List all 152 record types across all departments.

```
GET /record_types
```

Each record type includes `recordTypeID`, `name`, `categoryID`, `descriptionLabel`, `ViewAccessID` (public/private), `ApplyAccessID`, and `htmlcontent`.

**Example:**
```bash
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/record_types"
```

Useful record types include:

| ID | Name | Category |
|----|------|----------|
| 1006776 | Building Permit - Application | ISD (1071) |
| 1006642 | Special Permit Application | Planning (1081) |
| 1006645 | Zoning Review Application | Planning (1081) |
| 1006631 | Wetlands Application | Conservation (1085) |
| 1006492 | Electrical Permit Application | ISD (1071) |
| 1006539 | Food Establishment Plan Review | Health (1073) |

### 3. Search Records

Full-text search across all public records. This is the same endpoint the portal's search page uses internally.

```
GET /search_results?criteria=record&key=<query>&ignoreCommunity=true
```

**Parameters:**
- `criteria` — `record` or `location`
- `key` — search string (alphanumeric, spaces, basic punctuation)
- `ignoreCommunity` — set to `true`
- `timeStamp` — optional cache-buster (epoch ms)

**Returns** a flat JSON array (not JSON:API format) of search hits, each containing:
- `entityType` — always `record`
- `entityID` — the record ID (use with `/records/<id>`)
- `resultText` — e.g. `"Record BLD-24-1234"`
- `secondaryText` — the record type name
- `filter` — the record type ID
- `searchableField` — array of matched form fields with `formFieldName` and `value`
- `resultIcon` — thumbnail URL

**Example:**
```bash
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/search_results?\
criteria=record&key=1000+commonwealth&ignoreCommunity=true"
```

**Notes:**
- Returns up to 10 results per page
- Searches across record numbers, addresses, and form field values
- Empty string or very short queries may return no results
- Special characters are stripped client-side before searching (`[^a-zA-Z0-9,.,@,\-' ]` removed)
- The search backend is **Azure Cognitive Search** (results include `@search.score`)

**Search by location:**

Use `criteria=location` to find location IDs by address, then query records at that location:

```bash
# Find the location ID
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/search_results?\
criteria=location&key=58+cherry&ignoreCommunity=true"
# Returns: entityID=124773 for "58 CHERRY PL, WEST NEWTON, MA 02465"

# Then get all records at that location
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/records?locationID=124773"
```

This is the most reliable way to get all records at a specific address — it returns the complete list without the 10-result search cap.

**Pagination:**

The search API supports limited pagination via the Azure Search `$skip` parameter:

```bash
# Page 1 (default)
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/search_results?\
criteria=record&key=BP-26&ignoreCommunity=true"

# Page 2
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/search_results?\
criteria=record&key=BP-26&ignoreCommunity=true&%24skip=10"
```

Note: pagination behavior is inconsistent. The `$skip` parameter works but sometimes returns duplicate pages. The `$top` parameter does not increase page size beyond 10. Expect to retrieve ~20 unique results maximum through pagination for any given search query.

### 3a. Record Number Patterns and Sequential Enumeration

Newton's record numbers follow a predictable pattern: `<PREFIX>-<YY>-<SEQ>`, where the prefix identifies the record type, `YY` is the two-digit year, and `SEQ` is a sequential number within that year. This means records are sequentially numbered and can be enumerated without pagination limits.

**Key record number prefixes:**

| Prefix | Record Type | Civic Interest |
|--------|-------------|----------------|
| SP | Special Permit Application | High |
| BAA | Accessory Apartment Application | High |
| FADU | ADU Fire Plan Review | High |
| HRA | Historical Review Application | High |
| BD | Demo Permit | High |
| ZR | Zoning Review | High |
| ZPA | Zoning Permit Application | Medium |
| BP | Building Permit Application | Medium |
| EL | Electrical Permit | Low |
| PL | Plumbing Permit | Low |
| GF | Gas Permit | Low |

**Searching by prefix + year** returns all records of that type for that year:

```bash
# All 2026 special permits
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/search_results?\
criteria=record&key=SP-26&ignoreCommunity=true"
```

For low-volume types (special permits, ADUs, demos), one search page covers all filings. For high-volume types (building permits had ~290 in 2026 by March), the 10-result cap means you can't get them all in one search.

**Sequential iteration** solves this completely. Since record numbers are sequential, you can search for each one individually:

```bash
# Search for SP-26-1, SP-26-2, ... until no match is found
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/search_results?\
criteria=record&key=SP-26-11&ignoreCommunity=true"
```

The search is fuzzy, so `SP-26-11` will also match records like `ENG-26-116`. Filter results by checking `resultText` for an exact match:

```python
for r in results:
    if r['resultText'] == 'Record SP-26-11':
        record_id = r['entityID']
        break
```

When the exact match is absent from results, that record number hasn't been filed yet.

**Approximate annual volumes** (based on 2025 data):

| Type | ~Annual Volume | Searchable in one page? |
|------|---------------|------------------------|
| SP (Special Permits) | ~60 | No, iterate sequentially |
| BAA (Accessory Apts) | ~26 | No, iterate sequentially |
| HRA (Historical Reviews) | ~100+ | No, iterate sequentially |
| BD (Demolitions) | ~50-80 | No, iterate sequentially |
| BP (Building Permits) | ~1000+ | No, iterate sequentially |

### 3b. Monitoring for New Filings

To detect new filings for a record type, track the highest known record number and periodically check if the next one exists:

```
1. Store last known: SP-26-10
2. Periodically search for: SP-26-11
3. If found → new filing detected, fetch /records/<entityID> for details
4. Update stored number to SP-26-11
5. Also check SP-26-12 in case multiple were filed
```

This approach works for any record type prefix and requires only one API call per check per record type. A monitoring bot checking 10 record types every 15 minutes would make ~40 API calls per hour.

### 4. Record Detail

Fetch full metadata for a single record by ID.

```
GET /records/<recordID>
```

**Returns** a JSON:API object with extensive attributes:
- **Identifiers:** `recordID`, `recordNo`, `recordTypeID`, `recordTypeName`, `prefix`
- **Location:** `streetNo`, `streetName`, `city`, `state`, `postalCode`, `fullAddress`, `latitude`, `longitude`
- **Parcel data:** `mbl` (map-block-lot), `zoning`, `lotArea`, `yearBuilt`, `bookPage`
- **Owner:** `ownerName`, `ownerStreetNo`, `ownerCity`, `ownerState`, `ownerPostalCode`, `ownerEmail`, `ownerPhoneNo`
- **Applicant:** `applicantFirstName`, `applicantLastName`, `applicantFullName`, `applicantUserID`
- **Dates:** `dateCreated`, `dateSubmitted`, `lastUpdatedDate`, `expirationDate`
- **Status:** `status` (integer), `formComplete`, `isEnabled`
- **Relationships:** `recordSteps` (workflow step IDs)

**Example:**
```bash
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/records/900117"
```

### 5. Issued Documents (Permits, Licenses)

Retrieve issued documents (permits, licenses, certificates) as rendered HTML.

```
GET /docs?recordID=<recordID>
```

**Returns** an array of document objects, each containing:
- `docID`, `docTitle`, `dateIssued`, `expires`
- `html` — the full rendered permit/license as an HTML string
- `publicCanPrint` — boolean indicating if public users can print
- `portrait` — page orientation
- `doc_type` — e.g. `permit_license`
- `recordNo`, `recordTypeName`

**Example:**
```bash
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/docs?recordID=900117"
```

The `html` field contains the complete permit document with the City seal, signatures, and all fields filled in. This can be rendered directly in a browser or converted to PDF.

### 6. File Attachments (Plans, Supporting Documents)

List attachment slots and their uploaded files for a record.

```
GET /record_attachments?recordID=<recordID>
```

**Returns** an array of attachment slots, each with:
- `record_attachmentID`, `name` (e.g. "Site Plans", "Property Owner Authorization")
- `description` — instructions for the attachment
- `required` — whether the attachment was required
- `recordFiles` — comma-separated list of file IDs
- `relationships.recordFiles.data` — array of `{id, type: "uploaded_files"}` objects

**Example:**
```bash
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/record_attachments?recordID=826590"
```

### 7. File Details and Download URLs

Get file metadata and a pre-signed download URL for any uploaded file.

```
GET /uploaded_files/<fileID>
```

**Returns** a JSON:API object with:
- `fileName` — original filename (e.g. `"Owner Authorization.pdf"`)
- `fileDate` — upload timestamp
- `containerName` — Azure blob container (`vpc3-files`)
- `blobName` — blob path (e.g. `newtonma/Owner_Authorization_Mon_Oct_7_2024_14-46-33.pdf`)
- `sharedUrl` — **pre-signed Azure SAS URL for direct download**
- `thumbnailUrl` — thumbnail if available

**Example:**
```bash
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/uploaded_files/891252"
```

The `sharedUrl` is a pre-signed Azure SAS URL for direct download. For recently uploaded files, this URL works directly. However, for older files (especially those migrated from the pre-OpenGov system, labeled `PermitMigration_Phase2` in the blob path), the SAS token may be expired. Use the `/storage/download_url` endpoint (section 8) to get a fresh URL in all cases.

### 8. Fresh Download URLs

Generate a fresh, short-lived SAS URL for any file. This is what the portal's frontend uses internally and works even when the `sharedUrl` from `/uploaded_files` has expired.

```
GET /storage/download_url?containerName=<containerName>&blobName=<blobName>
```

**Parameters** (taken from the `/uploaded_files/<fileID>` response attributes):
- `containerName` — the Azure blob container (typically `vpc3-files`)
- `blobName` — the blob path (e.g. `newtonma/Owner_Authorization_Mon_Oct_7_2024_14-46-33.pdf`)

**Returns** a plain-text response (not JSON) containing a fresh Azure SAS URL valid for ~1 hour.

No authentication required.

**Example:**
```bash
# Get file metadata to find containerName and blobName
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/uploaded_files/396498"
# → containerName: "vpc3-files"
# → blobName: "newtonma/PermitMigration_Phase2_permit/269-29/Building Permit App.pdf"

# Generate a fresh download URL
curl -s "https://api-east.viewpointcloud.com/v2/newtonma/storage/download_url?\
containerName=vpc3-files&\
blobName=newtonma/PermitMigration_Phase2_permit/269-29/Building%20Permit%20App.pdf"
# → Returns a fresh SAS URL (valid ~1 hour)
```

**Notes:**
- Always use this endpoint instead of the `sharedUrl` field to avoid expiration issues
- The portal frontend discovers this via `addon-file-handler/services/files` → `getDownloadUrl()` in `@opengov/cit-common-ui`
- There is also an authenticated variant (`getFileSAS` with `authenticate=true`) used by logged-in users; the unauthenticated `/storage/download_url` is sufficient for public records

## Complete Workflows

### Workflow A: Look up records by address

```
1. FIND LOCATION  →  /search_results?criteria=location&key=<address>
                      Returns: entityID (location ID), MBL, full address

2. GET RECORDS    →  /records?locationID=<locationID>
                      Returns: ALL records at that address (no 10-result cap)

3. RECORD DETAIL  →  /records/<recordID>
                      Returns: full metadata, applicant, dates, zoning

4a. ISSUED DOCS   →  /docs?recordID=<recordID>
                      Returns: permits/licenses as HTML

4b. ATTACHMENTS   →  /record_attachments?recordID=<recordID>
                      Returns: attachment slots with uploaded_files IDs

5. FILE DETAIL    →  /uploaded_files/<fileID>
                      Returns: fileName, containerName, blobName

6. FRESH URL      →  /storage/download_url?containerName=...&blobName=...
                      Returns: fresh SAS URL (valid ~1 hour)

7. DOWNLOAD       →  GET <fresh SAS URL>
                      Returns: the actual PDF/image file
```

### Workflow B: Search by keyword

```
1. SEARCH         →  /search_results?criteria=record&key=<query>
                      Returns: entityID, resultText, matched form fields
                      (limited to 10 results per page)

2. RECORD DETAIL  →  /records/<entityID>
                      (then continue with steps 4-6 from Workflow A)
```

### Workflow C: Monitor for new filings by record type

```
1. STORE last known record number (e.g., SP-26-10)

2. SEARCH         →  /search_results?criteria=record&key=SP-26-11
                      Filter results for exact match on resultText

3. IF FOUND       →  /records/<entityID>
                      New filing detected — extract address, applicant, date
                      Also check SP-26-12 in case multiple were filed
                      Update stored number

4. IF NOT FOUND   →  No new filings, check again later
```

## Architecture Notes

- **Frontend:** Ember.js SPA (`store3` app, version 3.26.8) with dynamically loaded React components
- **REST API:** `api-east.viewpointcloud.com/v2` — handles categories, record types, records, docs, attachments, files
- **GraphQL APIs:** Multiple microservices at `*.viewpointcloud.com/graphql` for search, records, forms, inspections, payments — these require Auth0 bearer tokens
- **File storage:** Azure Blob Storage at `vpc3uploadedfiles.blob.core.windows.net` in the `vpc3-files` container
- **Auth:** Auth0 via `accounts.viewpointcloud.com` (client ID: `Kne3XYPvChciFOG9DvQ01Ukm1wyBTdTQ`)
- **Feature flags:** LaunchDarkly controls various features including search availability (`product-cit-store-front-record-location-search`)

## Endpoints That Require Authentication

The following endpoints return errors or empty results without a bearer token:

- `search.viewpointcloud.com/graphql` — GraphQL search (the REST `/search_results` endpoint works as an alternative)
- `records.viewpointcloud.com/graphql` — GraphQL record queries
- `forms.viewpointcloud.com` — form data
- `form-data.viewpointcloud.com/graphql` — form field entries
- `inspections.viewpointcloud.com/graphql` — inspection data

## Applicability to Other OpenGov Communities

This API structure is not Newton-specific. Any municipality using OpenGov/ViewpointCloud likely has the same endpoints available by substituting the community slug in the URL. For example:

```
https://api-east.viewpointcloud.com/v2/<community-slug>/categories
```

The community slug can be found in the portal URL (e.g., `newtonma` from `newtonma.portal.opengov.com`).

---

*Documented March 2026 by reverse-engineering the Newton OpenGov portal frontend. These are undocumented APIs and may change without notice.*