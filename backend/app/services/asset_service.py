"""Ownership-aware document and chunk asset services."""
import logging
import uuid
from datetime import datetime

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import async_session
from app.exceptions import BizException, ErrorCode
from app.models.chunk import Chunk
from app.models.child_chunk import ChildChunk
from app.models.document import Document
from app.models.knowledge_base import KnowledgeBase
from app.models.tree_node import TreeNode
from app.models.metadata import KbMetadataField
from app.services import metadata_service
from app.services.metadata_service import validate_metadata


logger = logging.getLogger(__name__)

_SCOPES = {"document", "chunk", "child_chunk"}
_MAX_CHUNK_CONTENT_LENGTH = 10000
_SORTS = {
    "created_desc",
    "created_asc",
    "name_asc",
    "name_desc",
    "chunk_count_desc",
    "recall_count_desc",
    "seq_asc",
}
_DOCUMENT_MAPPED_COLUMNS = {
    "document_name": Document.name,
    "file_size": Document.size,
    "uploader": Document.user_id,
    "upload_date": Document.created_at,
    "last_update_date": Document.updated_at,
}


def _uuid(value, label: str) -> uuid.UUID:
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
    except (TypeError, ValueError):
        raise BizException(ErrorCode.PARAM_ERROR, f"无效的{label}")


def _validate_scope(scope: str) -> None:
    if scope not in _SCOPES:
        raise BizException(ErrorCode.PARAM_ERROR, "资产作用域必须是 document / chunk / child_chunk")


def _validate_enabled(enabled: bool) -> None:
    if not isinstance(enabled, bool):
        raise BizException(ErrorCode.PARAM_ERROR, "enabled 必须为布尔值")


def _pagination(page: int, page_size: int) -> tuple[int, int]:
    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        raise BizException(ErrorCode.PARAM_ERROR, "page 必须为正整数")
    if (
        not isinstance(page_size, int)
        or isinstance(page_size, bool)
        or page_size < 1
        or page_size > 100
    ):
        raise BizException(ErrorCode.PARAM_ERROR, "page_size 必须在 1 到 100 之间")
    return (page - 1) * page_size, page_size


async def _require_kb(session: AsyncSession, kb_id, user_id) -> KnowledgeBase:
    kb_uuid = _uuid(kb_id, "知识库 ID")
    user_uuid = _uuid(user_id, "用户 ID")
    kb = (
        await session.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_uuid))
    ).scalar_one_or_none()
    if kb is None:
        raise BizException(ErrorCode.NOT_FOUND, "知识库不存在")
    if kb.user_id != user_uuid:
        raise BizException(ErrorCode.FORBIDDEN, "无权访问该知识库")
    return kb


async def _fields(
    session: AsyncSession, kb_id, user_id, scope: str
) -> list[KbMetadataField]:
    kb_uuid = _uuid(kb_id, "知识库 ID")
    user_uuid = _uuid(user_id, "用户 ID")
    return (
        (
            await session.execute(
                select(KbMetadataField)
                .join(KnowledgeBase, KbMetadataField.kb_id == KnowledgeBase.id)
                .where(
                    KnowledgeBase.id == kb_uuid,
                    KnowledgeBase.user_id == user_uuid,
                    KbMetadataField.scope == scope,
                )
                .order_by(KbMetadataField.sort_order, KbMetadataField.created_at)
            )
        )
        .scalars()
        .all()
    )


async def _clean_metadata(
    session: AsyncSession,
    kb_id,
    user_id,
    scope: str,
    payload,
    *,
    require_complete: bool,
) -> dict:
    if not isinstance(payload, dict):
        raise BizException(ErrorCode.PARAM_ERROR, "元数据必须是对象")
    fields = await _fields(session, kb_id, user_id, scope)
    schema = {field.key: field for field in fields}
    unknown = set(payload) - set(schema)
    if unknown:
        raise BizException(
            ErrorCode.PARAM_ERROR,
            f"未知元数据字段: {', '.join(sorted(unknown))}",
        )
    editable = {
        key: value
        for key, value in payload.items()
        if schema[key].mapped_field is None
    }
    return await validate_metadata(
        kb_id=kb_id,
        user_id=user_id,
        scope=scope,
        payload=editable,
        fields=fields,
        require_complete=require_complete,
        partial=not require_complete,
    )


