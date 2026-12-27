#!/usr/bin/env python3
"""Deterministic OpenAPI 3.1.0 and JSON Schema Draft 2020-12 builders for EyeEh GovData."""

from __future__ import annotations

from typing import Any

API_ORIGIN = "https://govdata-api.eyeeh.ca"
SITE_ORIGIN = "https://govdata.eyeeh.ca"


def build_json_schemas() -> dict[str, dict[str, Any]]:
    """Return standalone JSON Schema Draft 2020-12 documents for static API contracts."""
    return {
        "dataset-manifest.schema.json": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": f"{SITE_ORIGIN}/api/schemas/dataset-manifest.schema.json",
            "title": "EyeEh GovData Provenance Manifest",
            "type": "object",
            "required": [
                "schema_version",
                "dataset_id",
                "domain",
                "tier",
                "jurisdiction",
                "license_id",
                "record_count",
                "mirrored_at",
                "artifacts",
            ],
            "properties": {
                "schema_version": {"type": "integer", "const": 1},
                "dataset_id": {"type": "string", "pattern": "^[a-z0-9-]+$"},
                "domain": {"type": "string"},
                "tier": {"type": "string", "enum": ["federal", "provincial", "territorial", "regional", "municipal"]},
                "jurisdiction": {"type": "string"},
                "title_en": {"type": "string"},
                "title_fr": {"type": "string"},
                "publisher_en": {"type": "string"},
                "publisher_fr": {"type": "string"},
                "license_id": {"type": "string"},
                "license_url": {"type": "string", "format": "uri"},
                "upstream_portal_url": {"type": "string", "format": "uri"},
                "mirrored_at": {"type": "string", "format": "date-time"},
                "record_count": {"type": "integer", "minimum": 0},
                "fields": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["name", "type"],
                        "properties": {
                            "name": {"type": "string"},
                            "type": {"type": "string", "enum": ["string", "number"]},
                        },
                    },
                },
                "artifacts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["format", "path", "bytes", "sha256"],
                        "properties": {
                            "format": {"type": "string"},
                            "path": {"type": "string"},
                            "bytes": {"type": "integer", "minimum": 0},
                            "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                        },
                    },
                },
            },
        },
        "dataset-latest.schema.json": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": f"{SITE_ORIGIN}/api/schemas/dataset-latest.schema.json",
            "title": "EyeEh GovData Normalized Dataset Extract",
            "type": "object",
            "required": ["schema_version", "dataset_id", "record_count", "fields", "records"],
            "properties": {
                "schema_version": {"type": "integer", "const": 1},
                "dataset_id": {"type": "string"},
                "partition": {"type": "string"},
                "mirrored_at": {"type": "string"},
                "record_count": {"type": "integer", "minimum": 0},
                "fields": {"type": "array"},
                "records": {"type": "array", "items": {"type": "object"}},
            },
        },
        "catalog-index.schema.json": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": f"{SITE_ORIGIN}/api/schemas/catalog-index.schema.json",
            "title": "EyeEh GovData Master Catalog Index",
            "type": "object",
            "required": ["schema_version", "api_origin", "generated_at", "counts", "datasets"],
            "properties": {
                "schema_version": {"type": "integer", "const": 1},
                "api_origin": {"type": "string", "format": "uri"},
                "site_origin": {"type": "string", "format": "uri"},
                "generated_at": {"type": "string", "format": "date-time"},
                "counts": {
                    "type": "object",
                    "properties": {
                        "total": {"type": "integer"},
                        "mirrored_live": {"type": "integer"},
                        "total_records": {"type": "integer"},
                    },
                },
                "datasets": {"type": "array", "items": {"type": "object"}},
            },
        },
    }


