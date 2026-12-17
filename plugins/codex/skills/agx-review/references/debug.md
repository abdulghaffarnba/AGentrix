This task is a BUG. Follow these rules instead of guessing at a fix:
1. Reproduce first: write a test that fails because of the bug. Do not change source code before you have it.
2. Find the root cause, not the symptom. Trace the failing path; state the cause in one sentence.
3. Fix the cause with the smallest change. Do not refactor unrelated code in the same change.
4. Keep the reproducing test as a regression test, and make sure it now passes.
5. Check for the same bug pattern nearby (same function family, copy-pasted code) and list any you find as follow-ups instead of fixing them.
6. In your handoff, include the line "Root cause: <one sentence>".