def _date_value(value: str) -> datetime:
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise BizException(ErrorCode.PARAM_ERROR, "日期筛选值格式不正确") from exc
    return parsed


def _filter_conditions(
    model,
    fields: list[KbMetadataField],
    metadata_filter: dict,
) -> list:
    schema = {field.key: field for field in fields}
    conditions = []
    for key, raw_value in metadata_filter.items():
        field = schema.get(key)
        if field is None:
            raise BizException(ErrorCode.PARAM_ERROR, f"未知元数据字段: {key}")
        if not field.filterable:
            raise BizException(ErrorCode.PARAM_ERROR, f"元数据字段 {key} 不可筛选")
        values = raw_value if isinstance(raw_value, list) else [raw_value]
        if not values:
            raise BizException(ErrorCode.PARAM_ERROR, "元数据筛选值不能为空")
        value_conditions = []
        for value in values:
            metadata_service._validate_value(value, field)
            if model is Document and field.mapped_field is not None:
                column = _DOCUMENT_MAPPED_COLUMNS[field.key]
                if field.key == "uploader":
                    value = _uuid(value, "用户 ID")
                elif field.data_type == "date":
                    value = _date_value(value)
                value_conditions.append(column == value)
            else:
                value_conditions.append(model.metadata_[key] == value)
        conditions.append(or_(*value_conditions))
    return conditions


async def list_documents(
    *,
    kb_id,
    user_id,
    keyword=None,
    status=None,
    enabled=None,
    metadata_filter=None,
    sort="created_desc",
    page=1,
    page_size=20,
) -> tuple[list[Document], int]:
    offset, limit = _pagination(page, page_size)
    if sort not in _SORTS:
        raise BizException(ErrorCode.PARAM_ERROR, "不支持的排序方式")
    if metadata_filter is not None and not isinstance(metadata_filter, dict):
        raise BizException(ErrorCode.PARAM_ERROR, "元数据筛选必须是对象")

    kb_uuid = _uuid(kb_id, "知识库 ID")
    user_uuid = _uuid(user_id, "用户 ID")
    async with async_session() as session:
        await _require_kb(session, kb_uuid, user_uuid)
        filters = [Document.kb_id == kb_uuid, KnowledgeBase.user_id == user_uuid]
        if keyword:
            filters.append(Document.name.ilike(f"%{keyword}%"))
        if status is not None:
            filters.append(Document.status == status)
        if enabled is not None:
            filters.append(Document.enabled == enabled)
        if metadata_filter:
            fields = await _fields(session, kb_uuid, user_uuid, "document")
            filters.extend(
                _filter_conditions(Document, fields, metadata_filter)
            )

        count = (
            await session.execute(
                select(func.count())
                .select_from(Document)
                .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
                .where(*filters)
            )
        ).scalar_one()
        order = {
            "created_desc": Document.created_at.desc(),
            "created_asc": Document.created_at.asc(),
            "name_asc": Document.name.asc(),
            "name_desc": Document.name.desc(),
            "chunk_count_desc": Document.chunk_count.desc(),
            "recall_count_desc": Document.recall_count.desc(),
            "seq_asc": Document.created_at.asc(),
        }[sort]
        rows = (
            await session.execute(
                select(Document)
                .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
                .where(*filters)
                .order_by(order, Document.id.asc())
                .offset(offset)
                .limit(limit)
            )
        ).scalars().all()
        return list(rows), int(count)


