---
skill: sql
title: "Joins and aggregation in SQL"
tier: 1
---
An inner join returns only rows that match in both tables. A left join keeps every row of the left table and fills the right-hand columns with NULL when nothing matches. GROUP BY collapses rows that share the same values so that aggregate functions such as COUNT and SUM can be applied to each group. WHERE filters rows before grouping, while HAVING filters groups after aggregation. Putting a condition on the right table in the WHERE clause of a left join removes the unmatched rows and in effect turns it into an inner join. COUNT(column) ignores NULL values, whereas COUNT(*) counts every row.
