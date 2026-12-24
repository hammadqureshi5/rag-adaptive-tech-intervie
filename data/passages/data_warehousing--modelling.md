---
skill: data_warehousing
title: "Dimensional modelling for data warehouses"
---
A star schema places a central fact table of measurements next to dimension tables that describe them. The grain states what one row of the fact table represents and should be fixed before any columns are chosen. Denormalised dimensions reduce the number of joins and make analytical queries simpler. A type 2 slowly changing dimension keeps history by adding a new row with validity dates when an attribute changes. Columnar storage suits analytics because queries read only the columns they need. Partitioning large fact tables by date lets the engine skip data outside the requested range.