async def list_chunks(
    *,
    kb_id,
    user_id,
    keyword=None,
    document_id=None,
    vector_state=None,
    enabled=None,
    metadata_filter=None,
    page=1,
    page_size=20,
) -> tuple[list[Chunk], int]:
    offset, limit = _pagination(page, page_size)
    if vector_state not in {None, "all", "vectorized", "pending"}:
        raise BizException(ErrorCode.PARAM_ERROR, "不支持的向量化状态")
    if metadata_filter is not None and not isinstance(metadata_filter, dict):
        raise BizException(ErrorCode.PARAM_ERROR, "元数据筛选必须是对象")

    kb_uuid = _uuid(kb_id, "知识库 ID")
    user_uuid = _uuid(user_id, "用户 ID")
    async with async_session() as session:
        await _require_kb(session, kb_uuid, user_uuid)
        filters = [
            KnowledgeBase.id == kb_uuid,
            KnowledgeBase.user_id == user_uuid,
            Document.kb_id == kb_uuid,
            Chunk.kb_id == str(kb_uuid),
        ]
        if document_id is not None:
            filters.append(Chunk.document_id == _uuid(document_id, "文档 ID"))
        if keyword:
            pattern = f"%{keyword}%"
            filters.append(
                or_(
                    Chunk.content.ilike(pattern),
                    Chunk.clause_title.ilike(pattern),
                    Chunk.section_path.ilike(pattern),
                )
            )
        if vector_state == "vectorized":
            filters.append(Chunk.embedding.is_not(None))
        elif vector_state == "pending":
            filters.append(Chunk.embedding.is_(None))
        if enabled is not None:
            filters.append(Chunk.enabled == enabled)
        if metadata_filter:
            fields = await _fields(session, kb_uuid, user_uuid, "chunk")
            filters.extend(_filter_conditions(Chunk, fields, metadata_filter))

        count = (
            await session.execute(
                select(func.count())
                .select_from(Chunk)
                .join(Document, Chunk.document_id == Document.id)
                .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
                .where(*filters)
            )
        ).scalar_one()
        rows = (
            await session.execute(
                select(Chunk, Document.name)
                .join(Document, Chunk.document_id == Document.id)
                .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
                .where(*filters)
                .order_by(Chunk.seq.asc(), Chunk.id.asc())
                .offset(offset)
                .limit(limit)
            )
        ).all()
        chunks = []
        for chunk, document_name in rows:
            chunk._document_name = document_name
            chunks.append(chunk)
        return chunks, int(count)


async def list_child_chunks(
    *,
    kb_id,
    user_id,
    keyword=None,
    document_id=None,
    vector_state=None,
    enabled=None,
    page=1,
    page_size=20,
) -> tuple[list, int]:
    """列出子分段（父子分段模式下的检索单元）。

    Args:
        kb_id: 知识库 ID。
        user_id: 当前用户 ID（鉴权）。
        keyword: 内容关键词（ilike）。
        document_id: 按文档过滤。
        vector_state: all/vectorized/pending。
        enabled: 启用状态过滤。
        page/page_size: 分页。

    Returns:
        (子分段列表, 总数)。每个子分段挂载 _document_name 与 _section_path。
    """
    offset, limit = _pagination(page, page_size)
    if vector_state not in {None, "all", "vectorized", "pending"}:
        raise BizException(ErrorCode.PARAM_ERROR, "不支持的向量化状态")
    kb_uuid = _uuid(kb_id, "知识库 ID")
    user_uuid = _uuid(user_id, "用户 ID")
    async with async_session() as session:
        await _require_kb(session, kb_uuid, user_uuid)
        filters = [
            ChildChunk.kb_id == str(kb_uuid),
            Document.kb_id == kb_uuid,
            KnowledgeBase.user_id == user_uuid,
        ]
        if document_id is not None:
            filters.append(ChildChunk.document_id == _uuid(document_id, "文档 ID"))
        if keyword:
            pattern = f"%{keyword}%"
            filters.append(ChildChunk.content.ilike(pattern))
        if vector_state == "vectorized":
            filters.append(ChildChunk.embedding.is_not(None))
        elif vector_state == "pending":
            filters.append(ChildChunk.embedding.is_(None))
        if enabled is not None:
            filters.append(ChildChunk.enabled == enabled)

        count = (
            await session.execute(
                select(func.count())
                .select_from(ChildChunk)
                .join(Document, ChildChunk.document_id == Document.id)
                .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
                .where(*filters)
            )
        ).scalar_one()
        rows = (
            await session.execute(
                select(ChildChunk, Document.name, TreeNode.title)
                .join(Document, ChildChunk.document_id == Document.id)
                .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
                .outerjoin(TreeNode, ChildChunk.tree_node_id == TreeNode.id)
                .where(*filters)
                .order_by(ChildChunk.position.asc(), ChildChunk.id.asc())
                .offset(offset)
                .limit(limit)
            )
        ).all()
        items = []
        for child, document_name, node_title in rows:
            child._document_name = document_name
            child._section_path = node_title
            items.append(child)
        return items, int(count)


