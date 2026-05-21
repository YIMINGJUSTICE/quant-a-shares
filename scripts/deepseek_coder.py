"""DeepSeek代码生成工具。Claude调用此脚本让DeepSeek写代码。"""
import json
import os
import sys

import openai
from dotenv import load_dotenv

load_dotenv()

client = openai.OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)


def generate_code(prompt: str, max_tokens: int = 4096) -> str:
    """调用DeepSeek生成代码，返回纯文本响应。"""
    resp = client.chat.completions.create(
        model="deepseek-chat",
        max_tokens=max_tokens,
        temperature=0.1,
        messages=[
            {"role": "system", "content": (
                "你是一个高级Python开发者。根据需求直接输出代码，不加任何解释。"
                "如果需要输出多个文件，用 `### FILE: path/to/file.py` 分隔。"
                "代码风格：PEP 8，中文注释，类型注解，简洁高效。"
            )},
            {"role": "user", "content": prompt},
        ],
    )
    return resp.choices[0].message.content


if __name__ == "__main__":
    prompt = sys.stdin.read() if not sys.stdin.isatty() else sys.argv[1]
    print(generate_code(prompt))
