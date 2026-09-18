"""章节摘要生成 Celery 任务。

异步生成文档章节的摘要，用于增强检索和结果展示。
"""
import logging
from typing import List
import asyncio
import sys

from celery import shared_task
from sqlalchemy import select

from app.core.celery_app import celery_app
from app.db.session import async_session
from app.worker.loop import get_worker_event_loop as _get_event_loop

logger = logging.getLogger(__name__)


def _run_async(coro):
    """在 worker 持久事件循环上运行异步协程。

    Args:
        coro: 异步协程对象

    Returns:
        协程的返回值
    """
    # Windows 环境：设置正确的事件循环策略
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    return _get_event_loop().run_until_complete(coro)


@celery_app.task(bind=True, max_retries=3, default_retry_delay=60)
def generate_section_summaries(self, document_id: str) -> dict:
    """生成文档章节摘要的任务。

    Args:
        document_id: 文档 ID（UUID 字符串）。

    Returns:
        生成结果：{document_id, status, updated_count}
    """
    try:
        result = _run_async(_generate_summaries_async(document_id))
        logger.info(f"Section summary generation completed: document_id={document_id}")
        return result

    except Exception as exc:
        logger.error(f"Section summary generation failed: document_id={document_id}, error={exc}")

        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))

        raise


async def _generate_summaries_async(document_id: str) -> dict:
    """异步生成章节摘要。

    Args:
        document_id: 文档 ID。

    Returns:
        生成结果。
    """
    import uuid
    from app.models.section_metadata import SectionMetadata
    from app.models.chunk import Chunk
    from app.services.section_metadata_service import SectionMetadataService
    from app.providers.langchain_factory import build_chat_model
    from app.config import settings

    async with async_session() as session:
        # 1. 查询未生成摘要的章节元数据
        result = await session.execute(
            select(SectionMetadata).where(
                SectionMetadata.document_id == uuid.UUID(document_id),
                SectionMetadata.summary.is_(None)
            )
        )
        sections = list(result.scalars().all())

        if not sections:
            logger.info(f"No sections without summary: document_id={document_id}")
            return {
                "document_id": document_id,
                "status": "success",
                "updated_count": 0
            }

        # 2. 获取 LLM 模型
        try:
            # 使用配置的 QA 模型生成摘要
            model_name = settings.llm_qa_model or "gpt-3.5-turbo"
            chat_model = build_chat_model(
                model_name=model_name,
                temperature=0.3
            )
        except Exception as e:
            logger.error(f"Failed to build chat model: {e}")
            return {
                "document_id": document_id,
                "status": "failed",
                "error": str(e),
                "updated_count": 0
            }

        # 3. 为每个章节生成摘要
        service = SectionMetadataService(session)
        updated_count = 0

        for section in sections:
            try:
                # 获取章节关联的所有 chunks
                chunks_result = await session.execute(
                    select(Chunk).where(Chunk.section_metadata_id == section.id)
                )
                chunks = list(chunks_result.scalars().all())

                if not chunks:
                    continue

                # 拼接章节内容（限制长度）
                content = "\n".join([chunk.content for chunk in chunks])
                content = content[:2000]  # 截取前 2000 字

                # 生成摘要
                summary = await _generate_summary(
                    chat_model,
                    section.title,
                    content
                )

                # 更新摘要
                if summary:
                    model_name = settings.llm_qa_model or "gpt-3.5-turbo"
                    await service.update_summary(
                        section_id=str(section.id),
                        summary=summary,
                        summary_model=model_name
                    )
                    updated_count += 1

            except Exception as e:
                logger.warning(f"Failed to generate summary for section {section.id}: {e}")
                continue

        logger.info(f"Generated summaries for {updated_count} sections: document_id={document_id}")
        return {
            "document_id": document_id,
            "status": "success",
            "updated_count": updated_count
        }


async def _generate_summary(chat_model, title: str, content: str) -> str:
    """使用 LLM 生成章节摘要。

    Args:
        chat_model: LLM 模型。
        title: 章节标题。
        content: 章节内容。

    Returns:
        生成的摘要（100 字以内）。
    """
    from langchain_core.messages import HumanMessage

    prompt = f"""请为以下章节生成一段简短摘要（100字以内）：

章节标题：{title}

章节内容：
{content}

摘要："""

    try:
        response = await chat_model.ainvoke([HumanMessage(content=prompt)])
        summary = response.content.strip()

        # 限制摘要长度（100 字）
        if len(summary) > 100:
            summary = summary[:100] + "..."

        return summary

    except Exception as e:
        logger.error(f"Failed to generate summary: {e}")
        return ""