"""公众号Markdown长文生成。"""
import os
from jinja2 import Environment, FileSystemLoader


def render_article(data: dict) -> str:
    """用Jinja2渲染Markdown模板，输出公众号长文。

    Args:
        data: 包含所有模板变量的字典。

    Returns:
        渲染后的Markdown字符串。
    """
    template_dir = os.path.join(os.path.dirname(__file__), "templates")
    env = Environment(
        loader=FileSystemLoader(template_dir),
        keep_trailing_newline=True,
    )
    template = env.get_template("article_template.md")
    return template.render(**data)
