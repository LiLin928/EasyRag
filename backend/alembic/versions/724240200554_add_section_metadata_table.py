"""add_section_metadata_table

Revision ID: 724240200554
Revises: a1b2c3d4e5f6
Create Date: 2026-09-18 11:06:06.378520

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '724240200554'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """升级：创建 section_metadata 表并修改 chunks 表。"""
    # 1. 创建 section_metadata 表
    op.create_table(
        'section_metadata',
        sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('document_id', sa.UUID(), sa.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tree_node_id', sa.UUID(), sa.ForeignKey('doc_tree_nodes.id', ondelete='SET NULL'), nullable=True),
        sa.Column('level', sa.Integer(), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('parent_section_id', sa.UUID(), sa.ForeignKey('section_metadata.id', ondelete='SET NULL'), nullable=True),
        sa.Column('keywords', sa.ARRAY(sa.Text), server_default='{}'),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('summary_model', sa.Text(), nullable=True),
        sa.Column('metadata', sa.dialects.postgresql.JSONB(), server_default='{}'),
        sa.Column('created_at', sa.TIMESTAMP(), server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.TIMESTAMP(), server_default=sa.text('NOW()')),
    )

    # 2. 创建 section_metadata 表索引
    op.create_index('idx_section_metadata_document', 'section_metadata', ['document_id'])
    op.create_index('idx_section_metadata_tree_node', 'section_metadata', ['tree_node_id'])
    op.create_index('idx_section_metadata_level', 'section_metadata', ['level'])
    op.create_index('idx_section_metadata_doc_level', 'section_metadata', ['document_id', 'level'])
    op.create_index('idx_section_metadata_keywords', 'section_metadata', ['keywords'], postgresql_using='gin')
    op.create_index('idx_section_metadata_title_fts', 'section_metadata', [sa.text("to_tsvector('simple', title)")], postgresql_using='gin')
    op.create_index('idx_section_metadata_summary_fts', 'section_metadata', [sa.text("to_tsvector('simple', summary)")], postgresql_using='gin')

    # 3. 为 chunks 表添加 section_metadata_id 字段
    op.add_column('chunks', sa.Column('section_metadata_id', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_chunks_section_metadata', 'chunks', 'section_metadata', ['section_metadata_id'], ['id'], ondelete='SET NULL')
    op.create_index('idx_chunks_section_metadata', 'chunks', ['section_metadata_id'])


def downgrade() -> None:
    """降级：删除 section_metadata 表和 chunks 表的相关字段。"""
    # 1. 删除 chunks 表的索引和外键
    op.drop_index('idx_chunks_section_metadata', 'chunks')
    op.drop_constraint('fk_chunks_section_metadata', 'chunks', type_='foreignkey')
    op.drop_column('chunks', 'section_metadata_id')

    # 2. 删除 section_metadata 表索引
    op.drop_index('idx_section_metadata_summary_fts', 'section_metadata')
    op.drop_index('idx_section_metadata_title_fts', 'section_metadata')
    op.drop_index('idx_section_metadata_keywords', 'section_metadata')
    op.drop_index('idx_section_metadata_doc_level', 'section_metadata')
    op.drop_index('idx_section_metadata_level', 'section_metadata')
    op.drop_index('idx_section_metadata_tree_node', 'section_metadata')
    op.drop_index('idx_section_metadata_document', 'section_metadata')

    # 3. 删除 section_metadata 表
    op.drop_table('section_metadata')
