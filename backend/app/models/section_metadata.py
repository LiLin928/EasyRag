"""章节元数据 ORM 模型。

用于存储文档章节的结构化元数据，包括层级、标题、关键词、摘要等信息。
支持检索增强、导航式检索和结果展示优化。
"""
import uuid
from typing import Optional, List

from sqlalchemy import ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPk


class SectionMetadata(Base, UUIDPk, TimestampMixin):
    """章节元数据表。

    存储文档章节的结构化元数据，用于检索增强和导航优化。

    Attributes:
        document_id: 所属文档（FK documents.id，级联删除）。
        tree_node_id: 关联的文档树节点（FK doc_tree_nodes.id，删除置空）。
        level: 章节层级（1=章，2=节，3=条）。
        title: 章节标题。
        parent_section_id: 父章节 ID（自引用 FK，删除置空）。
        keywords: 规则提取的关键词数组。
        summary: LLM 生成的摘要（异步填充）。
        summary_model: 生成摘要的模型名称。
        metadata: 其他扩展字段（如章节类型、重要程度）。
    """

    __tablename__ = "section_metadata"

    # 章节基本信息
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        comment="所属文档 ID"
    )
    tree_node_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("doc_tree_nodes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="关联的文档树节点 ID"
    )
    level: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
        comment="章节层级（1=章，2=节，3=条）"
    )
    title: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="章节标题"
    )
    parent_section_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("section_metadata.id", ondelete="SET NULL"),
        nullable=True,
        comment="父章节 ID"
    )

    # 关键词和摘要
    keywords: Mapped[List[str]] = mapped_column(
        ARRAY(Text),
        server_default="{}",
        comment="规则提取的关键词数组"
    )
    summary: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="LLM 生成的摘要"
    )
    summary_model: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="生成摘要的模型名称"
    )

    # 扩展元数据
    metadata_: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        server_default="{}",
        comment="其他扩展字段"
    )

    # 关系映射
    document = relationship("Document", back_populates="section_metadata_list")
    tree_node = relationship("TreeNode", back_populates="section_metadata")
    parent_section = relationship(
        "SectionMetadata",
        remote_side="SectionMetadata.id",
        back_populates="child_sections"
    )
    child_sections = relationship(
        "SectionMetadata",
        back_populates="parent_section",
        cascade="all, delete-orphan",
        passive_deletes=True
    )
    chunks = relationship(
        "Chunk",
        back_populates="section_metadata",
        cascade="all, delete-orphan",
        passive_deletes=True
    )