"""affiliation commission cycle rule — a cada X vendas do sócio, Y vão para o dono

Revision ID: 20261129_03
Revises: 20261129_02
Create Date: 2026-11-29 16:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261129_03"
down_revision: Union[str, None] = "20261129_02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("affiliations", sa.Column("commission_cycle_every", sa.Integer(), nullable=True))
    op.add_column("affiliations", sa.Column("commission_cycle_owner_takes", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("affiliations", "commission_cycle_owner_takes")
    op.drop_column("affiliations", "commission_cycle_every")