def build_openapi_31(dataset_ids: list[str] | None = None) -> dict[str, Any]:
    """Generate a deterministic OpenAPI 3.1.0 spec for govdata-api.eyeeh.ca."""
    json_ok = {
        "200": {
            "description": "OK",
            "content": {"application/json": {"schema": {"type": "object"}}},
        }
    }
    catalog_endpoints = [
        ("/v1/catalog/index.json", "Master dataset catalog with record counts, licences, and SHA-256 digests."),
        ("/v1/catalog/federated-portals.json", "Live sampled catalog records from official Canadian open-data portals."),
        ("/v1/catalog/parliament-dossiers.json", "Joined sitting MPs, quarterly expenses, party seats, bills, and recorded votes."),
        ("/v1/catalog/immigration-summary.json", "Annual IRCC PR, study permit, IMP work permit, asylum trends, and ESDC LMIA rollups."),
        ("/v1/catalog/provincial-scorecard.json", "Canada + 13 P/T scorecard joining StatCan population, CSI, housing, rents, PR/1k, LMIA, and MPs."),
        ("/v1/catalog/search-index.json", "Compact client-side search index across datasets, MPs, bills, LMIA employers, recipients, and charities."),
        ("/v1/catalog/audit-flags.json", "Automated change checks, MP spending outliers, top government-funded charities, and freshness flags."),
        ("/v1/catalog/deleted-records.json", "Cumulative archive of upstream records removed from monitored datasets between sync runs."),
        ("/v1/catalog/change-history.json", "Record-level diff counts across 12 monitored high-scrutiny datasets."),
        ("/v1/catalog/shards-index.json", "Directory of multi-year historical JSON/CSV shards with immutability flags and SHA-256 hashes."),
        ("/v1/catalog/openapi.json", "OpenAPI 3.1.0 specification served directly from the static R2 API origin."),
    ]
    paths: dict[str, Any] = {}
    for route, desc in catalog_endpoints:
        paths[route] = {
            "get": {
                "summary": desc,
                "responses": json_ok,
            }
        }

    ds_param = {
        "name": "dataset_id",
        "in": "path",
        "required": True,
        "schema": {"type": "string", "pattern": "^[a-z0-9-]+$"},
        "description": f"Dataset identifier ({len(dataset_ids or [])} curated datasets).",
    }
    part_param = {
        "name": "partition",
        "in": "path",
        "required": True,
        "schema": {"type": "string", "example": "2024-2025"},
        "description": "Historical year (YYYY) or fiscal year (YYYY-YYYY) shard identifier.",
    }
    paths["/v1/datasets/{dataset_id}/manifest.json"] = {
        "get": {
            "summary": "Dataset provenance manifest with licence, attribution, and SHA-256 checksums.",
            "parameters": [ds_param],
            "responses": json_ok,
        }
    }
    paths["/v1/datasets/{dataset_id}/latest.json"] = {
        "get": {
            "summary": "Latest normalized JSON extract for a dataset.",
            "parameters": [ds_param],
            "responses": json_ok,
        }
    }
    paths["/v1/datasets/{dataset_id}/latest.csv"] = {
        "get": {
            "summary": "Latest BOM-free UTF-8 LF CSV extract (DuckDB/Pandas ready).",
            "parameters": [ds_param],
            "responses": {
                "200": {
                    "description": "CSV extract",
                    "content": {"text/csv": {"schema": {"type": "string"}}},
                }
            },
        }
    }
    paths["/v1/datasets/{dataset_id}/shards/{partition}.json"] = {
        "get": {
            "summary": "Partitioned historical JSON shard (closed years cached immutable for 1 year).",
            "parameters": [ds_param, part_param],
            "responses": json_ok,
        }
    }
    paths["/v1/datasets/{dataset_id}/shards/{partition}.csv"] = {
        "get": {
            "summary": "Partitioned historical CSV shard (closed years cached immutable for 1 year).",
            "parameters": [ds_param, part_param],
            "responses": {
                "200": {
                    "description": "CSV shard",
                    "content": {"text/csv": {"schema": {"type": "string"}}},
                }
            },
        }
    }
    paths["/feeds/updates.xml"] = {
        "get": {
            "summary": "Atom 1.0 feed announcing mirrored dataset updates.",
            "responses": {
                "200": {
                    "description": "Atom XML feed",
                    "content": {"application/atom+xml": {"schema": {"type": "string"}}},
                }
            },
        }
    }

    schemas = build_json_schemas()
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "EyeEh GovData Static Open-Data API",
            "version": "1.0.0",
            "summary": "Free, unauthenticated, zero-Worker Canadian open government data mirror with SHA-256 provenance.",
            "license": {
                "name": "Apache-2.0",
                "url": "https://www.apache.org/licenses/LICENSE-2.0",
            },
            "contact": {
                "email": "security@titanhold.ca",
                "url": "https://github.com/TitanHold/EyeEh-GovData",
            },
        },
        "servers": [
            {
                "url": API_ORIGIN,
                "description": "Static R2 Custom Domain (Canada-only WAF policy, GET/HEAD/OPTIONS, CORS *).",
            }
        ],
        "paths": paths,
        "components": {
            "schemas": {
                "DatasetManifest": schemas["dataset-manifest.schema.json"],
                "DatasetLatest": schemas["dataset-latest.schema.json"],
                "CatalogIndex": schemas["catalog-index.schema.json"],
            }
        },
    }
