import base64
import csv
import getpass
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
import sys
import time
import unicodedata
from io import BytesIO
from contextlib import contextmanager
from datetime import datetime, date, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, quote, parse_qs
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

ROOT = Path(__file__).resolve().parent
XLSX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATABASE_URL = os.environ.get("DATABASE_URL")
STAGES = ["New Client", "Docs Collected", "Loan Applied", "Feasibility Booked",
          "Material Ordered", "Material Delivered", "in Progress", "Installed",
          "Docs Submitted", "Inspection", "Meter Installed", "Finished"]
MODES = ["Cash", "Bank Transfer", "UPI", "Cheque", "Loan", "Other"]
DOCUMENT_SECTIONS = [
    ("Basic Documents", [
        "Aadhaar card", "PAN card", "Latest electricity bill",
        "Land Tax", "Geo Location", "Bank Passbook",
    ]),
    ("Bank Documents", ["Proposal", "Signed agreement", "Vender Papers", "Plant Completed"]),
    ("KSEB Submission", ["Anexure 1", "Anexure 2", "Anexure 3", "Completion Certificate"]),
    ("Photos", [
        "Plant Photos", "photo_solar_panels", "photo_inverter", "photo_earthing",
        "photo_lightning_protection", "photo_meter_mcb_dbs",
    ]),
]
DOCUMENTS = [name for _, section in DOCUMENT_SECTIONS for name in section]
DOCUMENT_LABELS = {
    "Aadhaar card": "Adhar Card",
    "PAN card": "Pan Card",
    "Latest electricity bill": "KSEB Bill",
    "Geo Location": "Geotag Photo",
    "Signed agreement": "Agreement",
    "Anexure 1": "Annexure 1",
    "Anexure 2": "Annexure 2",
    "Anexure 3": "Annexure 3",
    "Completion Certificate": "Completion",
    "Plant Photos": "Plant",
    "photo_solar_panels": "Panels",
    "photo_inverter": "Inverter",
    "photo_earthing": "Earthing",
    "photo_lightning_protection": "Lightning arrester",
    "photo_meter_mcb_dbs": "Meter & MCB DBs",
}
HISTORICAL_DOCUMENTS = [
    "Property/ownership proof", "Bank details", "Photo",
    "Panels Sl.No", "Inverter Spec", "Loan Completion",
]
ALL_DOCUMENTS = DOCUMENTS + HISTORICAL_DOCUMENTS
FIELDS = [
    "name", "place", "phone", "consumer", "email", "address", "localBody",
    "buildingNo", "wardNo", "panel", "inverter", "ksebSection", "notes",
]
MAX_MONEY = 10000000000000
MAX_DOCUMENT_BYTES = 3 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_DIMENSION = 10000
DOCUMENT_TYPES = {
    ".pdf": ("application/pdf", lambda data: data.startswith(b"%PDF-") and b"%%EOF" in data[-2048:]),
    ".jpg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in data[-16:]),
    ".jpeg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in data[-16:]),
    ".png": ("image/png", lambda data: len(data) >= 33 and data.startswith(b"\x89PNG\r\n\x1a\n") and
             data[12:16] == b"IHDR" and int.from_bytes(data[16:20], "big") > 0 and
             int.from_bytes(data[20:24], "big") > 0 and b"IEND" in data[-16:]),
    ".webp": ("image/webp", lambda data: len(data) >= 20 and data[:4] == b"RIFF" and
              data[8:12] == b"WEBP" and int.from_bytes(data[4:8], "little") + 8 <= len(data) and
              data[12:16] in (b"VP8 ", b"VP8L", b"VP8X")),
}
USERNAME = os.environ.get("DISUN_USERNAME", "admin")
INSECURE = os.environ.get("DISUN_LOCAL_HTTP") == "1" and os.environ.get("VERCEL") != "1"
TTL = 8 * 3600
DUMMY_SALT = secrets.token_bytes(16)
LIBPQ_ENVIRONMENT_SETTINGS = {
    "PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD",
    "PGPASSFILE", "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS", "PGAPPNAME",
    "PGCONNECT_TIMEOUT", "PGCLIENTENCODING", "PGTARGETSESSIONATTRS",
    "PGSSLMODE", "PGREQUIRESSL", "PGSSLCOMPRESSION", "PGSSLCERT", "PGSSLKEY",
    "PGSSLROOTCERT", "PGSSLCRL", "PGSSLCRLDIR", "PGGSSENCMODE",
    "PGCHANNELBINDING", "PGSSLNEGOTIATION", "PGSSLMINPROTOCOLVERSION",
    "PGSSLMAXPROTOCOLVERSION",
}
NEON_URL_QUERY_PARAMETERS = {"sslmode", "channel_binding", "sslrootcert"}
NEON_CONNECTION_PARAMETERS = {
    "host", "user", "password", "dbname", "port", "sslmode",
    "channel_binding", "sslrootcert",
}

@contextmanager
def database(database_url=None):
    target_url = DATABASE_URL if database_url is None else database_url
    if not target_url:
        raise psycopg.OperationalError("Database configuration missing.")
    with psycopg.connect(target_url, connect_timeout=8, row_factory=dict_row) as conn:
        yield conn

