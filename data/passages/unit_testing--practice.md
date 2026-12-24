---
skill: unit_testing
title: "Writing useful automated tests"
---
A unit test checks one behaviour in isolation and should run quickly and give the same result every time. Tests that assert on observable behaviour survive refactoring better than tests tied to implementation details. Replacing slow or unpredictable dependencies with test doubles keeps tests fast, but too many mocks can hide integration faults. In interface tests, finding elements by role or label mirrors how people use the page. Covering boundary values and error paths often finds more defects than adding further normal cases. High coverage shows that code was executed, not that its results were checked.
