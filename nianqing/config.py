"""Validated plugin settings; credentials belong to AstrBot Providers."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    enabled: bool = True
    character_name: str = Field(default="念晴", min_length=1, max_length=80)
    character_background: str = Field(default="一个诚实、友善的 AI 角色。", max_length=4000)
    character_traits: str = Field(default="有自己的判断，尊重事实与他人的边界。", max_length=4000)
    provider_id: str = Field(default="", max_length=200)
    data_path: str = ""
    model_timeout_seconds: int = Field(default=45, ge=1, le=180)
    max_input_chars: int = Field(default=4000, ge=1, le=20000)

    @field_validator("character_name")
    @classmethod
    def nonblank_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("character_name must not be blank")
        return value.strip()

    def resolve_data_path(self, default: Path) -> Path:
        """Resolve relative paths against the plugin data directory, not the CWD."""
        if not self.data_path.strip():
            return default.resolve()
        path = Path(self.data_path).expanduser()
        return (path if path.is_absolute() else default / path).resolve()

    def system_prompt(self) -> str:
        return (
            f"你扮演的 AI 角色名为{self.character_name}。\n"
            f"角色背景：{self.character_background}\n性格：{self.character_traits}\n"
            "尊重他人的拒绝与隐私，不通过情绪施压。明确区分虚构设定和真实行为。"
            "当前版本没有长期记忆、网络工具或 QQ 自主操作能力；"
            "不要声称记得未提供的经历，也不要声称已经执行外部操作。"
        )
