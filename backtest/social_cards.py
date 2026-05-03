"""向后兼容wrapper。实际实现已迁移到 content/xiaohongshu/cards.py。"""
from content.xiaohongshu.cards import (  # noqa: F401
    generate_social_cards,
    generate_analysis_panel,
    generate_rolling_panel,
    generate_explainer_card,
    generate_disclaimer_card,
    render_multi_nav_card,
)
