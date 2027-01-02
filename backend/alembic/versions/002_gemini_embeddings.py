"""Switch policy chunk embeddings from OpenAI (1536-dim) to Gemini gemini-embedding-001 (768-dim, truncated).

Revision ID: 002
Revises: 001
Create Date: 2027-01-02
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing 1536-dim embeddings (if any) are incompatible with the new 768-dim
    # Gemini model — drop and recreate the column so they get re-embedded on next wake.
    op.execute("ALTER TABLE policy_chunks DROP COLUMN embedding")
    op.execute("ALTER TABLE policy_chunks ADD COLUMN embedding vector(768)")
    op.execute(
        "ALTER TABLE policy_chunks ALTER COLUMN embedding_model "
        "SET DEFAULT 'models/gemini-embedding-001'"
    )
    op.execute("UPDATE policy_chunks SET embedding_model = 'models/gemini-embedding-001'")


def downgrade() -> None:
    op.execute("ALTER TABLE policy_chunks DROP COLUMN embedding")
    op.execute("ALTER TABLE policy_chunks ADD COLUMN embedding vector(1536)")
    op.execute(
        "ALTER TABLE policy_chunks ALTER COLUMN embedding_model "
        "SET DEFAULT 'text-embedding-3-small'"
    )
