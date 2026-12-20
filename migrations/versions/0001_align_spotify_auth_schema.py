"""Replace the empty legacy email/password schema with Spotify auth tables.

This migration deliberately refuses to discard any existing accounts. The old
email/password User model cannot be mapped to the current Spotify User model
without a separate product decision about importing or deleting those accounts.
"""

from alembic import op
import sqlalchemy as sa


revision = "0001_spotify_auth_schema"
down_revision = None
branch_labels = None
depends_on = None


def _row_count(connection, table_name):
    return connection.execute(
        sa.text(f'SELECT COUNT(*) FROM "{table_name}"')
    ).scalar_one()


def upgrade():
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    existing_tables = set(inspector.get_table_names())

    # We only replace the old tables when they are empty, so this migration
    # cannot silently discard anyone's existing account or Spotify credentials.
    for table_name in ("users", "spotify_accounts"):
        if table_name in existing_tables and _row_count(connection, table_name):
            raise RuntimeError(
                f"Migration stopped because {table_name} contains rows. "
                "Choose an explicit account migration plan before retrying."
            )

    if "spotify_accounts" in existing_tables:
        op.drop_table("spotify_accounts")
    if "users" in existing_tables:
        op.drop_table("users")

    op.create_table(
        "users",
        sa.Column("user_ID", sa.String(length=32), nullable=False),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("profile_image_url", sa.String(length=2048), nullable=True),
        sa.Column("account_status", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("user_ID"),
    )
    op.create_index("ix_users_profile_image_url", "users", ["profile_image_url"], unique=False)
    op.create_index("ix_users_account_status", "users", ["account_status"], unique=False)

    op.create_table(
        "spotify_accounts",
        sa.Column("spotify_account_ID", sa.String(length=32), nullable=False),
        sa.Column("user_ID", sa.String(length=32), nullable=False),
        sa.Column("spotify_user_ID", sa.Text(), nullable=False),
        sa.Column("access_token", sa.Text(), nullable=False),
        sa.Column("refresh_token", sa.Text(), nullable=False),
        sa.Column("token_expiration", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("scopes", sa.Text(), nullable=False),
        sa.Column("connected_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["user_ID"], ["users.user_ID"]),
        sa.PrimaryKeyConstraint("spotify_account_ID"),
    )
    op.create_index(
        "ix_spotify_accounts_spotify_user_ID",
        "spotify_accounts",
        ["spotify_user_ID"],
        unique=True,
    )


def downgrade():
    # New Spotify accounts cannot be converted back to email/password accounts.
    raise RuntimeError(
        "This migration cannot be safely downgraded. Restore the database backup instead."
    )
