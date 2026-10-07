"""Load the single application-bundled skill, independently of working directory."""

from dataclasses import dataclass
from hashlib import sha256
from importlib.resources import files

from ..schemas import SkillVersion


@dataclass(frozen=True)
class ResearchSkill:
    instructions: str
    version: SkillVersion


def load_research_skill() -> ResearchSkill:
    content = files("baoyan.modules.xiaohongshu").joinpath(
        "skills", "xhs-research", "SKILL.md",
    ).read_bytes()
    return ResearchSkill(
        instructions=content.decode("utf-8"),
        version=SkillVersion(name="xhs-research", sha256=sha256(content).hexdigest()),
    )
