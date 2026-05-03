"""向后兼容wrapper。实际实现已迁移到 content/xiaohongshu/post.py。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from content.xiaohongshu.post import generate  # noqa: F401

# 保留CLI入口
if __name__ == "__main__":
    from content.xiaohongshu.post import main
    main()
