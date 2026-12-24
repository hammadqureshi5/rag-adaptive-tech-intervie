---
skill: python
title: "Concurrency and the GIL in Python"
tier: 3
---
In the standard CPython build, the global interpreter lock allows only one thread to execute Python bytecode at a time. Threads therefore do not speed up CPU-bound Python code, but they help with I/O-bound work because the lock is released while waiting. Multiprocessing avoids the lock by using separate processes, at the cost of memory and of serialising data between them. The asyncio library runs many I/O-bound tasks on one thread by switching at await points. A blocking call inside a coroutine stalls the whole event loop, so it should be moved to a thread or process pool. The right choice depends on whether the workload is limited by CPU or by waiting.
