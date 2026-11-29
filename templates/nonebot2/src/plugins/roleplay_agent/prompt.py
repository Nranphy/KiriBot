"""群聊角色 Agent 的系统提示词"""

from pathlib import Path

from .const import AGENTS_PROMPT, DEFAULT_SOUL


def build_prompt_block(name: str, description: str, content: str) -> str:
    """将提示词正文放入带说明的命名块中"""
    body = content.rstrip("\r\n")
    return f'<{name} description="{description}">\n{body}\n</{name}>'


def load_prompt(data_dir: Path) -> str:
    """将内置群聊规则和实例的角色设定依次组装为系统提示词"""
    path = data_dir / "roleplay_agent" / "SOUL.md"
    try:
        soul = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        soul = DEFAULT_SOUL
    if not soul.strip():
        raise ValueError(f"灵魂提示词为空：{path}")
    return "\n".join(
        (
            build_prompt_block("AGENTS.md", "系统提示词", AGENTS_PROMPT),
            build_prompt_block(
                "SOUL.md", "灵魂提示词，你应该尽可能遵守这里的人格特点进行回复。", soul
            ),
        )
    )