async def update_document_metadata(doc_id, user_id, metadata) -> Document:
    user_uuid = _uuid(user_id, "用户 ID")
    async with async_session() as session:
        document = await _document_from(session, doc_id, user_uuid, for_update=True)
        clean = await _clean_metadata(
            session,
            document.kb_id,
            user_uuid,
            "document",
            metadata,
            require_complete=True,
        )
        document.metadata_ = clean
        await session.commit()
        await session.refresh(document)
        return document


async def update_chunk_metadata(chunk_id, user_id, metadata) -> Chunk:
    user_uuid = _uuid(user_id, "用户 ID")
    async with async_session() as session:
        chunk = await _chunk_from(session, chunk_id, user_uuid, for_update=True)
        clean = await _clean_metadata(
            session,
            chunk.kb_id,
            user_uuid,
            "chunk",
            metadata,
            require_complete=True,
        )
        chunk.metadata_ = clean
        await session.commit()
        await session.refresh(chunk)
        return chunk


async def update_child_chunk_metadata(child_id, user_id, metadata) -> ChildChunk:
    """更新单个子分段的元数据。

    子分段复用 chunk 级元数据字段定义（scope="chunk"）。
    """
    user_uuid = _uuid(user_id, "用户 ID")
    async with async_session() as session:
        child = await _child_chunk_from(session, child_id, user_uuid, for_update=True)
        clean = await _clean_metadata(
            session,
            child.kb_id,
            user_uuid,
            "chunk",
            metadata,
            require_complete=True,
        )
        child.metadata_ = clean
        await session.commit()
        await session.refresh(child)
        return child


async def _owned_assets(session, model, ids, user_id, scope: str):
    id_values = [_uuid(value, "资产 ID") for value in ids]
    if scope == "document":
        query = (
            select(Document, KnowledgeBase)
            .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
            .where(Document.id.in_(id_values), KnowledgeBase.user_id == user_id)
            .with_for_update(of=Document)
        )
    elif scope == "child_chunk":
        # 父子分段的检索单元在 child_chunks 表，主键与 chunks 表不互通
        query = (
            select(ChildChunk, KnowledgeBase)
            .join(Document, ChildChunk.document_id == Document.id)
            .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
            .where(ChildChunk.id.in_(id_values), KnowledgeBase.user_id == user_id)
            .with_for_update(of=ChildChunk)
        )
    else:
        query = (
            select(Chunk, KnowledgeBase)
            .join(Document, Chunk.document_id == Document.id)
            .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
            .where(Chunk.id.in_(id_values), KnowledgeBase.user_id == user_id)
            .with_for_update(of=Chunk)
        )
    return (await session.execute(query)).all()


async def batch_update_metadata(ids, user_id, scope, metadata) -> int:
    _validate_scope(scope)
    user_uuid = _uuid(user_id, "用户 ID")
    # 子分段复用 chunk 级元数据字段定义，故字段校验 scope 用 "chunk"
    field_scope = "chunk" if scope == "child_chunk" else scope
    async with async_session() as session:
        rows = await _owned_assets(session, scope, ids, user_uuid, scope)
        if not rows:
            return 0
        by_kb = {}
        for asset, kb in rows:
            by_kb.setdefault(kb.id, []).append(asset)
        clean_by_kb = {}
        for kb_id, assets in by_kb.items():
            clean_by_kb[kb_id] = await _clean_metadata(
                session,
                kb_id,
                user_uuid,
                field_scope,
                metadata,
                require_complete=False,
            )
        for kb_id, assets in by_kb.items():
            for asset in assets:
                current = dict(asset.metadata_ or {})
                current.update(clean_by_kb[kb_id])
                asset.metadata_ = current
        await session.commit()
        return len(rows)


async def batch_update_status(ids, user_id, scope, enabled) -> int:
    _validate_scope(scope)
    _validate_enabled(enabled)
    user_uuid = _uuid(user_id, "用户 ID")
    async with async_session() as session:
        rows = await _owned_assets(session, scope, ids, user_uuid, scope)
        if not rows:
            return 0
        for asset, _ in rows:
            asset.enabled = enabled
        await session.commit()
        return len(rows)


def _date_string(value) -> str:
    return value.date().isoformat() if value else ""


