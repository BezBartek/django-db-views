from django.db.migrations import operations
from django.db.migrations.state import ModelState

from django_db_views.context_manager import VIEW_MIGRATION_CONTEXT
from django_db_views.db_view import DBView, DBMaterializedView
from django_db_views.migration_functions import (
    BackwardMaterializedViewMigration,
    BackwardViewMigration,
    ForwardMaterializedViewMigration,
    ForwardViewMigration,
)


def get_table_engine_name_hash(table_name, engine):
    return f"{table_name}_{engine}".lower()


class DBViewModelState(ModelState):
    def __init__(
        self,
        *args,
        # Not required cus migrate also load state using clone method that do not provide required by us fields.
        view_engine: str = None,
        view_definition: str = None,
        table_name: str = None,
        base_class=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        if VIEW_MIGRATION_CONTEXT["is_view_migration"]:
            self.view_engine = view_engine
            self.view_definition = view_definition
            self.base_class = base_class
            self.table_name = table_name


class ViewRunPython(operations.RunPython):
    reduces_to_sql = True

    def state_forwards(self, app_label, state):
        if VIEW_MIGRATION_CONTEXT["is_view_migration"]:
            if isinstance(self.code, ForwardMaterializedViewMigration):
                self._add_view_model(app_label, state, DBMaterializedView)
            elif isinstance(self.code, ForwardViewMigration):
                self._add_view_model(app_label, state, DBView)
            elif isinstance(
                self.code, (BackwardViewMigration, BackwardMaterializedViewMigration)
            ):
                # SQLite undo/redo pattern swaps code/reverse_code so forward runs a
                # Backward*Migration (drop, optionally recreate). Mirror that in state.
                if self.code.view_definition:
                    model = (
                        DBMaterializedView
                        if isinstance(self.code, BackwardMaterializedViewMigration)
                        else DBView
                    )
                    self._add_view_model(app_label, state, model)
                else:
                    self._remove_view_model(app_label, state)
            else:
                raise NotImplementedError(
                    f"Unsupported view migration callable: {type(self.code)!r}"
                )

    def _add_view_model(self, app_label, state, model):
        state.add_model(
            DBViewModelState(
                app_label,
                # Hash table_name_engine_name to add state model per migration, which are added per engine.
                get_table_engine_name_hash(
                    self.code.table_name, self.code.view_engine
                ),
                list(),
                dict(),
                # we do not use django bases (they initialize model using that, and broke ViewRegistry),
                # instead of that we pass bass class in separate argument.
                tuple(),
                list(),
                view_engine=self.code.view_engine,
                view_definition=self.code.view_definition,
                base_class=model,
                table_name=self.code.table_name,
            )
        )

    def _remove_view_model(self, app_label, state):
        model_name = get_table_engine_name_hash(
            self.code.table_name, self.code.view_engine
        )
        if (app_label, model_name) in state.models:
            state.remove_model(app_label, model_name)

    def describe(self):
        return "View migration operation"


class ViewDropRunPython(operations.RunPython):
    def state_forwards(self, app_label, state):
        if VIEW_MIGRATION_CONTEXT["is_view_migration"]:
            state.remove_model(
                app_label,
                get_table_engine_name_hash(self.code.table_name, self.code.view_engine),
            )
