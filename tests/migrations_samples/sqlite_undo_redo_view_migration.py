from django.db import migrations
import django_db_views.migration_functions
import django_db_views.operations


VIEW_DEFINITION = (
    "Select *\n"
    "                 From  (values (1, 'dummy_1')\n"
    "                              ,(2, 'dummy_2')\n"
    "                       ) A(id, name)"
)


# SQLite undo/redo: drop the view before a schema change, then recreate it.
# code/reverse_code are swapped so forward runs BackwardViewMigration.
undo_views = django_db_views.operations.ViewRunPython(
    code=django_db_views.migration_functions.BackwardViewMigration(
        "",
        "test_app_simpleviewwithoutdependencies",
        engine="django.db.backends.postgresql",
    ),
    reverse_code=django_db_views.migration_functions.ForwardViewMigration(
        VIEW_DEFINITION,
        "test_app_simpleviewwithoutdependencies",
        engine="django.db.backends.postgresql",
    ),
    atomic=False,
)

do_views = django_db_views.operations.ViewRunPython(
    code=django_db_views.migration_functions.ForwardViewMigration(
        VIEW_DEFINITION,
        "test_app_simpleviewwithoutdependencies",
        engine="django.db.backends.postgresql",
    ),
    reverse_code=django_db_views.migration_functions.BackwardViewMigration(
        "",
        "test_app_simpleviewwithoutdependencies",
        engine="django.db.backends.postgresql",
    ),
    atomic=False,
)


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        undo_views,
        do_views,
    ]
