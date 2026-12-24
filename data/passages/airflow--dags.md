---
skill: airflow
title: "Orchestrating pipelines with Apache Airflow"
---
An Airflow DAG describes tasks and the dependencies between them, and it must not contain cycles. The scheduler starts a task once its upstream dependencies have succeeded and its schedule is due. Tasks should be idempotent, so that running one again for the same date gives the same result without duplicating data. Retries with a delay handle temporary failures such as network timeouts. A backfill runs the DAG for past dates, which works only when tasks use the logical date instead of the current time. Heavy processing belongs in external systems, with Airflow coordinating the work rather than moving large data itself.
