"""manual weights + p_up feature

Revision ID: 2a3c1f8e0001
Revises: 908a19ccab21
Create Date: 2026-05-25 12:00:00.000000

Drops the on-demand session machinery (sessions, profiles, session_id columns
on actions/daily_queue). Adds the p_up column on item_features. Replaces
prior_weights (Weights-shaped) with prior_model (logistic-regression
coefficients + intercept). Adds user_weights (single-row override).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "2a3c1f8e0001"
down_revision: Union[str, Sequence[str], None] = "908a19ccab21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_table("sessions")
    op.drop_table("profiles")

    with op.batch_alter_table("actions", schema=None) as batch_op:
        batch_op.drop_column("session_id")

    with op.batch_alter_table("daily_queue", schema=None) as batch_op:
        batch_op.drop_column("session_id")

    with op.batch_alter_table("item_features", schema=None) as batch_op:
        batch_op.add_column(sa.Column("p_up", sa.Numeric(), nullable=True))

    op.drop_table("prior_weights")

    op.create_table(
        "prior_model",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("coefficients", sa.JSON(), nullable=False),
        sa.Column("intercept", sa.Numeric(), nullable=False),
        sa.Column("feature_names", sa.JSON(), nullable=False),
        sa.Column("fitted_at", sa.DateTime(), nullable=False),
        sa.Column("n_observations", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "user_weights",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("user_weights")
    op.drop_table("prior_model")

    op.create_table(
        "prior_weights",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("fitted_at", sa.DateTime(), nullable=False),
        sa.Column("n_observations", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    with op.batch_alter_table("item_features", schema=None) as batch_op:
        batch_op.drop_column("p_up")

    with op.batch_alter_table("daily_queue", schema=None) as batch_op:
        batch_op.add_column(sa.Column("session_id", sa.String(), nullable=True))

    with op.batch_alter_table("actions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("session_id", sa.String(), nullable=True))

    op.create_table(
        "profiles",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("query", sa.Text(), nullable=True),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("randomness", sa.Numeric(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "sessions",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("query", sa.Text(), nullable=True),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.Column("randomness", sa.Numeric(), nullable=False),
        sa.Column("profile_id", sa.String(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
