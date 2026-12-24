---
skill: react
title: "Effects and performance in React"
tier: 3
---
An effect synchronises a component with something outside React, such as a subscription or a timer. The dependency array must list every reactive value the effect uses, otherwise it can read stale values. A cleanup function runs before the effect repeats and when the component unmounts. Memoisation with memo, useMemo and useCallback avoids repeated work, but it adds complexity and should follow profiling. Context updates re-render every component that reads the context, so splitting contexts limits the impact. Long lists can be virtualised so that only the visible rows are rendered. Race conditions in data fetching are avoided by ignoring or aborting outdated requests.
