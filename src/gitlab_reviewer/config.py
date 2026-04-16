from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # GitLab
    gitlab_url: str = Field(default="https://gitlab.com", description="GitLab instance base URL")
    gitlab_token: str = Field(description="GitLab personal access token or bot token")
    webhook_secret: str = Field(default="", description="GitLab webhook secret token for validation")

    # OpenAI
    openai_api_key: str = Field(description="OpenAI API key")
    openai_model: str = Field(default="gpt-4o", description="OpenAI model to use for reviews")

    # Review behaviour
    context_lines: int = Field(default=10, description="Lines of context to fetch around each hunk")
    max_file_size_kb: int = Field(default=500, description="Skip files larger than this (KB)")
    bot_comment_marker: str = Field(
        default="<!-- gitlab-reviewer-bot -->",
        description="HTML marker embedded in every bot comment for identification",
    )
    review_rules_path: str = Field(
        default="review_rules.md",
        description="Path to a Markdown file containing custom review rules",
    )


settings = Settings()  # type: ignore[call-arg]
