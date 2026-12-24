---
skill: spark
title: "How Apache Spark executes jobs"
tier: 1
---
Spark splits a dataset into partitions that are processed in parallel by executors, while the driver plans and coordinates the work. Transformations such as filter and select are lazy: they only extend the execution plan. An action such as count or write triggers the actual computation. Narrow transformations work within one partition, whereas wide transformations such as groupBy need a shuffle that moves data across the network. If a partition is lost, Spark recomputes it from its lineage. DataFrames are usually preferred to RDDs because the Catalyst optimiser can improve their plans.
