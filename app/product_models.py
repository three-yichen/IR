"""Public request models for the CodeIR product API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


Method = Literal["A", "B", "C", "D", "E", "D+"]


class RegisterProjectRequest(BaseModel):
    path: str = Field(min_length=1)


class IndexRequest(BaseModel):
    revision: str = "HEAD"
    include_dense: bool = True
    force: bool = False


class SearchRequest(BaseModel):
    project_id: str = Field(min_length=1)
    query: str = Field(min_length=2)
    method: Method = "D+"
    revision: str = "HEAD"
    top_k: int = Field(default=10, ge=1, le=50)
    include_functions: bool = True
    context_budget_tokens: int = Field(default=5000, ge=500, le=50000)


class RepairRequest(BaseModel):
    issue: str = Field(min_length=5)
    method: Method = "D+"
    revision: str = "HEAD"
    test_command: str | None = None
    test_python_path: str | None = None
    target_tests: list[str] = Field(default_factory=list)
    regression_tests: list[str] = Field(default_factory=list)
    max_attempts: int = Field(default=2, ge=1, le=3)
    codex_timeout_seconds: int = Field(default=600, ge=30, le=3600)
    test_timeout_seconds: int = Field(default=1200, ge=10, le=7200)
    context_budget_tokens: int = Field(default=5000, ge=500, le=50000)

    @field_validator("test_command")
    @classmethod
    def test_command_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("test_command cannot be blank")
        return value.strip() if value else None

    @field_validator("test_python_path")
    @classmethod
    def python_path_not_blank(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class RetryTestsRequest(BaseModel):
    test_command: str | None = None
    test_python_path: str | None = None
    target_tests: list[str] | None = None
    regression_tests: list[str] | None = None
    test_timeout_seconds: int = Field(default=1200, ge=10, le=7200)

    @field_validator("test_command", "test_python_path")
    @classmethod
    def optional_path_or_command(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class ApplyPatchRequest(BaseModel):
    expected_head: str | None = None
    allow_same_files_dirty: bool = False


class RollbackRequest(BaseModel):
    expected_head: str | None = None
