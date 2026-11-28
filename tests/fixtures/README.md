# Test fixtures

`bad_record_linkml.yaml` is a record that must fail LinkML validation
against `schema/missing_link.yaml` (no connection_map, an unknown
status, one graph). CI runs `linkml-validate` on it and expects a
failure, so the schema check is known to bite. It lives here, not
under `records/`, so the record validator never sees it.
