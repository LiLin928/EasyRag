"""Agent Pydantic schemas。"""
from datetime import datetime
from pydantic import BaseModel, Field
from typing import Optional


class AgentCreate(BaseModel):
    """创建智能体请求体。"""
    name: str = Field(..., min_length=1, max_length=100, description="智能体名称")
    desc: str = Field(default="", max_length=500, description="智能体描述")
    model: str = Field(default="gpt-4o", description="模型名称")
    prompt: str = Field(default="", max_length=2000, description="系统提示词")
    temp: float = Field(default=0.7, ge=0, le=2, description="温度参数")
    maxtok: str = Field(default="2048", description="最大 Token 数")
    tools: list[str] = Field(default=[], description="工具 ID 列表")
    kbs: list[str] = Field(default=[], description="知识库 ID 列表")
    wfs: list[str] = Field(default=[], description="工作流 ID 列表")
    mcps: list[str] = Field(default=[], description="MCP ID 列表")
    skills: list[str] = Field(default=[], description="技能 ID 列表")
    enabled: bool = Field(default=True, description="是否启用")


class AgentUpdate(BaseModel):
    """更新智能体请求体。"""
    name: str | None = Field(None, min_length=1, max_length=100, description="智能体名称")
    desc: str | None = Field(None, max_length=500, description="智能体描述")
    model: str | None = Field(None, description="模型名称")
    prompt: str | None = Field(None, max_length=2000, description="系统提示词")
    temp: float | None = Field(None, ge=0, le=2, description="温度参数")
    maxtok: str | None = Field(None, description="最大 Token 数")
    tools: list[str] | None = Field(None, description="工具 ID 列表")
    kbs: list[str] | None = Field(None, description="知识库 ID 列表")
    wfs: list[str] | None = Field(None, description="工作流 ID 列表")
    mcps: list[str] | None = Field(None, description="MCP ID 列表")
    skills: list[str] | None = Field(None, description="技能 ID 列表")
    enabled: bool | None = Field(None, description="是否启用")


class AgentOut(BaseModel):
    """智能体响应体。"""
    id: str
    name: str
    desc: str
    model: str
    prompt: str
    temp: float
    maxtok: str
    tools: list[str]
    kbs: list[str]
    wfs: list[str]
    mcps: list[str]
    skills: list[str]
    enabled: bool
    lastActive: str
    createdAt: datetime | None