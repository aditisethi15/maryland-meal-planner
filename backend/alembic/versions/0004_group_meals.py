"""group meals

A group of friends eating one meal together: members with their own restrictions,
the agent's chosen hall and plates, and photos and ratings of the meal.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'group_meals',
        sa.Column('group_id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False),
        sa.Column('meal_date', sa.Date(), nullable=False),
        sa.Column('meal', sa.String(length=20), nullable=False),
        sa.Column('request_text', sa.Text(), nullable=False, server_default=''),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('hall_id', sa.Integer(), sa.ForeignKey('dining_halls.hall_id'), nullable=True),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('plates', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('violations', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('attempts', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('trace', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('progress', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_group_meals_user_created', 'group_meals', ['user_id', 'created_at'])

    op.create_table(
        'group_members',
        sa.Column('member_id', sa.Integer(), primary_key=True),
        sa.Column('group_id', sa.Integer(), sa.ForeignKey('group_meals.group_id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('restrictions', postgresql.ARRAY(sa.String()), nullable=False, server_default='{}'),
        sa.Column('preferences', sa.Text(), nullable=False, server_default=''),
    )
    op.create_index('ix_group_members_group_id', 'group_members', ['group_id'])

    op.create_table(
        'group_photos',
        sa.Column('photo_id', sa.Integer(), primary_key=True),
        sa.Column('group_id', sa.Integer(), sa.ForeignKey('group_meals.group_id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('content_type', sa.String(length=30), nullable=False),
        sa.Column('data', sa.LargeBinary(), nullable=False),
        sa.Column('caption', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_group_photos_group_id', 'group_photos', ['group_id'])

    op.create_table(
        'group_ratings',
        sa.Column('group_id', sa.Integer(), sa.ForeignKey('group_meals.group_id', ondelete='CASCADE'),
                  primary_key=True),
        sa.Column('member_id', sa.Integer(), sa.ForeignKey('group_members.member_id', ondelete='CASCADE'),
                  primary_key=True),
        sa.Column('stars', sa.Integer(), nullable=False),
        sa.Column('comment', sa.String(length=300), nullable=False, server_default=''),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('stars BETWEEN 1 AND 5', name='ck_group_ratings_stars'),
    )


def downgrade() -> None:
    op.drop_table('group_ratings')
    op.drop_index('ix_group_photos_group_id', table_name='group_photos')
    op.drop_table('group_photos')
    op.drop_index('ix_group_members_group_id', table_name='group_members')
    op.drop_table('group_members')
    op.drop_index('ix_group_meals_user_created', table_name='group_meals')
    op.drop_table('group_meals')
