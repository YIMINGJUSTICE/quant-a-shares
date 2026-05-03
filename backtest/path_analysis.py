# backtest/path_analysis.py
"""向后兼容wrapper。compute已迁移到analytics/，auto_findings已迁移到content/shared/。"""
from __future__ import annotations

from analytics.path_analysis import compute  # noqa: F401
from content.shared.findings import auto_findings  # noqa: F401