def _format_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def asset_output(asset, scope: str) -> dict:
    _validate_scope(scope)
    if scope == "document":
        stored = dict(asset.metadata_ or {})
        metadata = {
            "document_name": asset.name,
            "file_size": asset.size,
            "uploader": str(asset.user_id),
            "upload_date": _date_string(asset.created_at),
            "last_update_date": _date_string(asset.updated_at),
        }
        metadata.update(stored)
        return {
            "id": str(asset.id),
            "kb_id": str(asset.kb_id),
            "name": asset.name,
            "ext": asset.ext,
            "size": asset.size,
            "pages": asset.pages,
            "mode": asset.mode,
            "status": asset.status,
            "pct": asset.pct,
            "element_count": asset.element_count,
            "chunk_count": asset.chunk_count,
            "metadata": metadata,
            "enabled": asset.enabled,
            "recall_count": asset.recall_count,
        "created_at": asset.created_at.isoformat() if asset.created_at else "",
        "kbId": str(asset.kb_id),
        "sizeLabel": _format_size(asset.size),
        "elementCount": asset.element_count,
        "createdAt": asset.created_at.isoformat() if asset.created_at else "",
        }
    return {
        "id": str(asset.id),
        "kb_id": asset.kb_id,
        "document_id": str(asset.document_id),
        "document_name": getattr(asset, "_document_name", None),
        "content": asset.content,
        "content_search": asset.content_search,
        "clause_title": asset.clause_title,
        "section_path": asset.section_path,
        "page_number": asset.page_number,
        "seq": asset.seq,
        "char_count": asset.char_count,
        "embedding_model": asset.embedding_model,
        "metadata": dict(asset.metadata_ or {}),
        "enabled": asset.enabled,
        "recall_count": asset.recall_count,
        "created_at": asset.created_at.isoformat() if asset.created_at else "",
    }


def child_chunk_output(child) -> dict:
    """子分段输出（父子分段模式下的检索单元）。

    Args:
        child: ChildChunk 实例（list_child_chunks 已挂载 _document_name/_section_path）。

    Returns:
        子分段字典（对齐前端 ChildChunkAsset）。
    """
    return {
        "id": str(child.id),
        "kb_id": child.kb_id,
        "document_id": str(child.document_id),
        "document_name": getattr(child, "_document_name", None),
        "tree_node_id": str(child.tree_node_id),
        "section_path": getattr(child, "_section_path", None),
        "position": child.position,
        "content": child.content,
        "char_count": child.char_count,
        "embedding_model": child.embedding_model,
        "metadata": dict(child.metadata_ or {}),
        "enabled": child.enabled,
        "created_at": child.created_at.isoformat() if child.created_at else "",
    }


async def delete_document(document: Document) -> None:
    async with async_session() as session:
        await session.execute(delete(Document).where(Document.id == document.id))
        await session.commit()


async def _document_from(
    session: AsyncSession, doc_id, user_id, *, for_update=False
) -> Document:
    doc_uuid = _uuid(doc_id, "文档 ID")
    user_uuid = _uuid(user_id, "用户 ID")
    query = (
        select(Document, KnowledgeBase.user_id)
        .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
        .where(Document.id == doc_uuid)
    )
    if for_update:
        query = query.with_for_update(of=Document)
    row = (await session.execute(query)).first()
    if row is None:
        raise BizException(ErrorCode.NOT_FOUND, "文档不存在")
    document, owner_id = row
    if owner_id != user_uuid:
        raise BizException(ErrorCode.FORBIDDEN, "无权访问该文档")
    return document


async def _chunk_from(
    session: AsyncSession, chunk_id, user_id, *, for_update=False
) -> Chunk:
    chunk_uuid = _uuid(chunk_id, "分块 ID")
    user_uuid = _uuid(user_id, "用户 ID")
    query = (
        select(Chunk, Document.name, KnowledgeBase.user_id)
        .join(Document, Chunk.document_id == Document.id)
        .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
        .where(Chunk.id == chunk_uuid)
    )
    if for_update:
        query = query.with_for_update(of=Chunk)
    row = (await session.execute(query)).first()
    if row is None:
        raise BizException(ErrorCode.NOT_FOUND, "分块不存在")
    chunk, document_name, owner_id = row
    if owner_id != user_uuid:
        raise BizException(ErrorCode.FORBIDDEN, "无权访问该分块")
    chunk._document_name = document_name
    return chunk


