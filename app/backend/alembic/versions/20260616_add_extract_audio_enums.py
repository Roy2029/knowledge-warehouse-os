"""add_extract_audio_transcribe_enums

Revision ID: 20260616_av
Revises: 20260616_stw
Create Date: 2026-06-16 14:00:00.000000

新增 SourceStatus 枚举值 extracting_audio/extracted_audio，以及确认
PipelineJob JobType 枚举已包含 extract_audio/transcribe。

SQLite 不使用 ALTER TYPE，因此本迁移为 no-op。
仅用于标记 schema 版本。
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "20260616_av"
down_revision: Union[str, None] = "20260616_stw"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """SQLite Enum stored as text, no ALTER TYPE needed."""
    pass


def downgrade() -> None:
    """No-op: cannot remove enum values in downgrade."""
    pass
