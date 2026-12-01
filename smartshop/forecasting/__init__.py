"""Demand forecasting engine (Phase 5). Pure Python + NumPy: no Streamlit, no SQLite, and no
interpolation methods (those belong to the SCL Methods Lab, smartshop.numerics — D-011, D-040).

Modules:
  series      prepare a monthly series (window, missing months, partial month, clipping)
  quality     data-quality flags (short history, zeros, outliers, irregularity, staleness)
  methods     candidate methods (baselines first)
  evaluation  rolling-origin holdout testing and error metrics
  engine      method selection, manual override, past-error ranges, explanations

Change ALGORITHM_VERSION whenever a change could alter any forecast; it is stored with every run.
"""

ALGORITHM_VERSION = "1.0.0"
