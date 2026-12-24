---
skill: git
title: "Branching, merging and history in Git"
---
A Git commit records a snapshot of the project together with a pointer to its parent commits. A branch is a movable pointer to a commit, which makes creating one cheap. Merging joins two histories and may add a merge commit, while rebasing replays commits onto a new base to produce a linear history. Rebasing commits that others have already pulled rewrites shared history and causes confusion. A conflict arises when two branches change the same lines, and a person has to decide on the result. Reverting creates a new commit that undoes an earlier one, so it is safe on shared branches, unlike resetting published history.