async def _child_chunk_from(
    session: AsyncSession, child_id, user_id, *, for_update=False
) -> ChildChunk:
    """按 ID 取子分段并鉴权（属主校验通过所属知识库）。

    同时挂载 _document_name 与 _section_path，使单条更新接口的返回
    与 list_child_chunks 输出形状一致。
    """
    child_uuid = _uuid(child_id, "子分段 ID")
    user_uuid = _uuid(user_id, "用户 ID")
    query = (
        select(ChildChunk, Document.name, TreeNode.title, KnowledgeBase.user_id)
        .join(Document, ChildChunk.document_id == Document.id)
        .join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
        .outerjoin(TreeNode, ChildChunk.tree_node_id == TreeNode.id)
        .where(ChildChunk.id == child_uuid)
    )
    if for_update:
        query = query.with_for_update(of=ChildChunk)
    row = (await session.execute(query)).first()
    if row is None:
        raise BizException(ErrorCode.NOT_FOUND, "子分段不存在")
    child, document_name, node_title, owner_id = row
    if owner_id != user_uuid:
        raise BizException(ErrorCode.FORBIDDEN, "无权访问该子分段")
    child._document_name = document_name
    child._section_path = node_title
    return child


async def update_chunk_content(
    chunk_id: str,
    user_id: str,
    content: str,
    metadata: dict | None = None
) -> Chunk:
    """更新分段内容和元数据，触发重新向量化。

    Args:
        chunk_id: 分段ID
        user_id: 用户ID
        content: 新的内容文本
        metadata: 可选的元数据更新

    Returns:
        更新后的Chunk对象

    Raises:
        BizException: 分段不存在、无权限、内容验证失败
    """
    # 1. 验证内容
    if not content or not content.strip():
        raise BizException(ErrorCode.PARAM_ERROR, "分段内容不能为空")

    if len(content) > _MAX_CHUNK_CONTENT_LENGTH:
        raise BizException(
            ErrorCode.PARAM_ERROR,
            f"分段内容超过{_MAX_CHUNK_CONTENT_LENGTH}字符限制"
        )

    # 2. 查询分段并验证权限
    async with async_session() as session:
        chunk = await _chunk_from(session, chunk_id, user_id, for_update=True)

        # 3. 更新字段
        chunk.content = content.strip()
        chunk.char_count = len(content.strip())
        chunk.embedding = None
        chunk.embedding_model = None

        if metadata is not None:
            clean = await _clean_metadata(
                session,
                chunk.kb_id,
                user_id,
                "chunk",
                metadata,
                require_complete=False,
            )
            current = dict(chunk.metadata_ or {})
            current.update(clean)
            chunk.metadata_ = current

        session.add(chunk)
        await session.commit()
        await session.refresh(chunk)

    # 4. 触发向量化（异步，失败不影响保存）
    try:
        from app.core.celery_app import celery_app
        celery_app.send_task(
            "app.worker.tasks.parse_tasks.reembed_chunks",
            args=[str(chunk.kb_id), [str(chunk.document_id)], [str(chunk.id)]],
            queue="parse",
        )
    except (OSError, ConnectionError, RuntimeError) as e:
        # 捕获连接错误、操作系统错误和运行时错误
        # 这些通常是 broker 连接失败或配置错误导致的
        logger.error(f"Failed to submit reembed task for chunk {chunk_id}: {e}")
        # 不抛出异常，保存已成功

    return chunk


async def delete_chunks(chunk_ids: list[str], user_id: str) -> dict:
    """批量删除分段。

    Args:
        chunk_ids: 分段ID列表
        user_id: 用户ID

    Returns:
        {"deleted": 删除数量, "failed": 失败数量}
    """
    deleted_count = 0
    failed_count = 0

    async with async_session() as session:
        for chunk_id in chunk_ids:
            try:
                # 验证权限并删除
                chunk = await _chunk_from(session, chunk_id, user_id, for_update=False)

                # 更新文档的chunk_count
                doc = await session.get(Document, chunk.document_id)
                if doc:
                    doc.chunk_count = max(0, doc.chunk_count - 1)
                    session.add(doc)

                # 删除chunk
                await session.delete(chunk)
                deleted_count += 1

            except BizException:
                failed_count += 1

        await session.commit()

    return {"deleted": deleted_count, "failed": failed_count}
