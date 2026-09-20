"""change agent docs to kbs

Revision ID: 137bc591c2fd
Revises: 592d019f2f3f
Create Date: 2026-09-18 19:46:02.988555

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '137bc591c2fd'
down_revision: Union[str, None] = '724240200554'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """将 agents 表的 docs 字段改为 kbs 字段，并迁移数据。"""
    # 1. 添加新字段 kbs
    op.add_column('agents', sa.Column('kbs', postgresql.JSONB(), nullable=True, server_default='[]'))

    # 2. 迁移数据：将 docs 中的文档 ID 转换为知识库 ID
    # 使用 SQL 查询每个文档所属的知识库
    op.execute("""
        UPDATE agents
        SET kbs = (
            SELECT jsonb_agg(DISTINCT d.kb_id::text)
            FROM jsonb_array_elements_text(COALESCE(docs, '[]'::jsonb)) AS doc_id
            JOIN documents d ON d.id::text = doc_id
            WHERE d.kb_id IS NOT NULL
        )
        WHERE docs IS NOT NULL AND jsonb_array_length(docs) > 0
    """)

    # 3. 删除旧字段 docs
    op.drop_column('agents', 'docs')


def downgrade() -> None:
    """回滚：恢复 docs 字段。"""
    # 1. 添加旧字段 docs
    op.add_column('agents', sa.Column('docs', postgresql.JSONB(), nullable=True, server_default='[]'))

    # 2. 迁移数据：将 kbs 中的知识库 ID 转换为文档 ID（取每个知识库的第一个文档）
    op.execute("""
        UPDATE agents
        SET docs = (
            SELECT jsonb_agg(d.id::text)
            FROM jsonb_array_elements_text(COALESCE(kbs, '[]'::jsonb)) AS kb_id
            JOIN documents d ON d.kb_id::text = kb_id
            WHERE d.enabled = true
        )
        WHERE kbs IS NOT NULL AND jsonb_array_length(kbs) > 0
    """)

    # 3. 删除新字段 kbs
    op.drop_column('agents', 'kbs')