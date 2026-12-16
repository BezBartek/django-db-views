"""Tests for BackwardViewMigration handling in makeviewmigrations (issue #57)."""

from django.apps import apps
from django.core.management import call_command
from django.db.migrations.state import ProjectState

from django_db_views.context_manager import view_migration_context
from django_db_views.db_view import DBView
from django_db_views.migration_functions import (
    BackwardMaterializedViewMigration,
    BackwardViewMigration,
    ForwardViewMigration,
)
from django_db_views.operations import ViewRunPython, get_table_engine_name_hash
from tests.decorators import roll_back_schema
from tests.utils import get_base_path

import pytest


ENGINE = "django.db.backends.postgresql"
TABLE = "test_app_simpleviewwithoutdependencies"
VIEW_DEFINITION = (
    "Select *\n"
    "                 From  (values (1, 'dummy_1')\n"
    "                              ,(2, 'dummy_2')\n"
    "                       ) A(id, name)"
)


@view_migration_context()
def test_state_forwards_removes_model_for_empty_backward_view_migration():
    state = ProjectState()
    model_name = get_table_engine_name_hash(TABLE, ENGINE)

    ViewRunPython(
        code=ForwardViewMigration(VIEW_DEFINITION, TABLE, engine=ENGINE),
        reverse_code=BackwardViewMigration("", TABLE, engine=ENGINE),
        atomic=False,
    ).state_forwards("test_app", state)
    assert ("test_app", model_name) in state.models
    assert state.models["test_app", model_name].base_class is DBView

    # SQLite undo: BackwardViewMigration as code drops the view from state.
    ViewRunPython(
        code=BackwardViewMigration("", TABLE, engine=ENGINE),
        reverse_code=ForwardViewMigration(VIEW_DEFINITION, TABLE, engine=ENGINE),
        atomic=False,
    ).state_forwards("test_app", state)
    assert ("test_app", model_name) not in state.models


@view_migration_context()
def test_state_forwards_updates_model_for_backward_view_migration_with_definition():
    state = ProjectState()
    model_name = get_table_engine_name_hash(TABLE, ENGINE)
    restored = "Select 1 as id, 'restored' as name"

    ViewRunPython(
        code=ForwardViewMigration(VIEW_DEFINITION, TABLE, engine=ENGINE),
        reverse_code=BackwardViewMigration("", TABLE, engine=ENGINE),
        atomic=False,
    ).state_forwards("test_app", state)

    ViewRunPython(
        code=BackwardViewMigration(restored, TABLE, engine=ENGINE),
        reverse_code=ForwardViewMigration(VIEW_DEFINITION, TABLE, engine=ENGINE),
        atomic=False,
    ).state_forwards("test_app", state)

    assert ("test_app", model_name) in state.models
    assert state.models["test_app", model_name].view_definition == restored


@view_migration_context()
def test_state_forwards_handles_empty_backward_materialized_view_migration():
    state = ProjectState()
    table = "test_app_mat_view"
    model_name = get_table_engine_name_hash(table, ENGINE)

    ViewRunPython(
        code=BackwardMaterializedViewMigration("", table, engine=ENGINE),
        reverse_code=BackwardMaterializedViewMigration("", table, engine=ENGINE),
        atomic=False,
    ).state_forwards("test_app", state)
    # Nothing to remove — should not raise.
    assert ("test_app", model_name) not in state.models


@pytest.mark.django_db(transaction=True)
@roll_back_schema
def test_makeviewmigrations_handles_sqlite_undo_redo_pattern(
    temp_migrations_dir, SimpleViewWithoutDependencies
):
    """Regression for #57: BackwardViewMigration as code must not break autodetection."""
    initial_migration = temp_migrations_dir / "0001_initial.py"
    sample = (
        get_base_path()
        / "tests"
        / "migrations_samples"
        / "sqlite_undo_redo_view_migration.py"
    )
    initial_migration.write_text(sample.read_text(encoding="utf-8"), encoding="utf-8")
    assert initial_migration.exists()

    # Unchanged definition: makeviewmigrations must not crash and must not emit a new file.
    call_command("makeviewmigrations", "test_app")
    migration_files = [
        path for path in temp_migrations_dir.listdir() if str(path).endswith(".py")
    ]
    assert len(migration_files) == 2  # __init__.py + 0001_initial.py
    assert not (temp_migrations_dir / "0002_after_undo_redo.py").exists()

    # Changed definition: a new view migration should still be generated.
    apps.all_models["test_app"]["simpleviewwithoutdependencies"].view_definition = """
      Select *
         From  (values (3, 'dummy_3')) A(id, name)
    """
    call_command("makeviewmigrations", "test_app", name="after_undo_redo")
    assert (temp_migrations_dir / "0002_after_undo_redo.py").exists()
    content = (temp_migrations_dir / "0002_after_undo_redo.py").read()
    assert "ViewRunPython" in content
    assert "ForwardViewMigration" in content
