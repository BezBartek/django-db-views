from django.db.migrations import Migration
from django.db.migrations.graph import MigrationGraph

from django_db_views.autodetector import ViewMigrationAutoDetector
from django_db_views.migration_functions import ForwardViewMigration
from django_db_views.operations import ViewRunPython


def test_is_same_views():
    is_same = ViewMigrationAutoDetector.is_same_views

    assert is_same("A B C", "A B   C")
    assert is_same("select * from xyz", "SELECT *   FROM xyz")
    assert not is_same("select 1 from test", "select 2 from test")
    assert is_same("select *\nfrom test\n", "select * from test")
    assert is_same(
        "SELECT\n\t   * \n FROM something where a = ' ' and B = \"  \"",
        "select * from something where a = ' ' and b = \"  \"",
    )
    assert not is_same('SELECT " "', 'SELECT ""')
    assert not is_same('SELECT "TEST "', 'SELECT "TEST    "')

    assert is_same(
        """
        -- some comment
        select count(*) from
                    table\t
        where is_countable    group by kind
        """,
        "SELECT COUNT(*) FROM table WHERE is_countable GROUP BY kind",
    )


def _make_view_migration(
    name: str,
    app_label: str,
    dependencies: list[tuple[str, str]],
    view_sql: str | None = None,
    table_name: str = "my_view",
    engine: str = "django.db.backends.sqlite3",
) -> Migration:
    migration = Migration(name, app_label)
    migration.dependencies = dependencies
    if view_sql is not None:
        migration.operations = [
            ViewRunPython(
                ForwardViewMigration(
                    view_sql,
                    table_name,
                    engine=engine,
                ),
                None,
            )
        ]
    else:
        migration.operations = []
    return migration


def test_get_previous_view_definition_state_across_merge_migration():
    """Issue #59: find view changes on the non-highest alpha-sorted merge branch."""
    graph = MigrationGraph()
    m1 = _make_view_migration(
        "0107_initial_view", "myapp", [], view_sql="SELECT 1"
    )
    m2a = _make_view_migration(
        "0108_aaa_make_changes_to_view",
        "myapp",
        [("myapp", "0107_initial_view")],
        view_sql="SELECT 2",
    )
    m2z = _make_view_migration(
        "0108_zzz_make_unrelated_changes",
        "myapp",
        [("myapp", "0107_initial_view")],
        view_sql=None,
    )
    m3 = _make_view_migration(
        "0109_merge",
        "myapp",
        [
            ("myapp", "0108_aaa_make_changes_to_view"),
            ("myapp", "0108_zzz_make_unrelated_changes"),
        ],
        view_sql=None,
    )

    for m in (m1, m2a, m2z, m3):
        graph.add_node((m.app_label, m.name), m)
    for m in (m1, m2a, m2z, m3):
        for dep in m.dependencies:
            graph.add_dependency(m, (m.app_label, m.name), dep)

    detector = ViewMigrationAutoDetector.__new__(ViewMigrationAutoDetector)
    got = detector.get_previous_view_definition_state(
        graph, "myapp", "my_view", "django.db.backends.sqlite3"
    )
    assert got == "SELECT 2"


def test_get_previous_view_definition_state_unequal_depth_merge():
    """Newer view change on a deeper merge branch must win over shared ancestor."""
    graph = MigrationGraph()
    m0 = _make_view_migration(
        "0107_initial_view", "myapp", [], view_sql="SELECT 1"
    )
    m1a = _make_view_migration(
        "0108_aaa_update_view",
        "myapp",
        [("myapp", "0107_initial_view")],
        view_sql="SELECT 3",
    )
    m2a = _make_view_migration(
        "0108_aab_followup",
        "myapp",
        [("myapp", "0108_aaa_update_view")],
        view_sql=None,
    )
    m1z = _make_view_migration(
        "0108_zzz_unrelated",
        "myapp",
        [("myapp", "0107_initial_view")],
        view_sql=None,
    )
    m3 = _make_view_migration(
        "0109_merge",
        "myapp",
        [
            ("myapp", "0108_aab_followup"),
            ("myapp", "0108_zzz_unrelated"),
        ],
        view_sql=None,
    )

    for m in (m0, m1a, m2a, m1z, m3):
        graph.add_node((m.app_label, m.name), m)
    for m in (m0, m1a, m2a, m1z, m3):
        for dep in m.dependencies:
            graph.add_dependency(m, (m.app_label, m.name), dep)

    detector = ViewMigrationAutoDetector.__new__(ViewMigrationAutoDetector)
    got = detector.get_previous_view_definition_state(
        graph, "myapp", "my_view", "django.db.backends.sqlite3"
    )
    assert got == "SELECT 3"
