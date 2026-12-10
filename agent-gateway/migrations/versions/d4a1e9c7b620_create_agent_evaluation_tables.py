"""create agent evaluation tables

Revision ID: d4a1e9c7b620
Revises: 9d3ebf2b3cf0
Create Date: 2026-12-10 00:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d4a1e9c7b620"
down_revision: Union[str, Sequence[str], None] = "9d3ebf2b3cf0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "evaluation_dataset",
        sa.Column("dataset_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column(
            "description",
            sa.Text(),
            server_default="",
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="active",
            nullable=False,
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'archived')",
            name="ck_eval_dataset_status",
        ),
        sa.PrimaryKeyConstraint("dataset_id"),
        sa.UniqueConstraint(
            "name",
            "version",
            name="uq_eval_dataset_name_version",
        ),
    )
    op.create_index(
        "ix_evaluation_dataset_status",
        "evaluation_dataset",
        ["status"],
    )

    op.create_table(
        "evaluation_case",
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("dataset_id", sa.String(length=36), nullable=False),
        sa.Column("case_key", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("user_input", sa.Text(), nullable=False),
        sa.Column(
            "expected_output",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "weight",
            sa.Float(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "pass_threshold",
            sa.Float(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("weight > 0", name="ck_eval_case_weight"),
        sa.CheckConstraint(
            "pass_threshold >= 0 AND pass_threshold <= 1",
            name="ck_eval_case_threshold",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["evaluation_dataset.dataset_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("case_id"),
        sa.UniqueConstraint(
            "dataset_id",
            "case_key",
            name="uq_eval_case_dataset_key",
        ),
    )
    op.create_index(
        "ix_evaluation_case_dataset_id",
        "evaluation_case",
        ["dataset_id"],
    )

    op.create_table(
        "evaluation_run",
        sa.Column(
            "evaluation_run_id",
            sa.String(length=36),
            nullable=False,
        ),
        sa.Column("dataset_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="running",
            nullable=False,
        ),
        sa.Column("model_name", sa.String(length=200), nullable=True),
        sa.Column("prompt_version", sa.String(length=128), nullable=True),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "metrics",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "total_cases",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "completed_cases",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "passed_cases",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'failed')",
            name="ck_eval_run_status",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["evaluation_dataset.dataset_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("evaluation_run_id"),
    )
    op.create_index(
        "ix_evaluation_run_dataset_id",
        "evaluation_run",
        ["dataset_id"],
    )
    op.create_index(
        "ix_evaluation_run_status",
        "evaluation_run",
        ["status"],
    )
    op.create_index(
        "ix_evaluation_run_model_name",
        "evaluation_run",
        ["model_name"],
    )
    op.create_index(
        "ix_evaluation_run_prompt_version",
        "evaluation_run",
        ["prompt_version"],
    )
    op.create_index(
        "ix_eval_run_dataset_created",
        "evaluation_run",
        ["dataset_id", "created_at"],
    )

    op.create_table(
        "evaluation_result",
        sa.Column("result_id", sa.String(length=36), nullable=False),
        sa.Column(
            "evaluation_run_id",
            sa.String(length=36),
            nullable=False,
        ),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("trace_id", sa.String(length=36), nullable=True),
        sa.Column(
            "case_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "actual_output",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "metrics",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "passed",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "score",
            sa.Float(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "failure_reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("duration_ms", sa.BigInteger(), nullable=True),
        sa.Column("token_usage", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "score >= 0 AND score <= 1",
            name="ck_eval_result_score",
        ),
        sa.ForeignKeyConstraint(
            ["case_id"],
            ["evaluation_case.case_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["evaluation_run_id"],
            ["evaluation_run.evaluation_run_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("result_id"),
        sa.UniqueConstraint(
            "evaluation_run_id",
            "case_id",
            name="uq_eval_result_run_case",
        ),
    )
    op.create_index(
        "ix_evaluation_result_run_id",
        "evaluation_result",
        ["evaluation_run_id"],
    )
    op.create_index(
        "ix_evaluation_result_case_id",
        "evaluation_result",
        ["case_id"],
    )
    op.create_index(
        "ix_evaluation_result_trace_id",
        "evaluation_result",
        ["trace_id"],
    )
    op.create_index(
        "ix_evaluation_result_passed",
        "evaluation_result",
        ["passed"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_evaluation_result_passed",
        table_name="evaluation_result",
    )
    op.drop_index(
        "ix_evaluation_result_trace_id",
        table_name="evaluation_result",
    )
    op.drop_index(
        "ix_evaluation_result_case_id",
        table_name="evaluation_result",
    )
    op.drop_index(
        "ix_evaluation_result_run_id",
        table_name="evaluation_result",
    )
    op.drop_table("evaluation_result")

    op.drop_index(
        "ix_eval_run_dataset_created",
        table_name="evaluation_run",
    )
    op.drop_index(
        "ix_evaluation_run_prompt_version",
        table_name="evaluation_run",
    )
    op.drop_index(
        "ix_evaluation_run_model_name",
        table_name="evaluation_run",
    )
    op.drop_index(
        "ix_evaluation_run_status",
        table_name="evaluation_run",
    )
    op.drop_index(
        "ix_evaluation_run_dataset_id",
        table_name="evaluation_run",
    )
    op.drop_table("evaluation_run")

    op.drop_index(
        "ix_evaluation_case_dataset_id",
        table_name="evaluation_case",
    )
    op.drop_table("evaluation_case")

    op.drop_index(
        "ix_evaluation_dataset_status",
        table_name="evaluation_dataset",
    )
    op.drop_table("evaluation_dataset")
