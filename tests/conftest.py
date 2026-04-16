"""
Set required environment variables before any gitlab_reviewer module is imported.

pydantic-settings builds the Settings singleton at import time. If a real .env
file is present on disk, its values would otherwise leak into the test suite.
Setting the vars here (via os.environ) gives them priority over the .env file.
"""
import os

os.environ.setdefault("GITLAB_TOKEN", "test-token")
os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("WEBHOOK_SECRET", "")
