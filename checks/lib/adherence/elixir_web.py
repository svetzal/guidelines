"""The web layer of a Phoenix workspace, and how it reaches the database."""

import re

WEB_PARTS = {
    "Phoenix.Channel",
    "Phoenix.Component",
    "Phoenix.Controller",
    "Phoenix.Endpoint",
    "Phoenix.LiveComponent",
    "Phoenix.LiveView",
    "Phoenix.Router",
    "Phoenix.Socket",
    "Phoenix.View",
    "Plug.Builder",
    "Plug.Router",
}

REPOSITORIES = {"AshPostgres.Repo", "AshSqlite.Repo", "Ecto.Repo"}

# What a repository does with data. The rest, such as `config/0` or
# `put_dynamic_repo/1`, sets it up.
DATA_FUNCTIONS = set(
    "aggregate all all_by delete delete! delete_all exists? explain get get! get_by get_by! "
    "insert insert! insert_all insert_or_update insert_or_update! one one! preload query query! "
    "query_many query_many! reload reload! stream transact transaction update update! "
    "update_all".split()
)

SQL_FUNCTIONS = {
    f"Ecto.Adapters.SQL.{name}"
    for name in ("query", "query!", "query_many", "query_many!", "stream")
}

QUERY_FUNCTIONS = {
    f"Ecto.Query.{name}"
    for name in (
        "distinct dynamic except exclude first from group_by having intersect join last limit "
        "lock offset or_having or_where order_by preload reverse_order select select_merge "
        "subquery union union_all update where windows with_cte"
    ).split()
}

# It asks whether the database answers, and reads no data.
PROBE = re.compile(r"^\s*select\s+1\s*;?\s*$", re.IGNORECASE)


def repositories(workspace):
    """The names of the modules that `use Ecto.Repo`."""
    return {module.name for module in workspace.modules if module.uses(*REPOSITORIES)}


def web_modules(workspace):
    """The modules of the running system that answer requests or draw pages.

    One of these says so: what the module uses, itself or through the project's own
    `use ShopWeb, :live_view`, that it is a plug, or that it lives under `ShopWeb`.
    """
    return [
        module
        for module in workspace.running_modules
        if module.uses(*WEB_PARTS) or is_plug(module) or is_under_web_namespace(module)
    ]


def is_plug(module):
    return any(
        node.kind == "define" and node.value == "behaviour" and node.children[0].value == "Plug"
        for node in module.walk()
    )


def is_under_web_namespace(module):
    root = module.name.partition(".")[0]
    return root.endswith("Web") and root != "Web"


def database_access(modules, repos):
    """`(calls of a repository, queries built)` in these modules."""
    wanted = {f"{repo}.{name}" for repo in repos for name in DATA_FUNCTIONS} | SQL_FUNCTIONS
    access, queries = [], []
    for module in modules:
        for node in module.walk():
            if node.kind not in {"call", "capture"}:
                continue
            name = module.names(node, wanted)
            if name and not is_probe(node, name):
                access.append({"where": module.where(node), "call": name})
            elif module.names(node, QUERY_FUNCTIONS) and not is_part_of_query(module, node):
                queries.append({"where": module.where(node), "call": node.value})
    return access, queries


def is_probe(node, name):
    statement = node.children[1 if name in SQL_FUNCTIONS else 0 :][:1]
    return any(part.kind == "string" and PROBE.match(part.value) for part in statement)


def is_part_of_query(module, node):
    """Is it a step of a query that another call in the same expression finishes?"""
    return any(
        module.names(ancestor, QUERY_FUNCTIONS)
        for ancestor, _ in node.ancestors()
        if ancestor.kind == "call"
    )
