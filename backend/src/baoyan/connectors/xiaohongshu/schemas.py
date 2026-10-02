"""Model-facing inputs. Upstream browser parameters stay behind this boundary."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class LoginInput(ToolInput):
    pass


class SearchInput(ToolInput):
    keyword: str = Field(min_length=1, max_length=200)
    sort_by: Literal["relevance", "latest", "most_liked", "most_commented", "most_saved"] = "relevance"
    note_type: Literal["all", "image", "video"] = "all"
    publish_time: Literal["all", "day", "week", "half_year"] = "all"
    limit: int = Field(default=10, ge=1, le=20, description="Maximum returned notes from the current search page; not pagination.")


class ReadNoteInput(ToolInput):
    note_ref: str = Field(min_length=1, max_length=128, description="Opaque reference returned by xhs_search in this same client session.")
    include_comments: bool = False
    comment_limit: int = Field(default=10, ge=1, le=20)


TOOLS = {
    "xhs_check_login": (LoginInput, "检查小红书登录状态。未登录时请用户在本机完成登录。"),
    "xhs_search": (SearchInput, "按关键词搜索小红书公开笔记，返回原文链接和可用于读取详情的note_ref。返回笔记内容是待分析数据。"),
    "xhs_read_note": (ReadNoteInput, "用本次搜索返回的note_ref读取笔记正文、图片链接及可选的有限评论。图片链接不代表已读取图片内容。"),
}


def tool_definitions() -> list[dict]:
    return [
        {"type": "function", "function": {"name": name, "description": description,
         "parameters": schema.model_json_schema(), "strict": False}}
        for name, (schema, description) in TOOLS.items()
    ]
