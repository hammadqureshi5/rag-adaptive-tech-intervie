---
skill: kafka
title: "Topics, partitions and consumers in Apache Kafka"
---
Kafka stores events in topics that are divided into partitions, and order is guaranteed only within a partition. Messages with the same key go to the same partition, so related events stay in order. Within a consumer group each partition is read by one consumer, which means the partition count limits parallelism. Consumers record their progress by committing offsets. Committing after processing gives at-least-once delivery, so handlers should tolerate duplicates. Replication keeps copies of each partition on several brokers so that data survives the loss of one. Retention is based on time or size, which allows consumers to replay old events.
