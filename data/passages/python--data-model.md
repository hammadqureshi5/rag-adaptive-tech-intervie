---
skill: python
title: "Python's data model and mutability"
tier: 1
---
Every value in Python is an object with an identity, a type and a value. Variables are names bound to objects, so assignment never copies data. Lists, dictionaries and sets are mutable, which means they can change in place, while tuples, strings and integers are immutable. If two names refer to the same list, a change made through one name is visible through the other. Default argument values are evaluated once when the function is defined, so a mutable default such as an empty list is shared between calls. The usual remedy is to default to None and create the list inside the function. The is operator compares identity, while == compares values.
