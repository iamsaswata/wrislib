from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import hmac
import json
import math
import os
import re
import sys
import zlib
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests

RSMS_BASE_URL = "https://rsms.cwc.gov.in"
RSMS_ADMIN_URL = f"{RSMS_BASE_URL}/admin/"
RSMS_BULLETIN_STORAGE_URL = f"{RSMS_BASE_URL}/admin/storage/bulletins/"
RSMS_SECRET_KEYS_URL = f"{RSMS_ADMIN_URL}get-secret-keys"
RSMS_BULLETIN_PAGE_URL = f"{RSMS_ADMIN_URL}bulletin-report-page"
CWC_LEGACY_ARCHIVE_URL = "https://cwc.gov.in/en/reservoir-level-storage-bulletin"
WAYBACK_AVAILABLE_URL = "https://archive.org/wayback/available"
WAYBACK_WEB_BASE_URL = "https://web.archive.org/web"

BULLETIN_LOG_COLUMNS: tuple[str, ...] = (
    "bulletin_date",
    "source",
    "status",
    "rows",
    "unmatched",
    "http_status",
    "url",
    "error",
    "checked_at",
)

RSMS_TRANSPORT_KEY_B64 = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
RSMS_TRANSPORT_IV_B64 = "MTIzNDU2Nzg5MGFiY2RlZg=="

PARQUET_COLUMNS: tuple[str, ...] = (
    "reservoir_id",
    "reservoir_name",
    "date",
    "level_m",
    "storage_bcm",
    "storage_pct",
    "live_cap_bcm",
    "frl_m",
    "last_year_storage_bcm",
    "normal_10yr_storage_bcm",
    "agency",
    "state",
    "district",
    "basin",
    "sub_basin",
    "latitude",
    "longitude",
    "source",
    "cadence",
    "raw_name",
)

FLOAT_COLUMNS: tuple[str, ...] = (
    "level_m",
    "storage_bcm",
    "storage_pct",
    "live_cap_bcm",
    "frl_m",
    "last_year_storage_bcm",
    "normal_10yr_storage_bcm",
    "latitude",
    "longitude",
)

SOURCE_PRIORITY: dict[str, int] = {
    "rsms_bulletin": 1,
    "cwc_bulletin": 2,
}

STATE_NORMALIZATION_MAP: dict[str, str] = {
    "gujrat": "Gujarat",
    "chattisgarh": "Chhattisgarh",
    "orissa": "Odisha",
    "uttaranchal": "Uttarakhand",
    "ap": "Andhra Pradesh",
    "ap/tg": "Andhra Pradesh",
    "tg": "Telangana",
    "ts": "Telangana",
    "asm": "Assam",
    "as": "Assam",
    "br": "Bihar",
    "bih": "Bihar",
    "chg": "Chhattisgarh",
    "chh": "Chhattisgarh",
    "cg": "Chhattisgarh",
    "goa": "Goa",
    "guj": "Gujarat",
    "gj": "Gujarat",
    "hp": "Himachal Pradesh",
    "jha": "Jharkhand",
    "jh": "Jharkhand",
    "kar": "Karnataka",
    "ka": "Karnataka",
    "ker": "Kerala",
    "krl": "Kerala",
    "kl": "Kerala",
    "mp": "Madhya Pradesh",
    "mah": "Maharashtra",
    "mh": "Maharashtra",
    "meg": "Meghalaya",
    "ml": "Meghalaya",
    "miz": "Mizoram",
    "mz": "Mizoram",
    "nag": "Nagaland",
    "nl": "Nagaland",
    "ori": "Odisha",
    "odi": "Odisha",
    "od": "Odisha",
    "pun": "Punjab",
    "pb": "Punjab",
    "raj": "Rajasthan",
    "rj": "Rajasthan",
    "tn": "Tamil Nadu",
    "trp": "Tripura",
    "tr": "Tripura",
    "up": "Uttar Pradesh",
    "ukh": "Uttarakhand",
    "uk": "Uttarakhand",
    "utk": "Uttarakhand",
    "wb": "West Bengal",
}

NAME_ALIAS_MAP: dict[str, str] = {
    "MACHCHHU": "MACHCHHU I",
    "MACHHU": "MACHCHHU I",
    "MACHHUI": "MACHCHHU I",
    "MACHHUII": "MACHCHHU II",
    "BHIMAUJJANI": "BHIMA UJJAINI",
    "BHIMA": "BHIMA UJJAINI",
    "PANSHETTANAJISAGAR": "PANSHET TANAJISAGAR",
    "MINIMATABANGOIHASDEO": "MINIMATA BANGO",
    "PANCHAT": "PANCHET HILL",
    "KADDAMKNR": "KADDAM",
    "JAKHAM": "JHAKAM",
}

BASIN_CANONICAL_MAP: dict[str, str] = {
    "BARAK & OTHER": "Barak and Others",
    "BARAK AND OTHERS": "Barak and Others",
    "BRAHMANI & BAITARNI": "Brahmani and Baitarni",
    "BRAHMANI AND BAITARNI": "Brahmani and Baitarni",
    "BRAHMAPUTRA": "Brahmaputra",
    "BRAHAMAPUTRA": "Brahmaputra",
    "CAUVERY": "Cauvery",
    "EAST FLOWING RIVERS BETWEEN MAHANADI & PENNAR": "East flowing rivers between Mahanadi and Pennar",
    "EAST FLOWING RIVERS BETWEEN MAHANADI AND PENNAR": "East flowing rivers between Mahanadi and Pennar",
    "EAST FLOWING RIVERS BETWEEN PENNAR & KANYAKUMARI": "East flowing rivers between Pennar and Kanyakumari",
    "EAST FLOWING RIVERS BETWEEN PENNAR AND KANYAKUMARI": "East flowing rivers between Pennar and Kanyakumari",
    "GANGA": "Ganga",
    "GODAVARI": "Godavari",
    "INDUS": "Indus (Up to border)",
    "INDUS (UP TO BORDER)": "Indus (Up to border)",
    "KRISHNA": "Krishna",
    "MAHANADI": "Mahanadi",
    "MAHI": "Mahi",
    "NARMADA": "Narmada",
    "PENNAR": "Pennar",
    "SABARMATI": "Sabarmati",
    "SUBARNAREKHA": "Subarnarekha",
    "SUBERNAREKHA": "Subarnarekha",
    "TAPI": "Tapi",
    "WEST FLOWING RIVERS FROM TADRI TO KANYAKUMARI": "West flowing rivers from Tadri to Kanyakumari",
    "WEST FLOWING RIVERS FROM TAPI TO TADRI": "West flowing rivers from Tapi to Tadri",
    "WEST FLOWING RIVERS OF KUTCH AND SAURASHTRA INCLUDING LUNI": "West flowing rivers of Kutch and Saurashtra including Luni",
}

ROMAN_NUMERAL_TOKENS: frozenset[str] = frozenset({"I", "II", "III", "IV", "V"})
PDF_DELIMITERS: frozenset[int] = frozenset(b" \t\r\n\x0c()<>[]{}/%")
DOT_DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
ANY_DATE_RE = re.compile(r"^(\d{2})[.\-/](\d{2})[.\-/](\d{4})$")
FILENAME_DATE_RE = re.compile(r"(\d{2})[.\-_](\d{2})[.\-_](20\d{2})")
COMPACT_DATE_RE = re.compile(r"(\d{2})(\d{2})(20\d{2})")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
TRAILING_BASIN_RE = re.compile(r"\s+basin$", re.IGNORECASE)
PAREN_RE = re.compile(r"\([^)]*\)")
FOOTNOTE_TAIL_RE = re.compile(r"[\s*$#@]+$")
MISSING_NUMERIC_TOKENS: frozenset[str] = frozenset(
    {"", "-", "--", "NA", "N/A", "NR", "NULL", "NONE"}
)


class GeoBlockError(RuntimeError):
    pass


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        num = float(val)
        return num if math.isfinite(num) else None
    text = str(val).strip()
    if text.upper() in MISSING_NUMERIC_TOKENS:
        return None
    try:
        num = float(text)
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def _norm_key(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "", text.upper())


def _normalize_raw_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", name.strip())
    key = _norm_key(cleaned)
    if key in NAME_ALIAS_MAP:
        return NAME_ALIAS_MAP[key]
    return cleaned


def _normalize_state(state: str | None) -> str | None:
    if not state:
        return None
    cleaned = FOOTNOTE_TAIL_RE.sub("", re.sub(r"\s+", " ", state.strip()))
    if not cleaned:
        return None
    mapped = STATE_NORMALIZATION_MAP.get(cleaned.lower())
    if mapped:
        return mapped
    return cleaned


def _normalize_basin(basin: str | None) -> str | None:
    if not basin:
        return None
    cleaned = TRAILING_BASIN_RE.sub("", re.sub(r"\s+", " ", basin.strip())).strip()
    if not cleaned:
        return None
    mapped = BASIN_CANONICAL_MAP.get(cleaned.upper())
    if mapped:
        return mapped
    return cleaned


def _format_display_name(raw: str) -> str:
    tokens = re.sub(r"\s+", " ", raw.strip()).split(" ")
    formatted: list[str] = []
    for token in tokens:
        upper = token.upper()
        if upper in ROMAN_NUMERAL_TOKENS or (len(token) <= 3 and "." in token):
            formatted.append(upper)
        elif "-" in token:
            parts = [
                p.upper() if p.upper() in ROMAN_NUMERAL_TOKENS else p.capitalize()
                for p in token.split("-")
            ]
            formatted.append("-".join(parts))
        else:
            formatted.append(token.capitalize())
    return " ".join(formatted)


