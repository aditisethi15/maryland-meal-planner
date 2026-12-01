"""auth and meal logging

Adds password hashes for real login, and links a meal log to the plan it came
from so a plan can't be logged twice by accident.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('password_hash', sa.String(length=100), nullable=True))

    op.add_column('meal_logs', sa.Column('plan_id', sa.Integer(), nullable=True))
    op.create_foreign_key(
        'fk_meal_logs_plan_id', 'meal_logs', 'meal_plans', ['plan_id'], ['plan_id'], ondelete='SET NULL'
    )
    op.create_index('ix_meal_logs_plan_id', 'meal_logs', ['plan_id'], unique=False)
    op.create_check_constraint('ck_meal_log_items_servings_positive', 'meal_log_items', 'servings > 0')


def downgrade() -> None:
    op.drop_constraint('ck_meal_log_items_servings_positive', 'meal_log_items', type_='check')
    op.drop_index('ix_meal_logs_plan_id', table_name='meal_logs')
    op.drop_constraint('fk_meal_logs_plan_id', 'meal_logs', type_='foreignkey')
    op.drop_column('meal_logs', 'plan_id')
    op.drop_column('users', 'password_hash')
