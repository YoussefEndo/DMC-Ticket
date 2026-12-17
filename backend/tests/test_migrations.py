from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

EXPECTED_TABLES = {
    "users",
    "categories",
    "production_lines",
    "tickets",
    "attachments",
    "comments",
    "ticket_history",
    "ticket_validations",
}

EXPECTED_TICKET_INDEXES = {
    "ix_tickets_ticket_number",
    "ix_tickets_status",
    "ix_tickets_category_id",
    "ix_tickets_requester_id",
    "ix_tickets_created_at",
}


def test_initial_migration_applied(test_engine: Engine) -> None:
    with test_engine.connect() as connection:
        version = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        sequence = connection.execute(
            text("SELECT to_regclass('public.ticket_number_seq')")
        ).scalar_one()

        inspector = inspect(connection)
        tables = set(inspector.get_table_names())
        ticket_indexes = {
            index["name"]: index
            for index in inspector.get_indexes("tickets")
        }
        validation_constraints = inspector.get_unique_constraints(
            "ticket_validations"
        )
        ticket_foreign_keys = inspector.get_foreign_keys("tickets")
        user_columns = {
            column["name"]: column
            for column in inspector.get_columns("users")
        }
        ticket_columns = {c["name"] for c in inspector.get_columns("tickets")}

    assert version == "0003"
    assert sequence == "ticket_number_seq"
    assert EXPECTED_TABLES <= tables
    assert EXPECTED_TICKET_INDEXES <= set(ticket_indexes)
    assert ticket_indexes["ix_tickets_ticket_number"]["unique"] is True
    assert "session_version" in user_columns
    assert user_columns["session_version"]["nullable"] is False
    # Phase 07 fields
    ticket_columns = {c["name"] for c in inspector.get_columns("tickets")}
    for col in ["incident_start_datetime","machine_id","mold_id","references_to_declare","incident_type","uap","source","declaration_completeness","production_validation_status","email_message_id","root_cause","corrective_action"]:
        assert col in ticket_columns

    category_fk = next(
        foreign_key
        for foreign_key in ticket_foreign_keys
        if foreign_key["constrained_columns"] == ["category_id"]
    )
    assert category_fk["options"].get("ondelete") == "RESTRICT"

    assert any(
        constraint["column_names"] == ["ticket_id", "attachment_id"]
        for constraint in validation_constraints
    )