def init():
    with database() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS admins(username TEXT PRIMARY KEY, salt BYTEA NOT NULL, digest BYTEA NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token BYTEA PRIMARY KEY, username TEXT NOT NULL REFERENCES admins, expires BIGINT NOT NULL);
        CREATE TABLE IF NOT EXISTS attempts(ip TEXT PRIMARY KEY, count INTEGER NOT NULL, expires BIGINT NOT NULL);
        CREATE TABLE IF NOT EXISTS clients(
            id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, rev INTEGER NOT NULL DEFAULT 1,
            created TEXT NOT NULL, updated TEXT NOT NULL, body TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS docs(
            id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, client BIGINT NOT NULL REFERENCES clients,
            name TEXT NOT NULL, data BYTEA NOT NULL, checklist_key TEXT, mime_type TEXT,
            uploaded_at TEXT, size BIGINT
        );
        CREATE INDEX IF NOT EXISTS docs_client_id ON docs(client);
        """)

def canonical_neon_endpoint(endpoint):
    if not isinstance(endpoint, str) or not endpoint:
        raise ValueError("A Neon endpoint hostname is required.")
    host = endpoint.strip().lower().rstrip(".")
    if any(char in host for char in "/:@?#") or not host.endswith(".neon.tech"):
        raise ValueError("Expected a Neon endpoint hostname.")
    labels = host.split(".")
    if (len(labels) < 5 or any(not re.fullmatch(r"[a-z0-9-]+", label) for label in labels) or
            not re.fullmatch(r"ep-[a-z0-9][a-z0-9-]*", labels[0].removesuffix("-pooler"))):
        raise ValueError("Expected a Neon endpoint hostname.")
    if labels[0].endswith("-pooler"):
        labels[0] = labels[0][:-7]
    return ".".join(labels)


def _validated_neon_connection(database_url, expected_endpoint, blocked_endpoints):
    if not isinstance(database_url, str) or not database_url:
        raise ValueError("The migration database URL is required.")
    if not isinstance(expected_endpoint, str) or not expected_endpoint:
        raise ValueError("The expected Neon endpoint is required.")
    if not isinstance(blocked_endpoints, str) or not blocked_endpoints.strip():
        raise ValueError("Blocked Neon endpoints must be configured.")
    inherited_settings = {
        name.upper() for name, value in os.environ.items()
        if value and name.upper() in LIBPQ_ENVIRONMENT_SETTINGS
    }
    if inherited_settings:
        raise ValueError("Inherited libpq environment settings are not allowed.")
    try:
        parsed_url = urlsplit(database_url)
        hostname = parsed_url.hostname
        url_port = parsed_url.port
    except ValueError:
        raise ValueError("The migration database configuration is invalid.") from None
    if (parsed_url.scheme not in {"postgres", "postgresql"} or not hostname or
            parsed_url.username is None or not parsed_url.password or
            not parsed_url.path.strip("/") or parsed_url.fragment):
        raise ValueError("The migration database configuration must be a PostgreSQL URL.")
    query = parse_qs(parsed_url.query, keep_blank_values=True)
    if (any(len(values) != 1 for values in query.values()) or
            set(query) - NEON_URL_QUERY_PARAMETERS):
        raise ValueError("The migration database URL contains unsupported or ambiguous parameters.")
    try:
        connection = conninfo_to_dict(database_url)
    except (psycopg.ProgrammingError, TypeError, ValueError):
        raise ValueError("The migration database connection configuration is invalid.") from None
    if set(connection) - NEON_CONNECTION_PARAMETERS:
        raise ValueError("The migration database connection parameters are unsupported.")
    host = connection.get("host")
    port = connection.get("port")
    if (not isinstance(host, str) or not host or "," in host or
            (url_port is not None and url_port != 5432) or
            (port is not None and port != "5432")):
        raise ValueError("The migration database connection parameters are ambiguous.")
    if connection.get("sslmode") != "verify-full":
        raise ValueError("TLS with full server identity verification is required.")
    if connection.get("channel_binding") not in (None, "prefer", "require"):
        raise ValueError("The configured channel binding mode is not supported.")

    actual_endpoint = canonical_neon_endpoint(host)
    expected = canonical_neon_endpoint(expected_endpoint)
    blocked_names = [item.strip() for item in blocked_endpoints.split(",")]
    if not blocked_names or any(not item for item in blocked_names):
        raise ValueError("Blocked Neon endpoints must be configured.")
    blocked = [canonical_neon_endpoint(item) for item in blocked_names]
    if actual_endpoint in blocked:
        raise ValueError("The configured endpoint is blocked for migration.")
    if actual_endpoint != expected:
        raise ValueError("The configured endpoint does not match the expected rehearsal endpoint.")
    return connection, actual_endpoint


def validated_neon_connection_parameters(database_url, expected_endpoint, blocked_endpoints):
    return _validated_neon_connection(database_url, expected_endpoint, blocked_endpoints)[0]


def validate_neon_database_target(database_url, expected_endpoint, blocked_endpoints):
    return _validated_neon_connection(database_url, expected_endpoint, blocked_endpoints)[1]


@contextmanager
def _migration_database(connection_parameters):
    with psycopg.connect(
        **connection_parameters, connect_timeout=8, row_factory=dict_row
    ) as conn:
        yield conn


def _validate_migration_schema(schema):
    if (not isinstance(schema, str) or
            not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema) or
            schema in {"information_schema", "pg_catalog"}):
        raise ValueError("The migration schema name is invalid.")


def _validate_base_columns(columns):
    expected = {
        "id": ("bigint", "int8", "NO", "YES", "BY DEFAULT"),
        "client": ("bigint", "int8", "NO", "NO", None),
        "name": ("text", "text", "NO", "NO", None),
        "data": ("bytea", "bytea", "NO", "NO", None),
    }
    for name, definition in expected.items():
        row = columns.get(name)
        if row is None or (
                row["data_type"], row["udt_name"], row["is_nullable"],
                row["is_identity"], row["identity_generation"]
        ) != definition or row["column_default"] is not None or row["is_generated"] != "NEVER":
            raise ValueError("The existing document table has an incompatible base-column definition.")


def _validate_metadata_columns(columns):
    expected = {
        "checklist_key": ("text", "text"),
        "mime_type": ("text", "text"),
        "uploaded_at": ("text", "text"),
        "size": ("bigint", "int8"),
    }
    for name, row in columns.items():
        if name not in expected:
            continue
        if ((row["data_type"], row["udt_name"], row["is_nullable"]) != (*expected[name], "YES") or
                row["column_default"] is not None or row["is_identity"] != "NO" or
                row["identity_generation"] is not None or row["is_generated"] != "NEVER"):
            raise ValueError("An existing document metadata column has a conflicting definition.")
    return [name for name in expected if name not in columns]


def _validate_migration_target(target):
    if target is None or target["table_kind"] != "r":
        raise ValueError("The target document table is missing or is not a regular table.")
    if not target["owns_table"] or not target["schema_usage"]:
        raise ValueError("The connected role lacks required document migration permissions.")


def _index_definition_is_expected(index, schema="public"):
    expected_definition = (
        f"CREATE INDEX docs_client_checklist ON {schema}.docs "
        "USING btree (client, checklist_key)"
    )
    return bool(index) and (
        index["index_kind"] == "i" and
        index["table_name"] == "docs" and
        index["is_valid"] and
        index["is_ready"] and
        not index["is_unique"] and
        index["access_method"] == "btree" and
        index["total_attributes"] == 2 and
        index["key_attributes"] == 2 and
        index["has_predicate"] is False and
        index["has_expressions"] is False and
        index["indexed_columns"] == ["client", "checklist_key"] and
        " ".join(index["definition"].split()) == expected_definition
    )


def _migration_index(db, schema):
    return db.execute("""
        SELECT index_relation.relkind AS index_kind,
               table_relation.relname AS table_name,
               index_data.indisvalid AS is_valid,
               index_data.indisready AS is_ready,
               index_data.indisunique AS is_unique,
               access_method.amname AS access_method,
               index_data.indnatts AS total_attributes,
               index_data.indnkeyatts AS key_attributes,
               index_data.indpred IS NOT NULL AS has_predicate,
               index_data.indexprs IS NOT NULL AS has_expressions,
               ARRAY(
                   SELECT attribute.attname
                   FROM unnest(index_data.indkey) WITH ORDINALITY AS key(attnum, ordinal)
                   JOIN pg_attribute AS attribute
                     ON attribute.attrelid = index_data.indrelid
                    AND attribute.attnum = key.attnum
                   WHERE key.ordinal <= index_data.indnkeyatts
                   ORDER BY key.ordinal
               ) AS indexed_columns,
               pg_get_indexdef(index_relation.oid) AS definition
        FROM pg_class AS index_relation
        JOIN pg_namespace AS index_schema ON index_schema.oid = index_relation.relnamespace
        LEFT JOIN pg_index AS index_data ON index_data.indexrelid = index_relation.oid
        LEFT JOIN pg_class AS table_relation ON table_relation.oid = index_data.indrelid
        LEFT JOIN pg_am AS access_method ON access_method.oid = index_relation.relam
        WHERE index_schema.nspname = %s AND index_relation.relname = %s
    """, (schema, "docs_client_checklist")).fetchone()


def _validate_migration_index(index, schema):
    if index is not None and not _index_definition_is_expected(index, schema):
        raise ValueError("The existing document checklist index has a conflicting definition.")


def _document_checklist_index_statement(schema):
    return sql.SQL("CREATE INDEX IF NOT EXISTS {} ON {} USING btree ({}, {})").format(
        sql.Identifier("docs_client_checklist"),
        sql.Identifier(schema, "docs"),
        sql.Identifier("client"),
        sql.Identifier("checklist_key"),
    )


def migrate_documents(database_url=None, expected_endpoint=None, blocked_endpoints=None,
                      expected_database=None, schema="public"):
    connection_parameters = validated_neon_connection_parameters(
        database_url, expected_endpoint, blocked_endpoints
    )
    _validate_migration_schema(schema)
    if not isinstance(expected_database, str) or not expected_database:
        raise ValueError("The expected migration database name is required.")
    with _migration_database(connection_parameters) as db:
        db.execute("SET LOCAL lock_timeout = '5s'")
        db.execute("SET LOCAL statement_timeout = '60s'")
        identity = db.execute("""
            SELECT current_database() AS database_name,
                   current_schema() AS current_schema
        """).fetchone()
        if identity["database_name"] != expected_database or identity["current_schema"] != schema:
            raise ValueError("The connected database or active schema does not match the migration target.")

        target = db.execute("""
            SELECT relation.relkind AS table_kind,
                   (role.rolsuper OR
                    pg_get_userbyid(relation.relowner) = current_user OR
                    pg_has_role(current_user, relation.relowner, 'USAGE')) AS owns_table,
                   has_schema_privilege(current_user, namespace.oid, 'USAGE') AS schema_usage
            FROM pg_namespace AS namespace
            JOIN pg_class AS relation ON relation.relnamespace = namespace.oid
            JOIN pg_roles AS role ON role.rolname = current_user
            WHERE namespace.nspname = %s AND relation.relname = %s
        """, (schema, "docs")).fetchone()
        _validate_migration_target(target)

        rows = db.execute("""
            SELECT column_name, data_type, udt_name, is_nullable, column_default,
                   is_identity, identity_generation, is_generated
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
        """, (schema, "docs")).fetchall()
        columns = {row["column_name"]: row for row in rows}
        _validate_base_columns(columns)
        missing_columns = _validate_metadata_columns(columns)
        index = _migration_index(db, schema)
        _validate_migration_index(index, schema)

        column_types = {
            "checklist_key": sql.SQL("TEXT"),
            "mime_type": sql.SQL("TEXT"),
            "uploaded_at": sql.SQL("TEXT"),
            "size": sql.SQL("BIGINT"),
        }
        table_identifier = sql.Identifier(schema, "docs")
        for name in missing_columns:
            db.execute(
                sql.SQL("ALTER TABLE {} ADD COLUMN IF NOT EXISTS {} {}").format(
                    table_identifier, sql.Identifier(name), column_types[name]
                )
            )
        if index is None:
            db.execute(_document_checklist_index_statement(schema))

        final_rows = db.execute("""
            SELECT column_name, data_type, udt_name, is_nullable, column_default,
                   is_identity, identity_generation, is_generated
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
        """, (schema, "docs")).fetchall()
        final_columns = {row["column_name"]: row for row in final_rows}
        if _validate_metadata_columns(final_columns):
            raise ValueError("The document metadata migration did not produce the expected columns.")
        final_index = _migration_index(db, schema)
        if not _index_definition_is_expected(final_index, schema):
            raise ValueError("The document checklist index did not reach the expected definition.")

def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64*1024*1024)

def add_admin(username, password):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", username) or not 14 <= len(password) <= 256:
        raise SystemExit("Use a valid account name and a 14–256 character password.")
    salt = secrets.token_bytes(16)
    with database() as db:
        db.execute("INSERT INTO admins VALUES(%s,%s,%s) ON CONFLICT(username) DO UPDATE SET salt=excluded.salt,digest=excluded.digest",
                   (username, salt, password_hash(password, salt)))
        db.execute("DELETE FROM sessions WHERE username=%s", (username,))

def now():
    return datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")

def clean(data, existing_stage=None, existing=None):
    if not isinstance(data, dict):
        raise ValueError("Invalid client data.")
    existing = existing or {}
    body = {}
    for field in FIELDS:
        value = data.get(field, "")
        if not isinstance(value, str) or len(value) > (4000 if field in ("notes", "address") else 180):
            raise ValueError("Check the length of " + field + ".")
        body[field] = value.strip()
    body["startDate"] = _clean_optional_date(
        data.get("startDate", existing.get("startDate", "")), "Start Date"
    )
    body["completionDate"] = _clean_optional_date(
        data.get(
            "completionDate",
            data.get("endDate", existing.get("completionDate", existing.get("endDate", ""))),
        ),
        "Completion Date",
    )
    if (body["startDate"] and body["completionDate"] and
            date.fromisoformat(body["completionDate"]) < date.fromisoformat(body["startDate"])):
        raise ValueError("Completion Date cannot be before Start Date.")
    if not body["name"] or not body["place"]:
        raise ValueError("Client name and place are required.")
    for key, options in [("stage", STAGES), ("mode", MODES)]:
        body[key] = data.get(key, options[0])
        if body[key] not in options and not (key == "stage" and body[key] == existing_stage):
            raise ValueError("Select a valid " + key + ".")
    body["archived"] = data.get("archived") is True
    collected = data.get("collectedDocuments", [])
    existing_collected = existing.get("collectedDocuments", [])
    if not isinstance(existing_collected, list):
        existing_collected = []
    historical_states = [
        item for item in existing_collected
        if isinstance(item, str) and item in HISTORICAL_DOCUMENTS
    ]
    if (not isinstance(collected, list) or len(collected) > len(ALL_DOCUMENTS) or
            any(not isinstance(item, str) or item not in ALL_DOCUMENTS for item in collected) or
            len(set(collected)) != len(collected) or
            any(item in HISTORICAL_DOCUMENTS and item not in historical_states for item in collected)):
        raise ValueError("Invalid document checklist.")
    body["collectedDocuments"] = collected + [
        item for item in historical_states if item not in collected
    ]
    for key, maximum in [("capacity", 10000000), ("contract", MAX_MONEY)]:
        value = data.get(key, 0)
        if type(value) is not int or not 0 <= value <= maximum:
            raise ValueError("Invalid " + key + ".")
        body[key] = value
    for key in ("disunRate", "paidToDisun"):
        value = data.get(key, existing.get(key, 0))
        if type(value) is not int or not 0 <= value <= MAX_MONEY:
            raise ValueError("Invalid " + key + ".")
        body[key] = value
    configured = data.get(
        "disunRateConfigured",
        existing.get("disunRateConfigured", "disunRate" in existing),
    )
    if type(configured) is not bool:
        raise ValueError("Invalid DiSun rate configuration.")
    body["disunRateConfigured"] = configured
    for key in ("payments", "expenses"):
        entries = data.get(key, [])
        if not isinstance(entries, list) or len(entries) > 1000:
            raise ValueError("Invalid transaction list.")
        body[key] = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("Invalid transaction.")
            amount, label, when = (entry.get(k) for k in ("amount", "label", "date"))
            if type(amount) is not int or not 0 < amount <= MAX_MONEY or not isinstance(label, str) or not 1 <= len(label.strip()) <= 180:
                raise ValueError("Enter a description and a positive amount.")
            if not isinstance(when, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", when):
                raise ValueError("Enter a valid transaction date.")
            date.fromisoformat(when)
            body[key].append({"label": label.strip(), "amount": amount, "date": when})
        if sum(entry["amount"] for entry in body[key]) > MAX_MONEY:
            raise ValueError("The total " + key + " amount exceeds the allowed maximum.")
    return body

def _clean_optional_date(value, label):
    if not isinstance(value, str) or len(value) > 10:
        raise ValueError("Enter a valid " + label + ".")
    value = value.strip()
    if not value:
        return ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Enter a valid " + label + ".")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("Enter a valid " + label + ".") from error
    if parsed.isoformat() != value:
        raise ValueError("Enter a valid " + label + ".")
    return value

def client(row):
    body = json.loads(row["body"])
    for field in ("localBody", "buildingNo", "wardNo", "ksebSection", "startDate"):
        body.setdefault(field, "")
    if "completionDate" not in body:
        body["completionDate"] = body.get("endDate", "")
    body.pop("endDate", None)
    has_rate = "disunRate" in body
    configured = body.get("disunRateConfigured")
    body.setdefault("disunRate", 0)
    body.setdefault("paidToDisun", 0)
    if type(configured) is not bool:
        body["disunRateConfigured"] = has_rate
    else:
        body["disunRateConfigured"] = configured
    return {**body, **{key: row[key] for key in ("id", "rev", "created", "updated")}}

def financial_totals(record):
    received = sum(entry["amount"] for entry in record.get("payments", []))
    expenses = sum(entry["amount"] for entry in record.get("expenses", []))
    contract = record.get("contract", 0)
    disun_rate = record.get("disunRate", 0)
    paid_to_disun = record.get("paidToDisun", 0)
    return {
        "received": received,
        "expenses": expenses,
        "outstanding": max(0, contract - received),
        "disunRate": disun_rate,
        "paidToDisun": paid_to_disun,
        "balanceToDisun": disun_rate - paid_to_disun,
        "net": received - disun_rate - expenses,
        "expectedFinalProfit": contract - disun_rate - expenses,
    }

def rupees(paise):
    value = abs(paise)
    return ("-" if paise < 0 else "") + str(value // 100) + "." + str(value % 100).zfill(2)

def safe_filename_component(value, default):
    value = unicodedata.normalize("NFC", str(value or ""))
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", value)
    value = re.sub(r"\s+", "_", value).strip(" ._")
    return value[:80] or default

def _write_xlsx_text(cell, value):
    cell.value = "" if value is None else str(value)
    cell.data_type = "s"
    cell.number_format = "@"
    cell.alignment = Alignment(vertical="top", wrap_text=True)

def _prepare_xlsx_sheet(sheet, title, headers, widths):
    sheet.sheet_view.showGridLines = False
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    title_cell = sheet.cell(1, 1)
    _write_xlsx_text(title_cell, title)
    title_cell.font = Font(name="Aptos Display", size=16, bold=True, color="FFFFFF")
    title_cell.fill = PatternFill("solid", fgColor="083A2B")
    title_cell.alignment = Alignment(vertical="center")
    sheet.row_dimensions[1].height = 30
    for column, header in enumerate(headers, 1):
        cell = sheet.cell(2, column)
        _write_xlsx_text(cell, header)
        cell.font = Font(name="Aptos", size=10, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="287CF6")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.column_dimensions[cell.column_letter].width = widths[column - 1]
    sheet.row_dimensions[2].height = 30
    sheet.freeze_panes = "A3"

def _write_xlsx_row(sheet, row_number, values):
    row_fill = PatternFill("solid", fgColor="F3F7FA" if row_number % 2 else "FFFFFF")
    for column, value in enumerate(values, 1):
        cell = sheet.cell(row_number, column)
        if isinstance(value, (date, datetime)):
            cell.value = value
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            cell.value = value
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        else:
            _write_xlsx_text(cell, value)
        cell.fill = row_fill
        if column == 1:
            cell.font = Font(name="Aptos", size=10, bold=True, color="192335")
        else:
            cell.font = Font(name="Aptos", size=10, color="192335")

def _xlsx_attachment_filenames(filenames):
    names = [str(filename) for filename in filenames]
    value = "\n".join(names)
    if len(value) <= 32767:
        return value

    omission_note = "[One or more filenames omitted: Excel cell limit is 32,767 characters]"
    remaining = 32767 - len(omission_note)
    included = []
    for name in names:
        separator_length = 1 if included else 0
        if len(name) + separator_length > remaining:
            break
        included.append(name)
        remaining -= len(name) + separator_length
    return "\n".join(included + [omission_note])

def _export_date(value):
    if not value:
        return ""
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        return value
    return parsed if parsed.isoformat() == value else value

def _display_date(value):
    if not value:
        return ""
    parsed = _export_date(value)
    return parsed.strftime("%d/%m/%Y") if isinstance(parsed, date) else str(parsed)

def client_export_xlsx(record, attachment_inventory):
    amounts = financial_totals(record)
    rate_configured = record.get("disunRateConfigured", "disunRate" in record)
    payment_status = (
        "No Contract" if not record["contract"] else
        "Paid" if amounts["received"] >= record["contract"] else
        "Partially Paid" if amounts["received"] else "Unpaid"
    )
    workbook = Workbook()
    information = workbook.active
    information.title = "Information"
    financials = workbook.create_sheet("Financials")
    documents = workbook.create_sheet("Documents")
    transactions = workbook.create_sheet("Transactions")

    _prepare_xlsx_sheet(information, "Client Information", ["Field", "Value"], [28, 68])
    information_rows = [
        ("Client name", record["name"]),
        ("Place", record["place"]),
        ("Consumer number", record.get("consumer", "")),
        ("Phone", record.get("phone", "")),
        ("Email ID", record.get("email", "")),
        ("Address", record.get("address", "")),
        ("Local body", record.get("localBody", "")),
        ("Building No.", record.get("buildingNo", "")),
        ("Ward No.", record.get("wardNo", "")),
        ("KSEB Section", record.get("ksebSection", "")),
        ("Plant Capacity (kW)", record["capacity"] / 1000),
        ("Panel", record.get("panel", "")),
        ("Inverter", record.get("inverter", "")),
        ("Start Date", _export_date(record.get("startDate", ""))),
        ("Completion Date", _export_date(record.get("completionDate", record.get("endDate", "")))),
        ("Work stage", record["stage"]),
        ("Notes", record.get("notes", "")),
    ]
    for row_number, values in enumerate(information_rows, 3):
        _write_xlsx_row(information, row_number, values)
        if values[0] == "Plant capacity (kW)":
            information.cell(row_number, 2).number_format = '0.###" kW"'
        if values[0] in ("Start Date", "Completion Date") and isinstance(values[1], date):
            information.cell(row_number, 2).number_format = "dd/mm/yyyy"
    information.auto_filter.ref = f"A2:B{information.max_row}"

    _prepare_xlsx_sheet(financials, "Financial Summary", ["Financial item", "Value"], [34, 30])
    financial_rows = [
        ("Contract value", record["contract"] / 100),
        ("Payment mode", record["mode"]),
        ("Received amount", amounts["received"] / 100),
        ("Outstanding amount", amounts["outstanding"] / 100),
        ("DiSun Rate", amounts["disunRate"] / 100 if rate_configured else "Not configured"),
        ("Paid to DiSun", amounts["paidToDisun"] / 100),
        ("Balance to DiSun", amounts["balanceToDisun"] / 100),
        ("Expenses", amounts["expenses"] / 100),
        ("Profit / loss", amounts["net"] / 100 if rate_configured else "-"),
        ("Expected final profit",
         amounts["expectedFinalProfit"] / 100 if rate_configured else "-"),
        ("Payment status", payment_status),
    ]
    currency_format = '"₹"#,##0.00;[Red]-"₹"#,##0.00'
    for row_number, values in enumerate(financial_rows, 3):
        _write_xlsx_row(financials, row_number, values)
        value_cell = financials.cell(row_number, 2)
        if isinstance(values[1], (int, float)) and not isinstance(values[1], bool):
            value_cell.number_format = currency_format
        if values[0] in ("Profit / loss", "Expected final profit") and isinstance(values[1], (int, float)):
            value_cell.font = Font(
                name="Aptos", size=10,
                color="138B4B" if values[1] > 0 else "C34357" if values[1] < 0 else "192335",
            )
    financials.auto_filter.ref = f"A2:B{financials.max_row}"

    document_headers = [
        "Section", "Document name", "Completion status", "Attachment count", "Attachment filenames",
    ]
    _prepare_xlsx_sheet(documents, "Document Checklist", document_headers, [24, 28, 22, 18, 60])
    completed_documents = set(record.get("collectedDocuments", []))
    for row_number, (section, key) in enumerate(
        ((section, key) for section, section_keys in DOCUMENT_SECTIONS for key in section_keys), 3
    ):
        item = attachment_inventory.get(key, {})
        filenames = item.get("filenames") or []
        is_complete = key in completed_documents
        _write_xlsx_row(documents, row_number, [
            section, DOCUMENT_LABELS.get(key, key), "Complete" if is_complete else "Pending",
            item.get("count", 0), _xlsx_attachment_filenames(filenames),
        ])
        status_cell = documents.cell(row_number, 3)
        status_cell.fill = PatternFill("solid", fgColor="E2F5EA" if is_complete else "FFF1D9")
        status_cell.font = Font(
            name="Aptos", size=10, bold=True, color="0B6646" if is_complete else "835307",
        )
        documents.row_dimensions[row_number].height = max(21, min(75, 18 * max(1, len(filenames))))
    documents.auto_filter.ref = f"A2:E{documents.max_row}"

    transaction_headers = ["Date", "Transaction type", "Description", "Amount", "Payment mode", "Notes"]
    _prepare_xlsx_sheet(transactions, "Transaction History", transaction_headers, [18, 22, 38, 20, 24, 48])
    transaction_rows = []
    for sequence, (key, transaction_type) in enumerate(
        (("payments", "Payment receipt"), ("expenses", "Expense"))
    ):
        for entry in record.get(key, []):
            transaction_date = date.fromisoformat(entry["date"]) if entry.get("date") else None
            transaction_rows.append((
                transaction_date,
                sequence,
                entry.get("label", ""),
                entry["amount"] / 100,
                entry.get("paymentMode", entry.get("mode", "")),
                entry.get("notes", ""),
                transaction_type,
            ))
    transaction_rows.sort(key=lambda item: (
        item[0] is None, item[0] or date.max, item[1],
    ))
    for row_number, item in enumerate(transaction_rows, 3):
        transaction_date, _, description, amount, payment_mode, notes, transaction_type = item
        _write_xlsx_row(transactions, row_number, [
            transaction_date, transaction_type, description, amount, payment_mode, notes,
        ])
        transactions.cell(row_number, 1).number_format = "dd-mmm-yyyy"
        transactions.cell(row_number, 4).number_format = currency_format
    transactions.auto_filter.ref = f"A2:F{max(2, transactions.max_row)}"

    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()

def validate_document(name, content):
    if not isinstance(name, str) or not 1 <= len(name) <= 1024:
        raise ValueError("Invalid document filename.")
    if any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise ValueError("Invalid document filename.")
    safe_name = unicodedata.normalize("NFC", name.replace("\\", "/").rsplit("/", 1)[-1]).strip()
    if not safe_name or len(safe_name) > 180:
        raise ValueError("Invalid document filename.")
    kind = DOCUMENT_TYPES.get(Path(safe_name).suffix.lower())
    if not kind:
        raise ValueError("Upload a PDF, JPEG, PNG, or WebP file.")
    if not isinstance(content, bytes) or not 0 < len(content) <= MAX_DOCUMENT_BYTES:
        raise ValueError("Select a non-empty file of up to 3 MiB.")
    mime, signature = kind
    if not signature(content):
        raise ValueError("The file contents do not match the selected document type.")
    if mime == "application/pdf":
        try:
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted:
                raise ValueError("Encrypted PDFs are not accepted.")
            if len(reader.pages) > 200:
                raise ValueError("This PDF has too many pages.")
            active_markers = ("/JavaScript", "/JS", "/OpenAction", "/AA")
            if any(marker in str(reader.trailer) or marker in str(reader.root_object)
                   for marker in active_markers):
                raise ValueError("PDF active content is not accepted.")
            for page in reader.pages:
                page_obj = page.get_object()
                text = str(page_obj)
                if any(marker in text for marker in active_markers):
                    raise ValueError("PDF active content is not accepted.")
        except ValueError:
            raise
        except (PdfReadError, ValueError, OSError, EOFError, RecursionError):
            raise ValueError("The PDF is malformed or unreadable.")
    else:
        expected_format = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}[mime]
        try:
            with Image.open(BytesIO(content)) as image:
                if image.format != expected_format:
                    raise ValueError("The file contents do not match the selected document type.")
                width, height = image.size
                if width < 1 or height < 1 or width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
                    raise ValueError("This image has unsupported dimensions.")
                if width * height > MAX_IMAGE_PIXELS:
                    raise ValueError("This image is too large to process safely.")
                image.verify()
            with Image.open(BytesIO(content)) as image:
                image.load()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, EOFError):
            raise ValueError("The image is malformed or unreadable.")
    return safe_name, mime

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(25)

    def log_message(self, fmt, *args):
        print("%s %s" % (self.command, args[1] if len(args) > 1 else ""), file=sys.stderr)

    def send(self, status, data=b"", mime="application/json; charset=utf-8", headers=()):
        if isinstance(data, (dict, list)):
            data = json.dumps(data).encode()
        self.send_response(status)
        for key, value in [
            ("Content-Type", mime), ("Content-Length", str(len(data))), ("Cache-Control", "private, no-store"),
            ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
            ("X-Frame-Options", "DENY"),
            ("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"),
            *headers,
        ]:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def error(self, status, message):
        self.close_connection = True
        self.send(status, {"error": message})

    def cookie(self, value, ttl):
        name = "disun" if INSECURE else "__Host-disun"
        secure = "" if INSECURE else "; Secure"
        return ("Set-Cookie", f"{name}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={ttl}{secure}")

    def session(self):
        cookie = SimpleCookie()
        cookie.load(self.headers.get("Cookie", ""))
        token = cookie.get("disun" if INSECURE else "__Host-disun")
        if not token or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token.value):
            return None, None
        digest = hashlib.sha256(token.value.encode()).digest()
        with database() as db:
            row = db.execute("SELECT username FROM sessions WHERE token=%s AND expires>%s", (digest, int(time.time()))).fetchone()
        return (row["username"], digest) if row else (None, None)

    def payload(self):
        if self.headers.get_content_type() != "application/json" or self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            raise ValueError("Invalid request origin or content type.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 4200000:
            raise ValueError("Request exceeds the allowed size.")
        value = json.loads(self.rfile.read(length))
        if not isinstance(value, dict):
            raise ValueError("Expected a JSON object.")
        return value

    def login(self):
        data = self.payload()
        username, password = data.get("username", USERNAME), data.get("password")
        if not isinstance(username, str) or len(username) > 64 or not isinstance(password, str) or len(password) > 256:
            return self.error(400, "Invalid sign-in details.")
        current = int(time.time())
        ip = self.client_address[0]
        with database() as db:
            db.execute("DELETE FROM attempts WHERE expires<=%s", (current,))
            db.execute("INSERT INTO attempts VALUES(%s,1,%s) ON CONFLICT(ip) DO UPDATE SET count=least(100,attempts.count+1)", (ip, current+600))
            attempt = db.execute("SELECT count FROM attempts WHERE ip=%s", (ip,)).fetchone()
            if attempt["count"] > 10:
                return self.error(429, "Too many attempts. Try again in 10 minutes.")
            row = db.execute("SELECT * FROM admins WHERE username=%s", (username,)).fetchone()
        digest = password_hash(password, row["salt"] if row else DUMMY_SALT)
        if not row or not hmac.compare_digest(digest, row["digest"]):
            return self.error(401, "The account or password is incorrect.")
        token = secrets.token_urlsafe(32)
        with database() as db:
            db.execute("DELETE FROM attempts WHERE ip=%s", (ip,))
            db.execute("DELETE FROM sessions WHERE expires<=%s", (current,))
            db.execute("INSERT INTO sessions VALUES(%s,%s,%s)", (hashlib.sha256(token.encode()).digest(), username, current+TTL))
        self.send(200, {"username": username}, headers=[self.cookie(token, TTL)])

    def do_GET(self): self.route()
    def do_HEAD(self): self.route()
    def do_POST(self): self.route()
    def do_PUT(self): self.route()
    def do_DELETE(self): self.route()

    def route(self):
        try:
            self.dispatch()
        except (ValueError, UnicodeError) as exc:
            self.error(400, str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError) else "Invalid request.")
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except psycopg.Error as exc:
            path = urlsplit(self.path).path
            if re.fullmatch(r"/api/clients/[0-9]+/documents", path):
                endpoint = "/api/clients/{id}/documents"
            elif re.fullmatch(r"/api/clients/[0-9]+/export", path):
                endpoint = "/api/clients/{id}/export"
            elif re.fullmatch(r"/api/clients/[0-9]+", path):
                endpoint = "/api/clients/{id}"
            elif re.fullmatch(r"/api/documents/[0-9]+", path):
                endpoint = "/api/documents/{id}"
            elif path in {
                "/api/session", "/api/login", "/api/logout", "/api/clients", "/api/export",
            }:
                endpoint = path
            else:
                endpoint = "<other>"

            method = self.command if self.command in {"GET", "HEAD", "POST", "PUT", "DELETE"} else "OTHER"
            diag = getattr(exc, "diag", None)

            def diagnostic_field(name):
                value = getattr(diag, name, None)
                return value[:128] if isinstance(value, str) and value else None

            sqlstate = getattr(exc, "sqlstate", None)
            print(json.dumps({
                "event": "postgres_error",
                "exception": type(exc).__name__,
                "sqlstate": sqlstate if isinstance(sqlstate, str) else None,
                "method": method,
                "endpoint": endpoint,
                "schema": diagnostic_field("schema_name"),
                "table": diagnostic_field("table_name"),
                "column": diagnostic_field("column_name"),
                "constraint": diagnostic_field("constraint_name"),
            }, separators=(",", ":"), ensure_ascii=True), file=sys.stderr)
            self.error(503, "The database is temporarily unavailable.")

    def dispatch(self):
        path = urlsplit(self.path).path
        method = "GET" if self.command == "HEAD" else self.command
        assets = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript"),
                  "/image-compression.js": ("image-compression.js", "text/javascript"),
                  "/upload-queue.js": ("upload-queue.js", "text/javascript"),
                  "/lucide.js": ("lucide.js", "text/javascript"), "/style.css": ("style.css", "text/css"),
                  "/inter.woff2": ("inter.woff2", "font/woff2"),
                  "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
                  "/favicon.ico": ("favicon.ico", "image/x-icon"),
                  "/favicon-16.png": ("favicon-16.png", "image/png"),
                  "/favicon-32.png": ("favicon-32.png", "image/png"),
                  "/favicon-48.png": ("favicon-48.png", "image/png"),
                  "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
                  "/android-chrome-192.png": ("android-chrome-192.png", "image/png"),
                  "/android-chrome-512.png": ("android-chrome-512.png", "image/png"),
                  "/maskable-icon-512.png": ("maskable-icon-512.png", "image/png"),
                  "/app-icon-1024.png": ("app-icon-1024.png", "image/png")}
        if method == "GET" and path in assets:
            name, mime = assets[path]
            return self.send(200, (ROOT / "static" / name).read_bytes(), mime)
        if method == "POST" and path == "/api/login" and not DATABASE_URL:
            return self.error(503, "Database configuration is missing. Contact the administrator.")
        if method == "POST" and path == "/api/login":
            return self.login()
        username, token = self.session()
        if method == "GET" and path == "/api/session":
            return self.send(200, dict(username=username, default=USERNAME, stages=STAGES, modes=MODES,
                                       documents=DOCUMENT_SECTIONS, preview=False))
        if not username:
            return self.error(401, "Sign in to continue.")
        if method == "POST" and path == "/api/logout":
            self.payload()
            with database() as db:
                db.execute("DELETE FROM sessions WHERE token=%s", (token,))
            return self.send(200, {}, headers=[self.cookie("", 0)])
        if path in ("/api/clients", "/api/export") and method == "GET":
            with database() as db:
                clients = [client(row) for row in db.execute("SELECT * FROM clients ORDER BY updated DESC,id")]
            if path == "/api/clients":
                return self.send(200, clients)
            return self.export(clients)
        match = re.fullmatch(r"/api/clients/([0-9]+)/export", path)
        if match and method == "GET":
            return self.export_client(int(match[1]))
        if path == "/api/clients" and method == "POST":
            data = clean(self.payload())
            stamp = now()
            with database() as db:
                row = db.execute("INSERT INTO clients(created,updated,body) VALUES(%s,%s,%s) RETURNING *",
                                 (stamp, stamp, json.dumps(data))).fetchone()
            return self.send(201, client(row))
        match = re.fullmatch(r"/api/clients/(\d+)(/documents)?", path)
        if match:
            return self.client_route(int(match[1]), bool(match[2]), method)
        match = re.fullmatch(r"/api/documents/(\d+)", path)
        if match and method in ("GET", "DELETE"):
            payload = self.payload() if method == "DELETE" else None
            query = parse_qs(urlsplit(self.path).query)
            requested_client = payload.get("client_id") if payload is not None else (
                query.get("client_id", [None])[0]
            )
            if not isinstance(requested_client, (str, int)) or not str(requested_client).isdigit():
                return self.error(404, "Document not found.")
            with database() as db:
                row = db.execute("SELECT * FROM docs WHERE id=%s", (int(match[1]),)).fetchone()
                if not row or row["client"] != int(requested_client):
                    return self.error(404, "Document not found.")
                if method == "DELETE":
                    db.execute("DELETE FROM docs WHERE id=%s", (row["id"],))
                    db.execute("UPDATE clients SET updated=%s WHERE id=%s", (now(), row["client"]))
            if method == "GET":
                allowed_mimes = {kind[0] for kind in DOCUMENT_TYPES.values()}
                mime = row["mime_type"] if row["mime_type"] in allowed_mimes else None
                if mime is None:
                    try:
                        _, mime = validate_document(row["name"], row["data"])
                    except ValueError:
                        mime = "application/octet-stream"
                disposition = "attachment" if query.get("download") == ["1"] or mime == "application/octet-stream" else "inline"
                return self.send(200, row["data"], mime,
                                 [("Content-Disposition", disposition + "; filename*=UTF-8''" + quote(row["name"], safe=""))])
            return self.send(200, {})
        return self.error(404, "Page not found.")

    def client_route(self, client_id, documents, method):
        data = self.payload() if method in ("POST", "PUT") else None
        with database() as db:
            row = db.execute("SELECT * FROM clients WHERE id=%s", (client_id,)).fetchone()
            if not row:
                return self.error(404, "Client not found.")
            if documents and method == "GET":
                return self.send(200, [dict(doc) for doc in db.execute(
                    "SELECT id,name,COALESCE(size,length(data)) AS size,checklist_key,mime_type,uploaded_at "
                    "FROM docs WHERE client=%s ORDER BY id DESC", (client_id,))])
            if documents and method == "POST":
                checklist_key, encoded = data.get("checklist_key"), data.get("data")
                if checklist_key not in DOCUMENTS or not isinstance(encoded, str):
                    raise ValueError("Invalid document.")
                try:
                    content = base64.b64decode(encoded, validate=True)
                except ValueError:
                    raise ValueError("Invalid document encoding.")
                name, mime = validate_document(data.get("name"), content)
                expected_rev = data.get("rev")
                if type(expected_rev) is not int:
                    raise ValueError("Refresh the client and try the upload again.")
                row = db.execute("SELECT * FROM clients WHERE id=%s FOR UPDATE", (client_id,)).fetchone()
                if row["rev"] != expected_rev:
                    db.rollback()
                    return self.error(409, "This client changed in another session. Refresh and try again.")
                body = json.loads(row["body"])
                collected = body.get("collectedDocuments", [])
                if checklist_key not in collected:
                    collected.append(checklist_key)
                body["collectedDocuments"] = collected
                stamp = now()
                uploaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                try:
                    doc = db.execute(
                        "INSERT INTO docs(client,name,data,checklist_key,mime_type,uploaded_at,size) "
                        "VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                        (client_id, name, content, checklist_key, mime, uploaded_at, len(content)),
                    ).fetchone()
                    change = db.execute(
                        "UPDATE clients SET body=%s,rev=rev+1,updated=%s WHERE id=%s AND rev=%s",
                        (json.dumps(body), stamp, client_id, expected_rev),
                    )
                except Exception:
                    db.rollback()
                    raise
                if not change.rowcount:
                    db.rollback()
                    return self.error(409, "This client changed in another session. Refresh and try again.")
                updated = db.execute("SELECT * FROM clients WHERE id=%s", (client_id,)).fetchone()
                db.commit()
                return self.send(201, {
                    "client": client(updated),
                    "document": {
                        "id": doc["id"], "name": name, "size": len(content),
                        "checklist_key": checklist_key, "mime_type": mime, "uploaded_at": uploaded_at,
                    },
                })
            if not documents and method == "GET":
                return self.send(200, client(row))
            if not documents and method == "PUT":
                existing_stage = json.loads(row["body"]).get("stage")
                existing_body = json.loads(row["body"])
                if type(data.get("rev")) is not int or data["rev"] != row["rev"]:
                    return self.error(409, "This client changed in another session. Refresh and try again.")
                merged = {**existing_body, **data}
                change = db.execute("UPDATE clients SET body=%s,rev=rev+1,updated=%s WHERE id=%s AND rev=%s",
                                    (json.dumps(clean(merged, existing_stage, existing_body)), now(), client_id, data["rev"]))
                if not change.rowcount:
                    return self.error(409, "This client changed in another session. Refresh and try again.")
                row = db.execute("SELECT * FROM clients WHERE id=%s", (client_id,)).fetchone()
                db.commit()
                return self.send(200, client(row))
        return self.error(404, "Page not found.")

    def export(self, clients):
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Client", "Place", "Phone", "Consumer number", "Email", "Address", "Local body",
                         "Building No.", "Ward No.", "Capacity (kW)", "Stage", "Payment mode",
                         "Contract (INR)", "Received (INR)", "Outstanding (INR)", "DiSun Rate (INR)",
                         "DiSun Rate Status", "Paid to DiSun (INR)", "Balance to DiSun (INR)",
                         "Other Expenses (INR)", "Profit / loss (INR)", "Expected final profit (INR)",
                         "Updated", "Archived", "KSEB Section", "Start Date", "Completion Date"])
        def safe(value):
            return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\r", "\n", "\t")) else value
        for c in clients:
            amounts = financial_totals(c)
            writer.writerow([*[safe(c[k]) for k in ("name", "place", "phone", "consumer", "email")],
                             *[safe(c.get(k, "")) for k in ("address", "localBody", "buildingNo", "wardNo")],
                             c["capacity"]/1000, safe(c["stage"]), safe(c["mode"]), rupees(c["contract"]),
                             rupees(amounts["received"]), rupees(amounts["outstanding"]),
                             rupees(amounts["disunRate"]),
                             "Configured" if c.get("disunRateConfigured", "disunRate" in c) else "Not configured",
                             rupees(amounts["paidToDisun"]), rupees(amounts["balanceToDisun"]),
                             rupees(amounts["expenses"]), rupees(amounts["net"]),
                             rupees(amounts["expectedFinalProfit"]),
                             date.fromisoformat(c["updated"][:10]).strftime("%d/%m/%Y"), c["archived"],
                             safe(c.get("ksebSection", "")), safe(_display_date(c.get("startDate", ""))),
                             safe(_display_date(c.get("completionDate", c.get("endDate", ""))))])
        return self.send(200, output.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8",
                         [("Content-Disposition", 'attachment; filename="disun-clients.csv"')])

    def export_client(self, client_id):
        with database() as db:
            row = db.execute("SELECT * FROM clients WHERE id=%s", (client_id,)).fetchone()
            if not row:
                return self.error(404, "Client not found.")
            record = client(row)
            attachment_inventory = {
                item["checklist_key"]: {
                    "count": item["count"],
                    "filenames": item["filenames"],
                }
                for item in db.execute(
                    "SELECT checklist_key,count(*) AS count,"
                    "array_agg(name ORDER BY uploaded_at NULLS LAST,id) AS filenames "
                    "FROM docs WHERE client=%s AND checklist_key = ANY(%s) GROUP BY checklist_key",
                    (client_id, DOCUMENTS),
                )
            }
        content = client_export_xlsx(record, attachment_inventory)
        filename = "{}_{}_{}.xlsx".format(
            safe_filename_component(record.get("name"), "Client"),
            safe_filename_component(record.get("consumer"), "NoConsumer"),
            date.today().isoformat(),
        )
        return self.send(
            200,
            content,
            XLSX_MIME_TYPE,
            [
                ("Content-Disposition", 'attachment; filename="client-export.xlsx"; filename*=UTF-8\'\'' +
                 quote(filename, safe="")),
                ("Vary", "Cookie"),
            ],
        )

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "admin":
        init()
        password = os.environ.get("DISUN_ADMIN_PASSWORD") or getpass.getpass("Account password: ")
        add_admin(sys.argv[2], password)
    elif len(sys.argv) == 2 and sys.argv[1] == "migrate-documents":
        try:
            migrate_documents(
                os.environ.get("DISUN_MIGRATION_DATABASE_URL"),
                os.environ.get("DISUN_MIGRATION_EXPECTED_ENDPOINT"),
                os.environ.get("DISUN_MIGRATION_BLOCKED_ENDPOINTS"),
                os.environ.get("DISUN_MIGRATION_EXPECTED_DATABASE"),
                schema="public",
            )
        except psycopg.Error as exc:
            print(json.dumps({
                "event": "document_migration_failed",
                "exception": type(exc).__name__,
                "sqlstate": getattr(exc, "sqlstate", None),
            }, separators=(",", ":"), ensure_ascii=True), file=sys.stderr)
            raise SystemExit("Document migration failed; see sanitized diagnostic.") from None
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        print("Document metadata migration completed.")
    elif len(sys.argv) == 1:
        init()
        ThreadingHTTPServer((os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "3000"))), Handler).serve_forever()
    else:
        raise SystemExit("Usage: python disun_core.py [admin USERNAME | migrate-documents]")
