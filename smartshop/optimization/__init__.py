"""Purchase recommendation (Phase 6): targets, priority allocation of whole packs under budget and
storage limits, and an independent constraint validator. Pure functions: no Streamlit, no SQLite.

The allocator is a transparent priority heuristic, NOT a guaranteed optimum (see allocator.py and
DECISION_LOG D-046). Change ALGORITHM_VERSION whenever a change could alter a recommendation.
"""

ALGORITHM_VERSION = "1.1.0"   # 1.1.0: three passes (protect, cover, buffer)
