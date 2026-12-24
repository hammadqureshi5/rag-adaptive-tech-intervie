---
skill: rest_api
title: "Evolving and protecting REST APIs"
tier: 3
---
Adding optional fields is usually backward compatible, while removing or renaming fields breaks existing clients. Versioning gives consumers time to migrate when a breaking change cannot be avoided. Cursor-based pagination stays stable when rows are inserted, unlike offset pagination, which can skip or repeat items and becomes slow at large offsets. Idempotency keys let clients retry a payment or order request without creating duplicates. Rate limiting protects a service from overload and should answer with status 429 and a hint about when to retry. ETags allow conditional requests that save bandwidth and prevent lost updates.
