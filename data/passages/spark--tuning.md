---
skill: spark
title: "Tuning Apache Spark jobs"
tier: 3
---
Shuffles are often the most expensive part of a Spark job because they involve disk, network and serialisation. Broadcasting a small table to every executor avoids shuffling the large table in a join. Data skew occurs when a few keys hold most of the rows, so that a handful of tasks run far longer than the rest. Skew can be reduced by salting the key or by enabling adaptive query execution. Caching pays off only when a dataset is reused several times and fits in memory. Partitioning output by a frequently filtered column lets later jobs skip files, but too many small partitions slow everything down.
