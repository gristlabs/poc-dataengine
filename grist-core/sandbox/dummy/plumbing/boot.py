"""
Boots a Grist data engine: registers all sandbox API functions and starts the message loop.

This is the bridge between the Grist server (via marshal pipes) and your Engine implementation.
You never need to modify this file. Just pass your Engine subclass to boot().
"""
import sys

from .sandbox import get_default_sandbox
from .codec import decode_table_data


def boot(engine):
    """Start the sandbox message loop with the given engine.

    Args:
        engine: An instance of engine.Engine (or any subclass).
    """
    sandbox = get_default_sandbox()

    def export(func):
        sandbox.register(func.__name__, func)

    # ── Required API functions ─────────────────────────────────────

    @export
    def get_version():
        return 36

    @export
    def initialize(doc_url):
        engine.initialize(doc_url)

    @export
    def create_migrations(all_tables, metadata_only=False):
        return engine.create_migrations(all_tables, metadata_only)

    @export
    def load_meta_tables(meta_tables, meta_columns):
        return engine.load_meta_tables(
            decode_table_data(meta_tables),
            decode_table_data(meta_columns),
        )

    @export
    def load_table(table_name, table_data):
        engine.load_table(table_name, decode_table_data(table_data))

    @export
    def load_done():
        engine.load_done()

    @export
    def load_empty():
        engine.load_empty()

    @export
    def get_table_stats():
        return engine.get_table_stats()

    @export
    def apply_user_actions(action_reprs, user=None):
        return engine.apply_user_actions(action_reprs, user)

    @export
    def fetch_table(table_id, formulas=True, query=None):
        return engine.fetch_table(table_id, formulas, query)

    # ── Optional API functions (safe defaults) ─────────────────────

    @export
    def autocomplete(txt, table_id, column_id, row_id, user):
        return engine.autocomplete(txt, table_id, column_id, row_id, user)

    @export
    def find_col_from_values(values, n, opt_table_id):
        return engine.find_col_from_values(values, n, opt_table_id)

    @export
    def get_formula_error(table_id, col_id, row_id):
        return engine.get_formula_error(table_id, col_id, row_id)

    @export
    def fetch_table_schema():
        return engine.fetch_table_schema()

    @export
    def fetch_meta_tables(formulas=True):
        return engine.fetch_meta_tables(formulas)

    @export
    def parse_acl_formula(formula):
        return engine.parse_acl_formula(formula)

    @export
    def parse_predicate_formula(formula):
        return engine.parse_predicate_formula(formula)

    @export
    def get_formula_prompt(table_id, col_id, description):
        return engine.get_formula_prompt(table_id, col_id, description)

    @export
    def convert_formula_completion(completion):
        return engine.convert_formula_completion(completion)

    # ── Start ──────────────────────────────────────────────────────

    sys.stderr.write(f"Engine ready: {engine.__class__.__name__}\n")
    sandbox.run()
