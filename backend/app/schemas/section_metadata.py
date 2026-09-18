"""章节元数据 Pydantic Schema。

定义章节元数据的请求和响应模型。
"""
from datetime import datetime
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field


class SectionMetadataBase(BaseModel):
    """章节元数据基础模型。"""

    level: int = Field(..., description="章节层级（1=章，2=节，3=条）", ge=1, le=10)
    title: str = Field(..., description="章节标题", max_length=500)
    parent_section_id: Optional[str] = Field(None, description="父章节 ID")
    keywords: List[str] = Field(default_factory=list, description="关键词列表")
    summary: Optional[str] = Field(None, description="章节摘要")
    summary_model: Optional[str] = Field(None, description="生成摘要的模型名称")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="扩展元数据")


class SectionMetadataCreate(SectionMetadataBase):
    """创建章节元数据请求模型。"""

    document_id: str = Field(..., description="所属文档 ID")
    tree_node_id: Optional[str] = Field(None, description="关联的文档树节点 ID")


class SectionMetadataUpdate(BaseModel):
    """更新章节元数据请求模型。"""

    title: Optional[str] = Field(None, description="章节标题", max_length=500)
    keywords: Optional[List[str]] = Field(None, description="关键词列表")
    summary: Optional[str] = Field(None, description="章节摘要")
    summary_model: Optional[str] = Field(None, description="生成摘要的模型名称")
    metadata: Optional[Dict[str, Any]] = Field(None, description="扩展元数据")


class SectionMetadataResponse(SectionMetadataBase):
    """章节元数据响应模型。"""

    id: str = Field(..., description="章节元数据 ID")
    document_id: str = Field(..., description="所属文档 ID")
    tree_node_id: Optional[str] = Field(None, description="关联的文档树节点 ID")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")

    class Config:
        """Pydantic 配置。"""

        from_attributes = True


class SectionMetadataInfo(BaseModel):
    """简化的章节元数据信息（用于检索结果）。"""

    section_id: str = Field(..., description="章节元数据 ID")
    level: int = Field(..., description="章节层级")
    title: str = Field(..., description="章节标题")
    keywords: List[str] = Field(default_factory=list, description="关键词列表")
    summary: Optional[str] = Field(None, description="章节摘要")
    parent_section: Optional[str] = Field(None, description="父章节标题")


class SectionMetadataListResponse(BaseModel):
    """章节元数据列表响应模型。"""

    items: List[SectionMetadataResponse] = Field(..., description="章节元数据列表")
    total: int = Field(..., description="总数")
    page: int = Field(default=1, description="当前页码")
    page_size: int = Field(default=20, description="每页大小")