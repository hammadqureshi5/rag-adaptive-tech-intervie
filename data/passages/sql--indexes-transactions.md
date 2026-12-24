---
skill: sql
title: "Indexes and transactions"
tier: 3
---
An index lets the database find rows without scanning the whole table, but it takes storage and slows down writes. A composite B-tree index is most useful when the query filters on its leading columns. Wrapping an indexed column in a function usually prevents the index from being used unless there is a matching expression index. The execution plan shows whether the optimiser chose an index or a full scan. Transactions group statements so that they succeed or fail together. Isolation levels trade concurrency against anomalies such as dirty reads, non-repeatable reads and phantom rows. Deadlocks can be reduced by touching tables in a consistent order and by keeping transactions short.
