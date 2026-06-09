# Project Knowledge Map

This folder contains a visual and machine-readable architecture map for AURORA PRISM.

## Files

- [index.html](index.html) - interactive visual map.
- [project-map.json](project-map.json) - source of truth for humans and coding agents.
- [project-map.yaml](project-map.yaml) - YAML mirror of the JSON for readability and agent compatibility.
- [project-map.schema.json](project-map.schema.json) - JSON Schema for the map structure.

## Open The Map

Open [index.html](index.html) in a browser. If the browser blocks loading the adjacent JSON file from disk, use the file picker in the page and choose [project-map.json](project-map.json).

## Update Workflow

1. Update [project-map.json](project-map.json) first.
2. Mirror the same information in [project-map.yaml](project-map.yaml).
3. Keep node IDs stable when possible so links, edges, and flows remain meaningful.
4. Mark uncertain details as `unknown` or `needs verification`.
5. Re-open [index.html](index.html) and check search, flows, hover highlighting, and Agent Context.

Do not add secrets, raw private transcripts, or customer data to these files.
