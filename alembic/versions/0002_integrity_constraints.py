"""Ограничения целостности для ролей, статусов и сумм.

Revision ID: 0002_integrity
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_integrity"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # batch_alter_table совместим с SQLite: ограничения добавляются
    # через безопасное пересоздание таблиц с переносом существующих строк.
    with op.batch_alter_table("users", recreate="auto", naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}) as batch_op:
        batch_op.create_check_constraint(
            "ck_users_role_allowed", "role IN ('admin', 'employee')"
        )

    with op.batch_alter_table("deals", recreate="auto", naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}) as batch_op:
        batch_op.create_check_constraint("ck_deals_amount_nonnegative", "amount >= 0")
        batch_op.create_check_constraint(
            "ck_deals_status_allowed",
            "status IN ('Новая', 'В работе', 'Успешно', 'Отменена')",
        )

    with op.batch_alter_table("tasks", recreate="auto", naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}) as batch_op:
        batch_op.create_check_constraint(
            "ck_tasks_status_allowed",
            "status IN ('К выполнению', 'В работе', 'Выполнена')",
        )


def downgrade() -> None:
    with op.batch_alter_table("tasks", recreate="auto", naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}) as batch_op:
        batch_op.drop_constraint("ck_tasks_status_allowed", type_="check")
    with op.batch_alter_table("deals", recreate="auto", naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}) as batch_op:
        batch_op.drop_constraint("ck_deals_status_allowed", type_="check")
        batch_op.drop_constraint("ck_deals_amount_nonnegative", type_="check")
    with op.batch_alter_table("users", recreate="auto", naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}) as batch_op:
        batch_op.drop_constraint("ck_users_role_allowed", type_="check")
