"""章节元数据服务层。

提供章节元数据的创建、更新、查询等业务逻辑。
"""
import uuid
from typing import List, Optional, Dict
import jieba.analyse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.section_metadata import SectionMetadata
from app.models.tree_node import TreeNode
from app.models.document import Document
from app.schemas.section_metadata import SectionMetadataCreate


class SectionMetadataService:
    """章节元数据服务类。

    提供章节元数据的业务逻辑，包括：
    - 创建章节元数据
    - 提取关键词（使用 jieba 分词）
    - 维护父子章节关系
    - 更新摘要
    """

    def __init__(self, db: AsyncSession):
        """初始化服务。

        Args:
            db: 异步数据库会话。
        """
        self.db = db

    async def create_section_metadata(
        self,
        document_id: str,
        tree_nodes: List[TreeNode],
        extract_keywords: bool = True
    ) -> List[SectionMetadata]:
        """为文档树的节点创建章节元数据。

        Args:
            document_id: 文档 ID。
            tree_nodes: 文档树节点列表。
            extract_keywords: 是否提取关键词，默认为 True。

        Returns:
            创建的章节元数据列表。
        """
        # 1. 创建章节元数据记录
        metadata_list = []
        node_to_metadata = {}

        for node in tree_nodes:
            # 提取关键词
            keywords = []
            if extract_keywords and node.title:
                keywords = self._extract_keywords(node.title, node.parent_content or "")

            # 创建元数据记录
            metadata = SectionMetadata(
                document_id=uuid.UUID(document_id),
                tree_node_id=node.id,
                level=node.level + 1,  # TreeNode.level 从 0 开始，章节层级从 1 开始
                title=node.title,
                keywords=keywords,
            )
            self.db.add(metadata)
            metadata_list.append(metadata)
            node_to_metadata[node.id] = metadata

        await self.db.flush()

        # 2. 填充父子关系
        await self._fill_parent_relations(tree_nodes, node_to_metadata)

        await self.db.commit()
        return metadata_list

    def _extract_keywords(
        self,
        title: str,
        content: str,
        top_k: int = 5
    ) -> List[str]:
        """使用 jieba 分词提取关键词。

        Args:
            title: 章节标题。
            content: 章节内容。
            top_k: 返回的关键词数量，默认为 5。

        Returns:
            关键词列表。
        """
        # 拼接标题和内容
        text = f"{title}\n{content}"

        # 使用 TF-IDF 提取关键词
        keywords = jieba.analyse.extract_tags(
            text,
            topK=top_k,
            withWeight=False,
            allowPOS=('n', 'vn', 'v', 'ns', 'nt', 'nz')  # 只提取名词、动词等
        )

        return list(keywords)

    async def _fill_parent_relations(
        self,
        tree_nodes: List[TreeNode],
        node_to_metadata: Dict[uuid.UUID, SectionMetadata]
    ) -> None:
        """填充父子章节关系。

        Args:
            tree_nodes: 文档树节点列表。
            node_to_metadata: 节点 ID 到章节元数据的映射。
        """
        # 构建节点 ID 到父节点 ID 的映射
        node_to_parent = {}
        for node in tree_nodes:
            if node.parent_id:
                node_to_parent[node.id] = node.parent_id

        # 填充父章节 ID
        for node_id, parent_node_id in node_to_parent.items():
            if node_id in node_to_metadata and parent_node_id in node_to_metadata:
                node_to_metadata[node_id].parent_section_id = node_to_metadata[parent_node_id].id

    async def update_summary(
        self,
        section_id: str,
        summary: str,
        summary_model: str
    ) -> Optional[SectionMetadata]:
        """更新章节摘要。

        Args:
            section_id: 章节元数据 ID。
            summary: 摘要内容。
            summary_model: 生成摘要的模型名称。

        Returns:
            更新后的章节元数据，如果不存在则返回 None。
        """
        result = await self.db.execute(
            select(SectionMetadata).where(SectionMetadata.id == uuid.UUID(section_id))
        )
        metadata = result.scalar_one_or_none()

        if not metadata:
            return None

        metadata.summary = summary
        metadata.summary_model = summary_model
        await self.db.commit()
        await self.db.refresh(metadata)

        return metadata

    async def get_by_document(
        self,
        document_id: str,
        level: Optional[int] = None
    ) -> List[SectionMetadata]:
        """获取文档的章节元数据列表。

        Args:
            document_id: 文档 ID。
            level: 章节层级过滤，如果为 None 则返回所有层级。

        Returns:
            章节元数据列表。
        """
        query = select(SectionMetadata).where(
            SectionMetadata.document_id == uuid.UUID(document_id)
        )

        if level is not None:
            query = query.where(SectionMetadata.level == level)

        query = query.order_by(SectionMetadata.level, SectionMetadata.created_at)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_by_tree_node(
        self,
        tree_node_id: str
    ) -> Optional[SectionMetadata]:
        """根据文档树节点获取章节元数据。

        Args:
            tree_node_id: 文档树节点 ID。

        Returns:
            章节元数据，如果不存在则返回 None。
        """
        result = await self.db.execute(
            select(SectionMetadata).where(
                SectionMetadata.tree_node_id == uuid.UUID(tree_node_id)
            )
        )
        return result.scalar_one_or_none()

    async def get_sections_without_summary(
        self,
        document_id: str
    ) -> List[SectionMetadata]:
        """获取文档中未生成摘要的章节元数据。

        Args:
            document_id: 文档 ID。

        Returns:
            未生成摘要的章节元数据列表。
        """
        result = await self.db.execute(
            select(SectionMetadata).where(
                SectionMetadata.document_id == uuid.UUID(document_id),
                SectionMetadata.summary.is_(None)
            )
        )
        return list(result.scalars().all())

    async def delete_by_document(self, document_id: str) -> int:
        """删除文档的所有章节元数据。

        Args:
            document_id: 文档 ID。

        Returns:
            删除的记录数。
        """
        result = await self.db.execute(
            select(SectionMetadata).where(
                SectionMetadata.document_id == uuid.UUID(document_id)
            )
        )
        metadata_list = list(result.scalars().all())
        count = len(metadata_list)

        for metadata in metadata_list:
            await self.db.delete(metadata)

        await self.db.commit()
        return count