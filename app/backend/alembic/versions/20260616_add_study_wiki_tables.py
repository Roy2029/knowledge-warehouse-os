"""add_study_wiki_tables

Revision ID: 20260616_stw
Revises: cc9549fd087d
Create Date: 2026-06-16 12:00:00.000000

添加 Phase 4/5 表:
- study_sessions: 专题研究项目
- study_session_topics: StudySession ↔ Topic 关联
- study_session_documents: StudySession ↔ Document 关联
- knowledge_notes: 研究笔记 / 原子知识单元
- wiki_pages: Wiki 知识实体页面
- wiki_patches: Agent 生成的 Wiki 变更建议

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite


# revision identifiers, used by Alembic.
revision: str = '20260616_stw'
down_revision: Union[str, Sequence[str], None] = 'cc9549fd087d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # ---- study_sessions ----
    op.create_table('study_sessions',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('name', sa.String(length=512), nullable=False),
        sa.Column('goal', sa.Text(), nullable=True),
        sa.Column('status', sa.Enum('PLANNING', 'ACTIVE', 'SYNTHESIZING', 'COMPLETED', 'ARCHIVED',
                                    name='sessionstatus'), nullable=False),
        sa.Column('reading_map', sqlite.JSON(), nullable=True),
        sa.Column('synthesis', sa.Text(), nullable=True),
        sa.Column('completed_at', sa.String(length=32), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_study_sessions_status'), 'study_sessions', ['status'], unique=False)

    # ---- study_session_topics ----
    op.create_table('study_session_topics',
        sa.Column('study_session_id', sa.String(length=32), nullable=False),
        sa.Column('topic_id', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.ForeignKeyConstraint(['study_session_id'], ['study_sessions.id'], ),
        sa.ForeignKeyConstraint(['topic_id'], ['topics.id'], ),
        sa.PrimaryKeyConstraint('study_session_id', 'topic_id'),
        sa.UniqueConstraint('study_session_id', 'topic_id', name='uq_session_topic')
    )

    # ---- study_session_documents ----
    op.create_table('study_session_documents',
        sa.Column('study_session_id', sa.String(length=32), nullable=False),
        sa.Column('document_id', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.ForeignKeyConstraint(['study_session_id'], ['study_sessions.id'], ),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ),
        sa.PrimaryKeyConstraint('study_session_id', 'document_id'),
        sa.UniqueConstraint('study_session_id', 'document_id', name='uq_session_document')
    )

    # ---- knowledge_notes ----
    op.create_table('knowledge_notes',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('study_session_id', sa.String(length=32), nullable=False),
        sa.Column('title', sa.String(length=512), nullable=False),
        sa.Column('claim', sa.Text(), nullable=False),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('evidence_refs', sqlite.JSON(), nullable=True),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('status', sa.Enum('DRAFT', 'ACCEPTED', 'REJECTED', 'MERGED',
                                    name='notestatus'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.ForeignKeyConstraint(['study_session_id'], ['study_sessions.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_knowledge_notes_study_session_id'), 'knowledge_notes',
                    ['study_session_id'], unique=False)
    op.create_index(op.f('ix_knowledge_notes_status'), 'knowledge_notes', ['status'], unique=False)

    # ---- wiki_pages ----
    op.create_table('wiki_pages',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('title', sa.String(length=512), nullable=False),
        sa.Column('slug', sa.String(length=256), nullable=False),
        sa.Column('category', sa.String(length=64), nullable=False),
        sa.Column('aliases', sqlite.JSON(), nullable=True),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('body', sa.Text(), nullable=True),
        sa.Column('related_pages', sqlite.JSON(), nullable=True),
        sa.Column('source_refs', sqlite.JSON(), nullable=True),
        sa.Column('knowledge_note_ids', sqlite.JSON(), nullable=True),
        sa.Column('obsidian_path', sa.String(length=512), nullable=True),
        sa.Column('last_synced_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('slug')
    )
    op.create_index(op.f('ix_wiki_pages_slug'), 'wiki_pages', ['slug'], unique=True)
    op.create_index(op.f('ix_wiki_pages_category'), 'wiki_pages', ['category'], unique=False)

    # ---- wiki_patches ----
    op.create_table('wiki_patches',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('target_page_id', sa.String(length=32), nullable=True),
        sa.Column('target_page_title', sa.String(length=512), nullable=True),
        sa.Column('operation', sa.Enum('CREATE', 'UPDATE', 'LINK', name='patchoperation'), nullable=False),
        sa.Column('proposed_changes', sqlite.JSON(), nullable=True),
        sa.Column('evidence_refs', sqlite.JSON(), nullable=True),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('source_session_id', sa.String(length=32), nullable=True),
        sa.Column('status', sa.Enum('PENDING', 'ACCEPTED', 'REJECTED', name='patchstatus'), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'),
                  nullable=False),
        sa.ForeignKeyConstraint(['target_page_id'], ['wiki_pages.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['source_session_id'], ['study_sessions.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_wiki_patches_target_page_id'), 'wiki_patches', ['target_page_id'], unique=False)
    op.create_index(op.f('ix_wiki_patches_operation'), 'wiki_patches', ['operation'], unique=False)
    op.create_index(op.f('ix_wiki_patches_source_session_id'), 'wiki_patches', ['source_session_id'],
                     unique=False)
    op.create_index(op.f('ix_wiki_patches_status'), 'wiki_patches', ['status'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_wiki_patches_status'), table_name='wiki_patches')
    op.drop_index(op.f('ix_wiki_patches_source_session_id'), table_name='wiki_patches')
    op.drop_index(op.f('ix_wiki_patches_operation'), table_name='wiki_patches')
    op.drop_index(op.f('ix_wiki_patches_target_page_id'), table_name='wiki_patches')
    op.drop_table('wiki_patches')

    op.drop_index(op.f('ix_wiki_pages_category'), table_name='wiki_pages')
    op.drop_index(op.f('ix_wiki_pages_slug'), table_name='wiki_pages')
    op.drop_table('wiki_pages')

    op.drop_index(op.f('ix_knowledge_notes_status'), table_name='knowledge_notes')
    op.drop_index(op.f('ix_knowledge_notes_study_session_id'), table_name='knowledge_notes')
    op.drop_table('knowledge_notes')

    op.drop_table('study_session_documents')
    op.drop_table('study_session_topics')

    op.drop_index(op.f('ix_study_sessions_status'), table_name='study_sessions')
    op.drop_table('study_sessions')
