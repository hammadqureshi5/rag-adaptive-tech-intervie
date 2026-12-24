---
skill: react
title: "State and rendering in React"
tier: 1
---
A React component describes the interface as a function of its props and state. Changing state through its setter schedules a new render, whereas mutating the state object directly does not. Props are passed from parent to child and must be treated as read-only. Keys help React match list items between renders, so they should be stable and unique rather than array indexes when the order can change. When two components need the same data, the state is lifted to their closest common parent. Values that can be computed from existing props or state should not be stored as separate state.