def _parse_iso_date(text: str | None) -> str | None:
    if not text:
        return None
    stripped = text.strip()
    if ISO_DATE_RE.match(stripped):
        return stripped
    match = ANY_DATE_RE.match(stripped)
    if match:
        day, month, year = match.groups()
        return f"{year}-{month}-{day}"
    for fmt in ("%d %B, %Y", "%d %B %Y", "%d %b, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(stripped, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _date_from_filename_or_text(text: str) -> str | None:
    match = FILENAME_DATE_RE.search(text)
    if match:
        day, month, year = match.groups()
        if 1 <= int(month) <= 12 and 1 <= int(day) <= 31:
            return f"{year}-{month}-{day}"
    match_compact = COMPACT_DATE_RE.search(text)
    if match_compact:
        day, month, year = match_compact.groups()
        if 1 <= int(month) <= 12 and 1 <= int(day) <= 31:
            return f"{year}-{month}-{day}"
    return None


def _parse_pdf_objects(raw: bytes) -> dict[int, bytes]:
    objs: dict[int, bytes] = {}
    for match in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)endobj", raw, re.S):
        objs[int(match.group(1))] = match.group(2)

    for body in list(objs.values()):
        if not re.search(rb"/Type\s*/ObjStm\b", body):
            continue
        first_m = re.search(rb"/First\s+(\d+)", body)
        count_m = re.search(rb"/N\s+(\d+)", body)
        stream_m = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
        if not (first_m and count_m and stream_m):
            continue
        first = int(first_m.group(1))
        count = int(count_m.group(1))
        try:
            decoded = zlib.decompress(stream_m.group(1))
        except zlib.error:
            continue
        header_tokens = decoded[:first].decode("latin1", errors="ignore").split()
        pair_count = min(count, len(header_tokens) // 2)
        pairs: list[tuple[int, int]] = []
        for idx in range(pair_count):
            try:
                pairs.append(
                    (int(header_tokens[2 * idx]), int(header_tokens[2 * idx + 1]))
                )
            except ValueError:
                break
        for idx, (sub_oid, offset) in enumerate(pairs):
            start = first + offset
            end = first + pairs[idx + 1][1] if idx + 1 < len(pairs) else len(decoded)
            objs[sub_oid] = decoded[start:end]

    return objs


def _decompress_stream(body: bytes) -> bytes | None:
    stream_m = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
    if not stream_m:
        return None
    data = stream_m.group(1)
    try:
        return zlib.decompress(data)
    except zlib.error:
        return data


def _unescape_pdf_bytes(raw_lit: bytes) -> bytes:
    out = bytearray()
    i = 0
    n = len(raw_lit)
    while i < n:
        if raw_lit[i] == 92 and i + 1 < n:
            nxt = raw_lit[i + 1]
            if nxt == 110:
                out.append(10)
                i += 2
            elif nxt == 114:
                out.append(13)
                i += 2
            elif nxt == 116:
                out.append(9)
                i += 2
            elif nxt == 98:
                out.append(8)
                i += 2
            elif nxt == 102:
                out.append(12)
                i += 2
            elif nxt in (40, 41, 92):
                out.append(nxt)
                i += 2
            elif 48 <= nxt <= 55:
                oct_bytes = bytes([nxt])
                j = i + 2
                while j < n and len(oct_bytes) < 3 and 48 <= raw_lit[j] <= 55:
                    oct_bytes += bytes([raw_lit[j]])
                    j += 1
                out.append(int(oct_bytes, 8) & 0xFF)
                i = j
            elif nxt in (10, 13):
                i += 2
                if nxt == 13 and i < n and raw_lit[i] == 10:
                    i += 1
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(raw_lit[i])
            i += 1
    return bytes(out)


def _decode_pdf_literal(raw_lit: bytes) -> str:
    unescaped = _unescape_pdf_bytes(raw_lit)
    if len(unescaped) >= 2 and len(unescaped) % 2 == 0 and unescaped[0] == 0:
        try:
            return unescaped.decode("utf-16-be")
        except UnicodeDecodeError:
            pass
    if unescaped.startswith(b"\xfe\xff"):
        try:
            return unescaped[2:].decode("utf-16-be")
        except UnicodeDecodeError:
            pass
    return unescaped.decode("latin1", errors="replace")


def _decode_pdf_hex(raw_hex: bytes) -> str:
    cleaned = re.sub(rb"\s+", b"", raw_hex)
    if not cleaned:
        return ""
    if len(cleaned) % 2 == 1:
        cleaned += b"0"
    try:
        raw_bytes = bytes.fromhex(cleaned.decode("ascii"))
    except ValueError:
        return ""
    if len(raw_bytes) >= 2 and len(raw_bytes) % 2 == 0 and raw_bytes[0] == 0:
        try:
            return raw_bytes.decode("utf-16-be")
        except UnicodeDecodeError:
            pass
    if raw_bytes.startswith(b"\xfe\xff"):
        try:
            return raw_bytes[2:].decode("utf-16-be")
        except UnicodeDecodeError:
            pass
    return raw_bytes.decode("latin1", errors="replace")


def _tokenize_bt_block(block: bytes) -> list[tuple[float, float, str]]:
    items: list[tuple[float, float, str]] = []
    x = 0.0
    y = 0.0
    leading = 0.0
    nums: list[float] = []
    arr: list[str] | None = None
    cur_lit: str | None = None
    i = 0
    n = len(block)

    while i < n:
        ch = block[i]
        if ch in (9, 10, 12, 13, 32):
            i += 1
        elif ch == 37:
            while i < n and block[i] not in (10, 13):
                i += 1
        elif ch == 40:
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if block[j] == 92:
                    j += 2
                    continue
                if block[j] == 40:
                    depth += 1
                elif block[j] == 41:
                    depth -= 1
                j += 1
            text = _decode_pdf_literal(block[i + 1 : j - 1])
            if arr is not None:
                arr.append(text)
            else:
                cur_lit = text
            i = j
        elif ch == 91:
            arr = []
            i += 1
        elif ch == 93:
            cur_lit = "".join(arr) if arr is not None else ""
            arr = None
            i += 1
        elif ch == 60:
            if i + 1 < n and block[i + 1] == 60:
                i += 2
            else:
                j = block.find(b">", i + 1)
                if j < 0:
                    break
                text = _decode_pdf_hex(block[i + 1 : j])
                if arr is not None:
                    arr.append(text)
                else:
                    cur_lit = text
                i = j + 1
        elif ch == 47:
            j = i + 1
            while j < n and block[j] not in PDF_DELIMITERS:
                j += 1
            i = j
        elif ch in PDF_DELIMITERS:
            i += 1
        else:
            j = i
            while j < n and block[j] not in PDF_DELIMITERS:
                j += 1
            tok = block[i:j]
            i = j
            if arr is not None:
                continue
            try:
                nums.append(float(tok))
                continue
            except ValueError:
                pass
            if tok == b"Tm" and len(nums) >= 6:
                x = nums[-2]
                y = nums[-1]
                nums.clear()
            elif tok == b"Td" and len(nums) >= 2:
                x += nums[-2]
                y += nums[-1]
                nums.clear()
            elif tok == b"TD" and len(nums) >= 2:
                x += nums[-2]
                y += nums[-1]
                leading = -nums[-1]
                nums.clear()
            elif tok == b"TL" and len(nums) >= 1:
                leading = nums[-1]
                nums.clear()
            elif tok == b"T*":
                y -= leading
                nums.clear()
            elif tok in (b"Tj", b"TJ"):
                if cur_lit is not None and cur_lit.strip():
                    items.append((round(y, 1), round(x, 1), cur_lit.strip()))
                cur_lit = None
                nums.clear()
            elif tok in (b"'", b'"'):
                y -= leading
                if cur_lit is not None and cur_lit.strip():
                    items.append((round(y, 1), round(x, 1), cur_lit.strip()))
                cur_lit = None
                nums.clear()
            else:
                nums.clear()

    return items


def _collect_page_order(objs: dict[int, bytes]) -> list[tuple[int, bytes]]:
    page_dict: dict[int, bytes] = {}
    pages_nodes: dict[int, bytes] = {}
    for oid, body in objs.items():
        if re.search(rb"/Type\s*/Pages\b", body):
            pages_nodes[oid] = body
        elif re.search(rb"/Type\s*/Page\b", body):
            page_dict[oid] = body

    root_pages: list[int] = [
        oid
        for oid, body in pages_nodes.items()
        if not re.search(rb"/Parent\s+\d+\s+\d+\s+R", body)
    ]

    ordered: list[tuple[int, bytes]] = []
    visited: set[int] = set()

    def walk(node_id: int) -> None:
        if node_id in visited:
            return
        visited.add(node_id)
        if node_id in page_dict:
            ordered.append((node_id, page_dict[node_id]))
            return
        body = pages_nodes.get(node_id)
        if not body:
            return
        kids_m = re.search(rb"/Kids\s*\[(.*?)\]", body, re.S)
        if not kids_m:
            return
        for kid_str in re.findall(rb"(\d+)\s+\d+\s+R", kids_m.group(1)):
            walk(int(kid_str))

    for root_id in sorted(root_pages):
        walk(root_id)

    if len(ordered) == len(page_dict) and ordered:
        return ordered
    return sorted(page_dict.items(), key=lambda pair: pair[0])


def _extract_pdf_pages(pdf_bytes: bytes) -> list[dict[str, Any]]:
    objs = _parse_pdf_objects(pdf_bytes)
    page_objs = _collect_page_order(objs)

    pages_data: list[dict[str, Any]] = []
    for p_idx, (_, p_body) in enumerate(page_objs, 1):
        c_ids: list[int] = []
        cm_arr = re.search(rb"/Contents\s*\[(.*?)\]", p_body, re.S)
        if cm_arr:
            c_ids = [
                int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", cm_arr.group(1))
            ]
        else:
            cm_single = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", p_body)
            if cm_single:
                c_ids = [int(cm_single.group(1))]

        items: list[tuple[float, float, str]] = []
        for cid in c_ids:
            decoded = _decompress_stream(objs.get(cid, b""))
            if not decoded:
                continue
            for bt_match in re.finditer(rb"\bBT\b(.*?)\bET\b", decoded, re.S):
                items.extend(_tokenize_bt_block(bt_match.group(1)))

        rows_by_y: dict[float, list[tuple[float, str]]] = {}
        for iy, ix, val in items:
            matched_y = next(
                (ky for ky in rows_by_y if abs(ky - iy) <= 2.5),
                None,
            )
            if matched_y is None:
                rows_by_y[iy] = [(ix, val)]
            else:
                rows_by_y[matched_y].append((ix, val))

        lines: list[dict[str, Any]] = []
        for ky in sorted(rows_by_y.keys(), reverse=True):
            cells = sorted(rows_by_y[ky], key=lambda item: item[0])
            lines.append(
                {
                    "y": ky,
                    "cells": cells,
                    "text": " | ".join(cell[1] for cell in cells),
                }
            )
        pages_data.append({"page": p_idx, "lines": lines})

    return pages_data


def _find_weekly_table_pages(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    target_pages: list[dict[str, Any]] = []
    for page in pages:
        header_text = " ".join(line["text"] for line in page["lines"][:4]).upper()
        if (
            "WEEKLY REPORT OF" in header_text
            and "IMPORTANT RESERVOIRS OF INDIA" in header_text
            and "REGION/STATE WISE" not in header_text
        ):
            target_pages.append(page)
    return target_pages


def _extract_header_report_date(target_pages: list[dict[str, Any]]) -> str | None:
    for page in target_pages:
        for line in page["lines"][:5]:
            for _, cell_text in line["cells"]:
                iso = _parse_iso_date(cell_text) or _date_from_filename_or_text(
                    cell_text
                )
                if iso:
                    return iso
    return None


def _parse_mpdf_weekly_pages(
    target_pages: list[dict[str, Any]],
    report_date: str | None,
    source_label: str,
) -> list[dict[str, Any]]:
    bulletin_date = _parse_iso_date(report_date) or _extract_header_report_date(
        target_pages
    )
    records: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for page in target_pages:
        for line in page["lines"]:
            cells: list[tuple[float, str]] = line["cells"]
            texts = [cell[1] for cell in cells]
            if not texts:
                continue
            joined = " ".join(texts)
            if any(
                marker in joined
                for marker in (
                    "WEEKLY REPORT OF",
                    "BENEFITS",
                    "FRL",
                    "LIVE CAP",
                    "S. NO",
                    "Total",
                    "TOTAL",
                )
            ):
                if joined.startswith("TOTAL") or "TOTAL FOR" in joined:
                    current = None
                continue

            date_idx = next(
                (i for i, token in enumerate(texts) if ANY_DATE_RE.match(token)),
                None,
            )

            if date_idx is not None and re.match(r"^\d+$", texts[0]):
                before_date = cells[:date_idx]
                after_date = texts[date_idx + 1 :]

                left_nums: list[tuple[float, str]] = []
                name_state_cells: list[tuple[float, str]] = []
                for ix, val in before_date[1:]:
                    if NUM_RE.match(val):
                        left_nums.append((ix, val))
                    else:
                        name_state_cells.append((ix, val))

                name_parts = [val for ix, val in name_state_cells if ix < 80.0]
                state_parts = [
                    val for ix, val in name_state_cells if 80.0 <= ix < 118.0
                ]

                frl_m = _to_float(left_nums[2][1]) if len(left_nums) > 2 else None
                live_cap_bcm = (
                    _to_float(left_nums[3][1]) if len(left_nums) > 3 else None
                )

                after_vals = [_to_float(val) for val in after_date]
                while len(after_vals) < 10:
                    after_vals.append(None)

                obs_iso = _parse_iso_date(texts[date_idx])
                row_date = (
                    (bulletin_date or obs_iso)
                    if source_label == "cwc_bulletin"
                    else (obs_iso or bulletin_date)
                )
                raw_name = " ".join(name_parts).strip()
                raw_state = " ".join(state_parts).strip()

                rec: dict[str, Any] = {
                    "rsms_name": raw_name,
                    "raw_name": raw_name,
                    "state": raw_state,
                    "frl_m": frl_m,
                    "live_cap_bcm": live_cap_bcm,
                    "date": row_date,
                    "level_m": after_vals[0],
                    "storage_bcm": after_vals[1],
                    "storage_pct": after_vals[2],
                    "last_year_level_m": after_vals[3],
                    "last_year_storage_bcm": after_vals[4],
                    "normal_10yr_storage_bcm": after_vals[6],
                    "source": source_label,
                    "cadence": "weekly",
                }
                records.append(rec)
                current = rec
            elif current is not None:
                if len(cells) <= 3:
                    for ix, val in cells:
                        if val.startswith("Page") or NUM_RE.match(val):
                            continue
                        if ix < 80.0:
                            updated = (current["rsms_name"] + " " + val).strip()
                            current["rsms_name"] = updated
                            current["raw_name"] = updated
                        elif 80.0 <= ix < 118.0:
                            current["state"] = (current["state"] + " " + val).strip()

    for rec in records:
        rec["raw_name"] = rec["raw_name"].strip()
        rec["rsms_name"] = _normalize_raw_name(rec["rsms_name"])
        rec["state"] = _normalize_state(rec["state"]) or ""

    return records


def _parse_legacy_landscape_pages(
    target_pages: list[dict[str, Any]],
    report_date: str | None,
) -> list[dict[str, Any]]:
    bulletin_date = _parse_iso_date(report_date) or _extract_header_report_date(
        target_pages
    )
    records: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for page in target_pages:
        for line in page["lines"]:
            cells: list[tuple[float, str]] = line["cells"]
            texts = [cell[1] for cell in cells]
            if not texts:
                continue
            joined = " ".join(texts)
            if any(
                marker in joined
                for marker in (
                    "WEEKLY REPORT OF",
                    "WEEK ENDING",
                    "BENEFITS",
                    "FRL (MTS",
                    "LIVE CAP",
                    "S.NO",
                    "TOTAL FOR",
                    "PERCENTAGE",
                    "HYDRO-ELECTRIC",
                    "Director",
                    "W. M.",
                )
            ):
                if "TOTAL FOR" in joined or "PERCENTAGE" in joined:
                    current = None
                continue

            date_idx = next(
                (i for i, token in enumerate(texts) if ANY_DATE_RE.match(token)),
                None,
            )

            if date_idx is not None and re.match(r"^\d+$", texts[0]):
                before_date = cells[:date_idx]
                after_date = texts[date_idx + 1 :]

                name_parts = [
                    val for ix, val in before_date if 115.0 <= ix < 205.0
                ]
                state_parts = [
                    val for ix, val in before_date if 205.0 <= ix < 236.0
                ]
                left_nums = [
                    (ix, val)
                    for ix, val in before_date
                    if ix >= 280.0 and NUM_RE.match(val)
                ]

                frl_m = _to_float(left_nums[-2][1]) if len(left_nums) >= 2 else None
                live_cap_bcm = (
                    _to_float(left_nums[-1][1]) if len(left_nums) >= 1 else None
                )

                after_vals = [_to_float(val) for val in after_date]
                while len(after_vals) < 10:
                    after_vals.append(None)

                obs_iso = _parse_iso_date(texts[date_idx])
                row_date = bulletin_date or obs_iso
                raw_name = " ".join(name_parts).strip()
                raw_state = " ".join(state_parts).strip()

                rec: dict[str, Any] = {
                    "rsms_name": raw_name,
                    "raw_name": raw_name,
                    "state": raw_state,
                    "frl_m": frl_m,
                    "live_cap_bcm": live_cap_bcm,
                    "date": row_date,
                    "level_m": after_vals[0],
                    "storage_bcm": after_vals[1],
                    "storage_pct": after_vals[2],
                    "last_year_level_m": after_vals[3],
                    "last_year_storage_bcm": after_vals[4],
                    "normal_10yr_storage_bcm": after_vals[6],
                    "source": "cwc_bulletin",
                    "cadence": "weekly",
                }
                records.append(rec)
                current = rec
            elif current is not None:
                if len(cells) <= 2 and all(115.0 <= ix < 236.0 for ix, _ in cells):
                    for ix, val in cells:
                        if NUM_RE.match(val):
                            continue
                        if 115.0 <= ix < 205.0:
                            updated = (current["rsms_name"] + " " + val).strip()
                            current["rsms_name"] = updated
                            current["raw_name"] = updated
                        elif 205.0 <= ix < 236.0:
                            current["state"] = (current["state"] + " " + val).strip()

    for rec in records:
        rec["raw_name"] = rec["raw_name"].strip()
        rec["rsms_name"] = _normalize_raw_name(rec["rsms_name"])
        rec["state"] = _normalize_state(rec["state"]) or ""

    return records


def _is_legacy_landscape_layout(target_pages: list[dict[str, Any]]) -> bool:
    for page in target_pages:
        for line in page["lines"]:
            for ix, val in line["cells"]:
                if val.upper() == "BASIN" and 220.0 <= ix <= 280.0:
                    return True
                if ANY_DATE_RE.match(val) and ix >= 350.0:
                    return True
    return False


def parse_rsms_bulletin_pdf(
    pdf_bytes: bytes,
    report_date: str | None = None,
) -> list[dict[str, Any]]:
    pages = _extract_pdf_pages(pdf_bytes)
    target_pages = _find_weekly_table_pages(pages)
    if not target_pages:
        return []
    return _parse_mpdf_weekly_pages(
        target_pages,
        report_date=report_date,
        source_label="rsms_bulletin",
    )


def parse_cwc_bulletin_pdf(
    pdf_bytes: bytes,
    report_date: str | None = None,
) -> list[dict[str, Any]]:
    pages = _extract_pdf_pages(pdf_bytes)
    target_pages = _find_weekly_table_pages(pages)
    if not target_pages:
        return []
    if _is_legacy_landscape_layout(target_pages):
        return _parse_legacy_landscape_pages(target_pages, report_date=report_date)
    return _parse_mpdf_weekly_pages(
        target_pages,
        report_date=report_date,
        source_label="cwc_bulletin",
    )


def _load_crosswalk_entries(crosswalk_path: Path) -> list[dict[str, Any]]:
    payload = json.loads(crosswalk_path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        raw_entries = payload
    elif isinstance(payload, dict) and "unified_crosswalk_178" in payload:
        raw_entries = payload["unified_crosswalk_178"]
    elif isinstance(payload, dict) and "reservoirs" in payload:
        raw_entries = payload["reservoirs"]
    else:
        raise ValueError(f"Unsupported crosswalk format in {crosswalk_path}")

    entries: list[dict[str, Any]] = []
    for item in raw_entries:
        reservoir_id = str(
            item.get("reservoir_id") or item.get("nrld_id") or ""
        ).strip()
        if not reservoir_id:
            continue
        rsms_name = str(
            item.get("rsms_name") or item.get("canonical_name") or item.get("name") or ""
        ).strip()
        display_name = str(
            item.get("name") or _format_display_name(rsms_name)
        ).strip()
        basin_raw = (
            item.get("basin") or item.get("basin_rsms") or item.get("basin_wris")
        )
        entries.append(
            {
                "reservoir_id": reservoir_id,
                "reservoir_name": display_name,
                "rsms_name": rsms_name,
                "wris_name": item.get("wris_name"),
                "aliases": list(item.get("aliases") or []),
                "state": _normalize_state(item.get("state")),
                "district": (
                    str(item["district"]).strip()
                    if item.get("district") is not None and str(item["district"]).strip()
                    else None
                ),
                "basin": _normalize_basin(basin_raw),
                "sub_basin": (
                    str(item["sub_basin"]).strip()
                    if item.get("sub_basin") is not None and str(item["sub_basin"]).strip()
                    else None
                ),
                "latitude": _to_float(item.get("latitude")),
                "longitude": _to_float(item.get("longitude")),
                "frl_m": _to_float(item.get("frl_m")),
                "live_cap_bcm": _to_float(item.get("live_cap_bcm")),
            }
        )
    return entries


def _build_crosswalk_index(
    entries: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_id: dict[str, dict[str, Any]] = {}
    by_norm: dict[str, dict[str, Any]] = {}

    for entry in entries:
        by_id[entry["reservoir_id"]] = entry
        candidates = [entry["rsms_name"], entry["reservoir_name"]]
        if entry.get("wris_name"):
            candidates.append(str(entry["wris_name"]))
        candidates.extend(str(a) for a in entry.get("aliases", []))

        for cand in candidates:
            key = _norm_key(cand)
            if key and key not in by_norm:
                by_norm[key] = entry
            stripped = PAREN_RE.sub("", cand).strip()
            skey = _norm_key(stripped)
            if skey and skey not in by_norm:
                by_norm[skey] = entry

    return by_id, by_norm


def _resolve_crosswalk_entry(
    record: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
    by_norm: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    for id_key in ("reservoir_id", "reservoir_unique_id", "nrld_id"):
        rid = str(record.get(id_key) or "").strip()
        if rid and rid in by_id:
            return by_id[rid]

    for name_key in ("rsms_name", "raw_name", "reservoir_name"):
        raw = str(record.get(name_key) or "").strip()
        if not raw:
            continue
        norm_full = _norm_key(raw)
        alias_target = NAME_ALIAS_MAP.get(norm_full)
        if alias_target:
            found = by_norm.get(_norm_key(alias_target))
            if found:
                return found
        if norm_full in by_norm:
            return by_norm[norm_full]
        stripped = PAREN_RE.sub("", raw).strip()
        norm_stripped = _norm_key(stripped)
        alias_stripped = NAME_ALIAS_MAP.get(norm_stripped)
        if alias_stripped:
            found = by_norm.get(_norm_key(alias_stripped))
            if found:
                return found
        if norm_stripped in by_norm:
            return by_norm[norm_stripped]

    return None


def _normalize_record_for_parquet(
    record: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
    by_norm: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, str | None]:
    raw_name = str(
        record.get("raw_name")
        or record.get("rsms_name")
        or record.get("reservoir_name")
        or ""
    ).strip()
    date_iso = _parse_iso_date(
        str(record.get("date") or record.get("observation_date") or "")
    )
    if not raw_name or not date_iso:
        return None, raw_name or None

    cw_entry = _resolve_crosswalk_entry(record, by_id, by_norm)
    if cw_entry is None:
        return None, raw_name

    level_m = _to_float(
        record.get("level_m")
        if "level_m" in record
        else record.get("current_level_m")
    )
    storage_bcm = _to_float(
        record.get("storage_bcm")
        if "storage_bcm" in record
        else record.get("current_live_storage_bcm")
    )
    storage_pct = _to_float(
        record.get("storage_pct")
        if "storage_pct" in record
        else record.get("current_storage_pct_of_frl")
    )
    live_cap_bcm = (
        cw_entry["live_cap_bcm"]
        if cw_entry["live_cap_bcm"] is not None
        else _to_float(
            record.get("live_cap_bcm")
            if "live_cap_bcm" in record
            else record.get("live_cap_at_frl_bcm")
        )
    )
    frl_m = (
        cw_entry["frl_m"]
        if cw_entry["frl_m"] is not None
        else _to_float(record.get("frl_m"))
    )
    if (
        storage_pct is None
        and storage_bcm is not None
        and live_cap_bcm is not None
        and live_cap_bcm > 0.0
    ):
        storage_pct = round(100.0 * storage_bcm / live_cap_bcm, 2)

    last_year_storage_bcm = _to_float(
        record.get("last_year_storage_bcm")
        if "last_year_storage_bcm" in record
        else record.get("last_year_live_storage_bcm")
    )
    normal_10yr_storage_bcm = _to_float(
        record.get("normal_10yr_storage_bcm")
        if "normal_10yr_storage_bcm" in record
        else record.get("normal_10yr_avg_storage_bcm")
    )
    source = str(record.get("source") or "rsms_bulletin").strip()
    cadence = str(record.get("cadence") or "weekly").strip()
    agency = str(record.get("agency") or "CWC").strip()

    row: dict[str, Any] = {
        "reservoir_id": cw_entry["reservoir_id"],
        "reservoir_name": cw_entry["reservoir_name"],
        "date": date_iso,
        "level_m": level_m,
        "storage_bcm": storage_bcm,
        "storage_pct": storage_pct,
        "live_cap_bcm": live_cap_bcm,
        "frl_m": frl_m,
        "last_year_storage_bcm": last_year_storage_bcm,
        "normal_10yr_storage_bcm": normal_10yr_storage_bcm,
        "agency": agency,
        "state": cw_entry["state"] or _normalize_state(record.get("state")),
        "district": cw_entry["district"] or record.get("district"),
        "basin": cw_entry["basin"] or _normalize_basin(record.get("basin")),
        "sub_basin": cw_entry["sub_basin"] or record.get("sub_basin"),
        "latitude": (
            cw_entry["latitude"]
            if cw_entry["latitude"] is not None
            else _to_float(record.get("latitude"))
        ),
        "longitude": (
            cw_entry["longitude"]
            if cw_entry["longitude"] is not None
            else _to_float(record.get("longitude"))
        ),
        "source": source,
        "cadence": cadence,
        "raw_name": raw_name,
    }
    return row, None


def _find_unmatched_names(
    records: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]],
    by_norm: dict[str, dict[str, Any]],
) -> list[str]:
    unmatched: set[str] = set()
    for rec in records:
        row, missed = _normalize_record_for_parquet(rec, by_id, by_norm)
        if row is None and missed:
            unmatched.add(missed)
    return sorted(unmatched)


def _validate_iso_date(value: str, label: str) -> str:
    cleaned = value.strip()
    if not ISO_DATE_RE.match(cleaned):
        raise ValueError(f"Invalid {label} date (expected YYYY-MM-DD): {value}")
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"Invalid {label} date: {value}") from exc
    return cleaned


def prepare_normalized_rows(
    records: list[dict[str, Any]],
    crosswalk_path: str | Path,
) -> tuple[list[dict[str, Any]], list[str]]:
    entries = _load_crosswalk_entries(Path(crosswalk_path))
    by_id, by_norm = _build_crosswalk_index(entries)

    deduped: dict[tuple[str, str], dict[str, Any]] = {}
    unmatched: list[str] = []

    for rec in records:
        row, missed = _normalize_record_for_parquet(rec, by_id, by_norm)
        if row is None:
            if missed:
                unmatched.append(missed)
            continue
        key = (row["reservoir_id"], row["date"])
        existing = deduped.get(key)
        if existing is None:
            deduped[key] = row
        else:
            new_prio = SOURCE_PRIORITY.get(row["source"], 99)
            old_prio = SOURCE_PRIORITY.get(existing["source"], 99)
            if new_prio < old_prio:
                deduped[key] = row
            elif new_prio == old_prio:
                new_non_null = sum(row[c] is not None for c in FLOAT_COLUMNS)
                old_non_null = sum(existing[c] is not None for c in FLOAT_COLUMNS)
                if new_non_null >= old_non_null:
                    deduped[key] = row

    ordered_rows = [
        deduped[k] for k in sorted(deduped.keys(), key=lambda pair: (pair[1], pair[0]))
    ]
    return ordered_rows, sorted(set(unmatched))


def build_parquet_from_records(
    records: list[dict[str, Any]],
    crosswalk_path: str | Path,
    output_path: str | Path,
    compression: str = "zstd",
) -> dict[str, Any]:
    import pandas as pd

    ordered_rows, unmatched = prepare_normalized_rows(records, crosswalk_path)
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    df = pd.DataFrame(ordered_rows, columns=list(PARQUET_COLUMNS))
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    for col in FLOAT_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    for col in PARQUET_COLUMNS:
        if col != "date" and col not in FLOAT_COLUMNS:
            df[col] = df[col].astype("object")

    df = (
        df.drop_duplicates(subset=["reservoir_id", "date"], keep="first")
        .sort_values(["date", "reservoir_id"], kind="mergesort")
        .reset_index(drop=True)
    )

    tmp_path = out_path.parent / f".{out_path.name}.tmp.{os.getpid()}.parquet"
    try:
        try:
            df.to_parquet(
                tmp_path,
                engine="pyarrow",
                compression=compression,
                index=False,
            )
        except Exception:
            df.to_parquet(
                tmp_path,
                engine="pyarrow",
                compression="snappy",
                index=False,
            )
        os.replace(tmp_path, out_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    unique_dates = (
        sorted(df["date"].dropna().dt.strftime("%Y-%m-%d").unique().tolist())
        if not df.empty
        else []
    )
    return {
        "output_path": str(out_path),
        "rows": int(len(df)),
        "unique_reservoirs": int(df["reservoir_id"].nunique()) if not df.empty else 0,
        "unique_dates": unique_dates,
        "unmatched_count": len(unmatched),
        "unmatched_names": unmatched,
        "bytes": out_path.stat().st_size,
    }


def load_records_from_sample(sample_path: str | Path) -> list[dict[str, Any]]:
    payload = json.loads(Path(sample_path).read_text(encoding="utf-8"))
    records: list[dict[str, Any]] = []

    latest_date = _parse_iso_date(payload.get("latest_bulletin_date"))
    for row in payload.get("reservoirs", []):
        copied = dict(row)
        copied.setdefault("date", copied.get("observation_date") or latest_date)
        copied.setdefault("rsms_name", copied.get("reservoir_name"))
        copied.setdefault("raw_name", copied.get("reservoir_name"))
        copied.setdefault("source", "rsms_bulletin")
        copied.setdefault("cadence", "weekly")
        records.append(copied)

    for b_date, block in (payload.get("overlap_bulletins_2025") or {}).items():
        iso_date = _parse_iso_date(b_date)
        for row in block.get("reservoirs", []):
            copied = dict(row)
            copied.setdefault("date", copied.get("observation_date") or iso_date)
            copied.setdefault("rsms_name", copied.get("reservoir_name"))
            copied.setdefault("raw_name", copied.get("reservoir_name"))
            copied.setdefault("source", "rsms_bulletin")
            copied.setdefault("cadence", "weekly")
            records.append(copied)

    return records


def _make_session(proxy: str | None) -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (compatible; wrislib/1.0)"})
    if proxy:
        session.proxies.update({"http": proxy, "https": proxy})
    return session


def _check_geoblock(resp: requests.Response) -> None:
    if resp.status_code == 401:
        raise GeoBlockError(
            f"HTTP 401 geo-block from {resp.url}. Provide an Indian proxy via --proxy socks5://127.0.0.1:1080."
        )
    resp.raise_for_status()


def _rsms_aes_encrypt_v2(text: str) -> str:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = bytes.fromhex(base64.b64decode(RSMS_TRANSPORT_KEY_B64).decode("ascii"))
    iv = base64.b64decode(RSMS_TRANSPORT_IV_B64)
    padder = padding.PKCS7(128).padder()
    padded = padder.update(json.dumps(text).encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    ct = encryptor.update(padded) + encryptor.finalize()
    return base64.b64encode(ct).decode("ascii")


def _rsms_aes_decrypt_v2(b64_ct: str) -> Any:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = bytes.fromhex(base64.b64decode(RSMS_TRANSPORT_KEY_B64).decode("ascii"))
    iv = base64.b64decode(RSMS_TRANSPORT_IV_B64)
    ct = base64.b64decode(b64_ct)
    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    pt = decryptor.update(ct) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    raw = (unpadder.update(pt) + unpadder.finalize()).decode("utf-8")
    return json.loads(raw)


def _rsms_hmac(data: str, hashing_key: str) -> str:
    return hmac.new(
        hashing_key.encode("utf-8"),
        data.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _fetch_rsms_hashing_key(session: requests.Session, timeout: float = 30.0) -> str:
    resp = session.get(RSMS_SECRET_KEYS_URL, timeout=timeout)
    _check_geoblock(resp)
    outer = resp.json()
    inner_str = _rsms_aes_decrypt_v2(outer["RESPONSE_DATA"])
    inner = json.loads(inner_str) if isinstance(inner_str, str) else inner_str
    return str(inner["result"]["API_HASHING_KEY"])


def fetch_rsms_bulletin_catalog(
    session: requests.Session,
    since: str,
    timeout: float = 30.0,
) -> list[dict[str, str]]:
    hashing_key = _fetch_rsms_hashing_key(session, timeout=timeout)
    auth_inner = json.dumps({"USER_AUTHKEY": "", "USER_ID": "", "USER_TYPE": "2"})
    auth_data = _rsms_aes_encrypt_v2(auth_inner)
    auth_header = json.dumps(
        {
            "REQUEST_DATA": auth_data,
            "REQUEST_TOKEN": _rsms_hmac(auth_data, hashing_key),
        }
    )

    body_inner = json.dumps({"vchBulletinName": "", "from_date": "", "to_date": ""})
    req_data = _rsms_aes_encrypt_v2(body_inner)
    req_payload = {
        "REQUEST_DATA": req_data,
        "REQUEST_TOKEN": _rsms_hmac(req_data, hashing_key),
    }

    entries: list[dict[str, str]] = []
    seen_dates: set[str] = set()
    page = 1
    last_page = 1

    while page <= last_page:
        resp = session.post(
            f"{RSMS_BULLETIN_PAGE_URL}?page={page}&limit=20",
            json=req_payload,
            headers={"Authorization": auth_header},
            timeout=timeout,
        )
        _check_geoblock(resp)
        outer = resp.json()
        inner_str = _rsms_aes_decrypt_v2(outer["RESPONSE_DATA"])
        inner = json.loads(inner_str) if isinstance(inner_str, str) else inner_str
        data_block = inner.get("data") or {}
        last_page = int(data_block.get("last_page") or page)
        rows = data_block.get("data") or []
        if not rows:
            break

        reached_before_since = False
        for item in rows:
            filename = str(item.get("vchApprovedFile") or "").strip()
            if not filename or not filename.lower().endswith(".pdf"):
                continue
            b_date = _date_from_filename_or_text(filename) or _parse_iso_date(
                str(item.get("dtmCreatedOn") or "")[:10]
            )
            if not b_date:
                continue
            if b_date < since:
                reached_before_since = True
                continue
            if b_date not in seen_dates:
                seen_dates.add(b_date)
                entries.append(
                    {
                        "date": b_date,
                        "url": urljoin(RSMS_BULLETIN_STORAGE_URL, filename),
                        "source": "rsms_bulletin",
                    }
                )

        if reached_before_since:
            break
        page += 1

    return entries


class _CwcArchiveTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_table = False
        self.in_tr = False
        self.in_td = False
        self.current_row: list[str] = []
        self.current_href: str | None = None
        self.current_cell_parts: list[str] = []
        self.rows: list[tuple[list[str], str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "table" and not self.in_table:
            self.in_table = True
        elif self.in_table and tag == "tr":
            self.in_tr = True
            self.current_row = []
            self.current_href = None
        elif self.in_tr and tag == "td":
            self.in_td = True
            self.current_cell_parts = []
        elif self.in_td and tag == "a":
            href = attr_map.get("href")
            if href and href.lower().endswith(".pdf"):
                self.current_href = href

    def handle_data(self, data: str) -> None:
        if self.in_td:
            self.current_cell_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self.in_td and tag == "td":
            self.in_td = False
            self.current_row.append(
                re.sub(r"\s+", " ", "".join(self.current_cell_parts)).strip()
            )
        elif self.in_tr and tag == "tr":
            self.in_tr = False
            if self.current_row:
                self.rows.append((self.current_row, self.current_href))
        elif self.in_table and tag == "table":
            self.in_table = False


def fetch_cwc_legacy_catalog(
    session: requests.Session,
    since: str,
    before: str | None = None,
    max_pages: int = 25,
    timeout: float = 30.0,
) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    seen_dates: set[str] = set()

    for page_idx in range(max_pages):
        url = f"{CWC_LEGACY_ARCHIVE_URL}?page={page_idx}"
        resp = session.get(url, timeout=timeout)
        _check_geoblock(resp)
        parser = _CwcArchiveTableParser()
        parser.feed(resp.text)
        if not parser.rows:
            break

        page_dates: list[str] = []
        for cells, href in parser.rows:
            if not href:
                continue
            abs_url = urljoin(resp.url, href)
            pub_text = " ".join(cells)
            b_date = _date_from_filename_or_text(abs_url) or _date_from_filename_or_text(
                pub_text
            )
            if not b_date:
                continue
            page_dates.append(b_date)
            if b_date < since:
                continue
            if before is not None and b_date >= before:
                continue
            if b_date not in seen_dates:
                seen_dates.add(b_date)
                entries.append(
                    {
                        "date": b_date,
                        "url": abs_url,
                        "source": "cwc_bulletin",
                    }
                )

        if page_dates and min(page_dates) < since:
            break

    return entries


def _fetch_wayback_pdf_bytes(
    url: str,
    *,
    timeout: float = 30.0,
) -> tuple[bytes | None, str | None, int | None]:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (compatible; wrislib/1.0)"})
    try:
        avail_resp = session.get(
            WAYBACK_AVAILABLE_URL,
            params={"url": url},
            timeout=timeout,
        )
        if avail_resp.status_code != 200:
            return None, None, avail_resp.status_code
        try:
            payload = avail_resp.json()
        except ValueError:
            return None, None, avail_resp.status_code
        closest = (payload.get("archived_snapshots") or {}).get("closest") or {}
        if not closest.get("available"):
            return None, None, None
        timestamp = str(closest.get("timestamp") or "").strip()
        closest_url = str(closest.get("url") or "").strip()
        if not timestamp or not closest_url:
            return None, None, None
        wayback_url = f"{WAYBACK_WEB_BASE_URL}/{timestamp}if_/{url}"
        pdf_resp = session.get(wayback_url, timeout=timeout)
        if pdf_resp.status_code == 200 and pdf_resp.content.startswith(b"%PDF"):
            return pdf_resp.content, wayback_url, pdf_resp.status_code
        return None, None, pdf_resp.status_code
    except requests.RequestException:
        return None, None, None
    finally:
        session.close()


def _format_int_or_empty(value: Any) -> int | str:
    if value is None or value == "" or isinstance(value, bool):
        return ""
    try:
        return int(value)
    except (TypeError, ValueError):
        return ""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_bulletin_log(path: Path | None) -> dict[tuple[str, str], dict[str, Any]]:
    if path is None or not path.exists():
        return {}
    entries: dict[tuple[str, str], dict[str, Any]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            b_date = str(row.get("bulletin_date") or "").strip()
            source = str(row.get("source") or "").strip()
            if not b_date or not source:
                continue
            rows_val = _format_int_or_empty(row.get("rows"))
            entries[(b_date, source)] = {
                "bulletin_date": b_date,
                "source": source,
                "status": str(row.get("status") or "").strip(),
                "rows": rows_val if isinstance(rows_val, int) else 0,
                "unmatched": str(row.get("unmatched") or "").strip(),
                "http_status": _format_int_or_empty(row.get("http_status")),
                "url": str(row.get("url") or "").strip(),
                "error": str(row.get("error") or "").strip(),
                "checked_at": str(row.get("checked_at") or "").strip(),
            }
    return entries


def _write_bulletin_log(
    path: Path,
    entries: dict[tuple[str, str], dict[str, Any]],
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.tmp.{os.getpid()}.csv"
    ordered_keys = sorted(entries.keys(), key=lambda pair: (pair[0], pair[1]))
    try:
        with tmp_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=list(BULLETIN_LOG_COLUMNS),
                extrasaction="ignore",
            )
            writer.writeheader()
            for key in ordered_keys:
                item = entries[key]
                writer.writerow(
                    {
                        "bulletin_date": str(item.get("bulletin_date") or key[0]),
                        "source": str(item.get("source") or key[1]),
                        "status": str(item.get("status") or ""),
                        "rows": int(item.get("rows") or 0),
                        "unmatched": str(item.get("unmatched") or ""),
                        "http_status": _format_int_or_empty(item.get("http_status")),
                        "url": str(item.get("url") or ""),
                        "error": str(item.get("error") or ""),
                        "checked_at": str(item.get("checked_at") or ""),
                    }
                )
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return path


def _seed_bulletin_log_from_existing(
    log_entries: dict[tuple[str, str], dict[str, Any]],
    existing_rows: list[dict[str, Any]],
    checked_at: str,
) -> None:
    counts: Counter[tuple[str, str]] = Counter()
    for row in existing_rows:
        b_date = str(row.get("date") or "").strip()
        source = str(row.get("source") or "").strip()
        if b_date and source:
            counts[(b_date, source)] += 1
    for (b_date, source), row_count in counts.items():
        existing_log = log_entries.get((b_date, source))
        if existing_log is None or existing_log.get("status") == "failed":
            log_entries[(b_date, source)] = {
                "bulletin_date": b_date,
                "source": source,
                "status": "ok",
                "rows": int(row_count),
                "unmatched": "",
                "http_status": "",
                "url": str(existing_log.get("url") or "") if existing_log else "",
                "error": "",
                "checked_at": checked_at,
            }


def _parse_bulletin_pdf_by_source(
    pdf_bytes: bytes,
    *,
    source: str,
    report_date: str,
) -> list[dict[str, Any]]:
    if source == "rsms_bulletin":
        return parse_rsms_bulletin_pdf(pdf_bytes, report_date=report_date)
    return parse_cwc_bulletin_pdf(pdf_bytes, report_date=report_date)


def harmonize_legacy_bulletin_dates(
    records: list[dict[str, Any]],
    *,
    min_major_dams: int = 90,
    max_snap_days: int = 7,
) -> list[dict[str, Any]]:
    dams_by_date: dict[str, set[str]] = {}
    for rec in records:
        if str(rec.get("source") or "").strip() != "cwc_bulletin":
            continue
        date_iso = _parse_iso_date(
            str(rec.get("date") or rec.get("observation_date") or "")
        )
        if not date_iso:
            continue
        dam_key = str(
            rec.get("reservoir_id")
            or rec.get("rsms_name")
            or rec.get("raw_name")
            or rec.get("reservoir_name")
            or ""
        ).strip()
        if not dam_key:
            continue
        dams_by_date.setdefault(date_iso, set()).add(dam_key)

    major_dates = sorted(
        (
            (datetime.strptime(d_iso, "%Y-%m-%d").date(), d_iso)
            for d_iso, dams in dams_by_date.items()
            if len(dams) >= min_major_dams
        ),
        key=lambda item: item[0],
    )
    if not major_dates:
        return list(records)

    assigned_dams: dict[str, set[str]] = {
        d_iso: set(dams_by_date[d_iso]) for _, d_iso in major_dates
    }
    snap_map: dict[str, str] = {}
    minor_dates = sorted(
        d_iso for d_iso, dams in dams_by_date.items() if len(dams) < min_major_dams
    )
    for minor_iso in minor_dates:
        minor_dt = datetime.strptime(minor_iso, "%Y-%m-%d").date()
        minor_dams = dams_by_date[minor_iso]
        for major_dt, major_iso in major_dates:
            delta_days = (major_dt - minor_dt).days
            if 0 < delta_days <= max_snap_days:
                if not (minor_dams & assigned_dams[major_iso]):
                    snap_map[minor_iso] = major_iso
                    assigned_dams[major_iso].update(minor_dams)
                break

    if not snap_map:
        return list(records)

    harmonized: list[dict[str, Any]] = []
    for rec in records:
        if str(rec.get("source") or "").strip() == "cwc_bulletin":
            date_iso = _parse_iso_date(
                str(rec.get("date") or rec.get("observation_date") or "")
            )
            if date_iso and date_iso in snap_map:
                copied = dict(rec)
                copied["date"] = snap_map[date_iso]
                harmonized.append(copied)
                continue
        harmonized.append(rec)
    return harmonized


def _load_existing_parquet_records(
    parquet_path: Path,
) -> tuple[list[dict[str, Any]], set[str]]:
    if not parquet_path.exists():
        return [], set()
    import pandas as pd

    df = pd.read_parquet(parquet_path)
    if df.empty:
        return [], set()
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    existing_dates = set(df["date"].dropna().unique().tolist())
    existing_rows = df.where(df.notna(), None).to_dict(orient="records")
    return existing_rows, existing_dates


def fetch_relay_bulletin_catalog(
    session: requests.Session,
    relay_url: str,
    relay_token: str,
    since: str,
    *,
    include_legacy: bool = False,
    timeout: float = 45.0,
) -> list[dict[str, str]]:
    base = relay_url.rstrip("/")
    params: dict[str, str] = {"since": since}
    if include_legacy:
        params["include_legacy"] = "1"
    resp = session.get(
        f"{base}/catalog",
        params=params,
        headers={"Authorization": f"Bearer {relay_token}"},
        timeout=timeout,
    )
    if resp.status_code in (401, 503):
        raise RuntimeError(
            f"Relay authentication/configuration error (HTTP {resp.status_code}) from {resp.url}."
        )
    try:
        payload = resp.json()
    except ValueError:
        payload = {}
    if resp.status_code == 502 and payload.get("http_status") == 401:
        raise GeoBlockError(
            str(payload.get("error") or f"HTTP 401 geo-block via relay {resp.url}")
        )
    if resp.status_code != 200 or payload.get("ok") is False:
        err = payload.get("error") or f"HTTP {resp.status_code}"
        raise RuntimeError(f"Relay catalog failed (HTTP {resp.status_code}): {err}")
    return list(payload.get("entries") or [])


def _fetch_relay_parsed_bulletin(
    session: requests.Session,
    relay_url: str,
    relay_token: str,
    *,
    url: str,
    report_date: str,
    source: str,
    timeout: float = 60.0,
) -> tuple[list[dict[str, Any]] | None, int | None, str | None]:
    base = relay_url.rstrip("/")
    resp = session.get(
        f"{base}/parse",
        params={"url": url, "date": report_date, "source": source},
        headers={"Authorization": f"Bearer {relay_token}"},
        timeout=timeout,
    )
    if resp.status_code in (401, 503):
        raise RuntimeError(
            f"Relay authentication/configuration error (HTTP {resp.status_code}) from {resp.url}."
        )
    try:
        payload = resp.json()
    except ValueError:
        payload = {}
    if resp.status_code == 200 and payload.get("ok") is True:
        return (
            list(payload.get("rows") or []),
            int(payload.get("http_status") or 200),
            None,
        )
    raw_status = payload.get("http_status")
    upstream_status: int | None
    if isinstance(raw_status, int) and not isinstance(raw_status, bool):
        upstream_status = raw_status
    elif resp.status_code != 502:
        upstream_status = resp.status_code
    else:
        upstream_status = None
    upstream_error = str(
        payload.get("error") or f"HTTP {upstream_status or resp.status_code}"
    )
    if upstream_status == 401:
        raise GeoBlockError(upstream_error)
    return None, upstream_status, upstream_error


def _record_parsed_bulletin(
    parsed: list[dict[str, Any]],
    *,
    b_date: str,
    source: str,
    effective_url: str,
    checked_at: str,
    is_refetch: bool,
    is_wayback: bool,
    by_id: dict[str, dict[str, Any]],
    by_norm: dict[str, dict[str, Any]],
    new_records: list[dict[str, Any]],
    fetched_dates: list[str],
    refetched_dates: list[str],
    recovered_dates: list[str],
    unmatched_by_date: dict[str, list[str]],
    log_entries: dict[tuple[str, str], dict[str, Any]],
) -> None:
    pdf_unmatched = _find_unmatched_names(parsed, by_id, by_norm)
    if pdf_unmatched:
        unmatched_by_date[b_date] = sorted(
            set(unmatched_by_date.get(b_date, [])) | set(pdf_unmatched)
        )
        print(
            f"WARNING: {len(pdf_unmatched)} unmatched reservoir(s) in {source} bulletin {b_date}: {'; '.join(pdf_unmatched)}",
            file=sys.stderr,
        )
    new_records.extend(parsed)
    fetched_dates.append(b_date)
    if is_refetch:
        refetched_dates.append(b_date)
    if is_wayback:
        recovered_dates.append(b_date)
    status = (
        ("recovered_wayback" if is_wayback else "ok")
        if len(parsed) > 0
        else "empty"
    )
    log_entries[(b_date, source)] = {
        "bulletin_date": b_date,
        "source": source,
        "status": status,
        "rows": len(parsed),
        "unmatched": "; ".join(pdf_unmatched),
        "http_status": 200,
        "url": effective_url,
        "error": "",
        "checked_at": checked_at,
    }


def run_fetch_live(
    crosswalk_path: Path,
    output_path: Path,
    since: str,
    proxy: str | None,
    compression: str = "zstd",
    timeout: float = 45.0,
    log_path: Path | None = None,
    refetch_since: str | None = None,
    relay_url: str | None = None,
    relay_token: str | None = None,
) -> dict[str, Any]:
    validated_refetch_since = (
        _validate_iso_date(refetch_since, "refetch_since")
        if refetch_since is not None
        else None
    )
    clean_relay_url = (
        relay_url.strip().rstrip("/")
        if relay_url is not None and relay_url.strip()
        else None
    )
    clean_relay_token = (
        relay_token.strip()
        if relay_token is not None and relay_token.strip()
        else None
    )
    if clean_relay_url is not None:
        if proxy:
            raise ValueError("Cannot combine --relay-url with --proxy.")
        if not clean_relay_token:
            raise ValueError(
                "CWC_RELAY_TOKEN / --relay-token is required when --relay-url is set."
            )

    crosswalk_entries = _load_crosswalk_entries(Path(crosswalk_path))
    by_id, by_norm = _build_crosswalk_index(crosswalk_entries)

    existing_rows, existing_dates = _load_existing_parquet_records(output_path)
    run_checked_at = _utc_now_iso()
    log_entries = _load_bulletin_log(log_path)
    _seed_bulletin_log_from_existing(log_entries, existing_rows, run_checked_at)
    session = _make_session(None if clean_relay_url else proxy)

    if clean_relay_url is not None:
        assert clean_relay_token is not None
        catalog_entries = fetch_relay_bulletin_catalog(
            session,
            clean_relay_url,
            clean_relay_token,
            since=since,
            include_legacy=since < "2024-05-24",
            timeout=timeout,
        )
        all_targets = sorted(
            catalog_entries,
            key=lambda item: (item["date"], SOURCE_PRIORITY.get(item["source"], 99)),
        )
    else:
        rsms_entries = fetch_rsms_bulletin_catalog(session, since=since, timeout=timeout)
        rsms_dates = {item["date"] for item in rsms_entries}
        earliest_rsms = min(rsms_dates) if rsms_dates else None

        cwc_entries: list[dict[str, str]] = []
        if earliest_rsms is None or since < earliest_rsms:
            cwc_entries = fetch_cwc_legacy_catalog(
                session,
                since=since,
                before=earliest_rsms,
                timeout=timeout,
            )

        all_targets = sorted(
            rsms_entries + cwc_entries,
            key=lambda item: (item["date"], SOURCE_PRIORITY.get(item["source"], 99)),
        )

    new_records: list[dict[str, Any]] = []
    fetched_dates: list[str] = []
    refetched_dates: list[str] = []
    skipped_dates: list[str] = []
    recovered_dates: list[str] = []
    failed_dates: list[str] = []
    unmatched_by_date: dict[str, list[str]] = {}

    for item in all_targets:
        b_date = item["date"]
        source = item["source"]
        url = item["url"]
        log_key = (b_date, source)
        is_refetch = (
            b_date in existing_dates
            and validated_refetch_since is not None
            and b_date >= validated_refetch_since
        )
        if b_date in existing_dates and not is_refetch:
            skipped_dates.append(b_date)
            existing_entry = log_entries.get(log_key)
            if existing_entry is not None and not existing_entry.get("url"):
                existing_entry["url"] = url
            continue

        checked_at = _utc_now_iso()

        if clean_relay_url is not None:
            assert clean_relay_token is not None
            try:
                parsed, upstream_status, upstream_error = _fetch_relay_parsed_bulletin(
                    session,
                    clean_relay_url,
                    clean_relay_token,
                    url=url,
                    report_date=b_date,
                    source=source,
                    timeout=max(timeout, 60.0),
                )
            except requests.RequestException as exc:
                resp_obj = getattr(exc, "response", None)
                err_msg = str(exc)
                http_status = getattr(resp_obj, "status_code", None)
                log_entries[log_key] = {
                    "bulletin_date": b_date,
                    "source": source,
                    "status": "failed",
                    "rows": 0,
                    "unmatched": "",
                    "http_status": _format_int_or_empty(http_status),
                    "url": url,
                    "error": err_msg,
                    "checked_at": checked_at,
                }
                failed_dates.append(b_date)
                print(
                    f"WARNING: failed to fetch {source} bulletin {b_date} ({err_msg}): {url}",
                    file=sys.stderr,
                )
                continue

            if parsed is not None:
                _record_parsed_bulletin(
                    parsed,
                    b_date=b_date,
                    source=source,
                    effective_url=url,
                    checked_at=checked_at,
                    is_refetch=is_refetch,
                    is_wayback=False,
                    by_id=by_id,
                    by_norm=by_norm,
                    new_records=new_records,
                    fetched_dates=fetched_dates,
                    refetched_dates=refetched_dates,
                    recovered_dates=recovered_dates,
                    unmatched_by_date=unmatched_by_date,
                    log_entries=log_entries,
                )
                continue

            wb_status: int | None = None
            if upstream_status == 404:
                wb_bytes, wb_url, wb_status = _fetch_wayback_pdf_bytes(
                    url,
                    timeout=timeout,
                )
                if wb_bytes is not None and wb_url is not None:
                    wb_parsed = _parse_bulletin_pdf_by_source(
                        wb_bytes,
                        source=source,
                        report_date=b_date,
                    )
                    _record_parsed_bulletin(
                        wb_parsed,
                        b_date=b_date,
                        source=source,
                        effective_url=wb_url,
                        checked_at=checked_at,
                        is_refetch=is_refetch,
                        is_wayback=True,
                        by_id=by_id,
                        by_norm=by_norm,
                        new_records=new_records,
                        fetched_dates=fetched_dates,
                        refetched_dates=refetched_dates,
                        recovered_dates=recovered_dates,
                        unmatched_by_date=unmatched_by_date,
                        log_entries=log_entries,
                    )
                    continue

            if upstream_status == 404:
                if wb_status is not None:
                    err_msg = f"HTTP 404 (Wayback HTTP {wb_status})"
                else:
                    err_msg = "HTTP 404 (no Wayback snapshot)"
            else:
                err_msg = upstream_error or f"HTTP {upstream_status}"

            log_entries[log_key] = {
                "bulletin_date": b_date,
                "source": source,
                "status": "failed",
                "rows": 0,
                "unmatched": "",
                "http_status": _format_int_or_empty(upstream_status),
                "url": url,
                "error": err_msg,
                "checked_at": checked_at,
            }
            failed_dates.append(b_date)
            print(
                f"WARNING: failed to fetch {source} bulletin {b_date} ({err_msg}): {url}",
                file=sys.stderr,
            )
            continue

        try:
            resp = session.get(url, timeout=timeout)
        except requests.RequestException as exc:
            resp_obj = getattr(exc, "response", None)
            if resp_obj is not None and getattr(resp_obj, "status_code", None) == 401:
                _check_geoblock(resp_obj)
            err_msg = str(exc)
            http_status = getattr(resp_obj, "status_code", None)
            log_entries[log_key] = {
                "bulletin_date": b_date,
                "source": source,
                "status": "failed",
                "rows": 0,
                "unmatched": "",
                "http_status": _format_int_or_empty(http_status),
                "url": url,
                "error": err_msg,
                "checked_at": checked_at,
            }
            failed_dates.append(b_date)
            print(
                f"WARNING: failed to fetch {source} bulletin {b_date} ({err_msg}): {url}",
                file=sys.stderr,
            )
            continue

        if resp.status_code == 401:
            _check_geoblock(resp)

        if resp.status_code == 200:
            parsed = _parse_bulletin_pdf_by_source(
                resp.content,
                source=source,
                report_date=b_date,
            )
            _record_parsed_bulletin(
                parsed,
                b_date=b_date,
                source=source,
                effective_url=url,
                checked_at=checked_at,
                is_refetch=is_refetch,
                is_wayback=False,
                by_id=by_id,
                by_norm=by_norm,
                new_records=new_records,
                fetched_dates=fetched_dates,
                refetched_dates=refetched_dates,
                recovered_dates=recovered_dates,
                unmatched_by_date=unmatched_by_date,
                log_entries=log_entries,
            )
            continue

        wb_status = None
        if resp.status_code == 404:
            wb_bytes, wb_url, wb_status = _fetch_wayback_pdf_bytes(
                url,
                timeout=timeout,
            )
            if wb_bytes is not None and wb_url is not None:
                parsed = _parse_bulletin_pdf_by_source(
                    wb_bytes,
                    source=source,
                    report_date=b_date,
                )
                _record_parsed_bulletin(
                    parsed,
                    b_date=b_date,
                    source=source,
                    effective_url=wb_url,
                    checked_at=checked_at,
                    is_refetch=is_refetch,
                    is_wayback=True,
                    by_id=by_id,
                    by_norm=by_norm,
                    new_records=new_records,
                    fetched_dates=fetched_dates,
                    refetched_dates=refetched_dates,
                    recovered_dates=recovered_dates,
                    unmatched_by_date=unmatched_by_date,
                    log_entries=log_entries,
                )
                continue

        if resp.status_code == 404:
            if wb_status is not None:
                err_msg = f"HTTP 404 (Wayback HTTP {wb_status})"
            else:
                err_msg = "HTTP 404 (no Wayback snapshot)"
        else:
            err_msg = f"HTTP {resp.status_code}"

        log_entries[log_key] = {
            "bulletin_date": b_date,
            "source": source,
            "status": "failed",
            "rows": 0,
            "unmatched": "",
            "http_status": resp.status_code,
            "url": url,
            "error": err_msg,
            "checked_at": checked_at,
        }
        failed_dates.append(b_date)
        print(
            f"WARNING: failed to fetch {source} bulletin {b_date} ({err_msg}): {url}",
            file=sys.stderr,
        )

    combined = existing_rows + new_records
    summary = build_parquet_from_records(
        combined,
        crosswalk_path=crosswalk_path,
        output_path=output_path,
        compression=compression,
    )
    summary["fetched_dates_count"] = len(fetched_dates)
    summary["refetched_dates_count"] = len(refetched_dates)
    summary["skipped_existing_dates_count"] = len(skipped_dates)
    summary["recovered_wayback_count"] = len(recovered_dates)
    summary["failed_dates_count"] = len(failed_dates)
    summary["failed_dates"] = failed_dates
    summary["unmatched_by_date"] = unmatched_by_date

    if log_path is not None:
        _write_bulletin_log(log_path, log_entries)
        summary["log_path"] = str(log_path)

    failed_entries = sorted(
        (entry for entry in log_entries.values() if entry.get("status") == "failed"),
        key=lambda entry: (str(entry["bulletin_date"]), str(entry["source"])),
    )
    if failed_entries:
        failed_summary_dates = ", ".join(
            str(entry["bulletin_date"]) for entry in failed_entries
        )
        print(
            f"WARNING: {len(failed_entries)} bulletin(s) failed: {failed_summary_dates}",
            file=sys.stderr,
        )

    return summary


def _default_crosswalk_path() -> Path:
    return Path(__file__).resolve().parent.parent / "wrislib" / "data" / "reservoirs_cwc.json"


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build or incrementally update CWC/RSMS weekly reservoir Parquet."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--from-sample",
        type=Path,
        help="Offline mode: path to cwc_live_sample.json.",
    )
    mode.add_argument(
        "--fetch-live",
        action="store_true",
        help="Live incremental mode: fetch new RSMS and legacy CWC weekly bulletins.",
    )
    mode.add_argument(
        "--harmonize-existing",
        type=Path,
        help="Offline mode: harmonize fragmented legacy cwc_bulletin dates from an existing Parquet.",
    )
    parser.add_argument(
        "--crosswalk",
        type=Path,
        default=_default_crosswalk_path(),
        help="Path to reservoir crosswalk JSON (reservoirs_cwc.json or reservoir_crosswalk_report.json).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output Parquet file path.",
    )
    parser.add_argument(
        "--log-out",
        type=Path,
        default=None,
        help="Optional CSV path for the weekly bulletin fetch log.",
    )
    parser.add_argument(
        "--proxy",
        type=str,
        default=None,
        help="Optional HTTP/SOCKS5 proxy URL (e.g. socks5://127.0.0.1:1080).",
    )
    parser.add_argument(
        "--relay-url",
        type=str,
        default=os.environ.get("CWC_RELAY_URL") or None,
        help="Optional CWC relay base URL (defaults to CWC_RELAY_URL env var).",
    )
    parser.add_argument(
        "--relay-token",
        type=str,
        default=os.environ.get("CWC_RELAY_TOKEN") or None,
        help="Bearer token for --relay-url (defaults to CWC_RELAY_TOKEN env var).",
    )
    parser.add_argument(
        "--since",
        type=str,
        default="2024-05-24",
        help="Earliest ISO date (YYYY-MM-DD) for --fetch-live mode.",
    )
    parser.add_argument(
        "--refetch-since",
        type=str,
        default=None,
        help="Optional ISO date (YYYY-MM-DD) to re-fetch existing bulletins on or after this date.",
    )
    parser.add_argument(
        "--compression",
        type=str,
        default="zstd",
        choices=("zstd", "snappy"),
        help="Parquet compression codec.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    if args.from_sample is not None:
        records = load_records_from_sample(args.from_sample)
        summary = build_parquet_from_records(
            records,
            crosswalk_path=args.crosswalk,
            output_path=args.out,
            compression=args.compression,
        )
    elif args.harmonize_existing is not None:
        existing_rows, _ = _load_existing_parquet_records(args.harmonize_existing)
        harmonized_rows = harmonize_legacy_bulletin_dates(existing_rows)
        summary = build_parquet_from_records(
            harmonized_rows,
            crosswalk_path=args.crosswalk,
            output_path=args.out,
            compression=args.compression,
        )
    else:
        since_iso = _parse_iso_date(args.since)
        if not since_iso:
            raise ValueError(f"Invalid --since date: {args.since}")
        refetch_since_iso = (
            _validate_iso_date(args.refetch_since, "--refetch-since")
            if args.refetch_since is not None
            else None
        )
        summary = run_fetch_live(
            crosswalk_path=args.crosswalk,
            output_path=args.out,
            since=since_iso,
            proxy=args.proxy,
            compression=args.compression,
            log_path=args.log_out,
            refetch_since=refetch_since_iso,
            relay_url=args.relay_url,
            relay_token=args.relay_token,
        )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
