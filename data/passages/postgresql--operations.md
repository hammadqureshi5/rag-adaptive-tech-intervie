---
skill: postgresql
title: "Working with PostgreSQL"
---
PostgreSQL uses multiversion concurrency control, so readers do not block writers. An update writes a new row version and leaves the old one behind as a dead tuple. Vacuum reclaims the space of dead tuples, and autovacuum normally runs it in the background. EXPLAIN ANALYZE executes a query and reports the actual time and row counts for each step of the plan. Large differences between estimated and actual rows often point to outdated statistics. The jsonb type stores semi-structured data and can be indexed with GIN. Connection poolers are useful because each PostgreSQL connection is served by its own process.
