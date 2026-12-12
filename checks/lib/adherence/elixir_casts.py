"""Which fields an Ecto changeset takes from what it is given."""

from .elixir_facts import DEFINITIONS
from .elixir_origins import Origins, Outside, key_names

CASTS = {"Ecto.Changeset.cast"}

# Whose a record is, and who made it.
OWNERSHIP = set(
    "account_id author_id company_id created_by created_by_id creator_id inserted_by "
    "inserted_by_id org_id organisation_id organization_id owner_id team_id tenant_id "
    "updated_by updated_by_id user_id workspace_id".split()
)

# What the system itself records.
RECORDS = {"confirmed_at", "hashed_password", "inserted_at", "password_hash", "updated_at"}

# What an account may do. The person who runs a shop can have a page that sets one of
# these, and then a changeset of its own for it. It is a fault to take one along with
# the fields that everybody fills in.
PRIVILEGES = {"admin", "is_admin", "is_superuser", "superuser"}

# These say who may do what in one project, and who wrote a message in another. They
# are listed, and never a fault here.
ROLES = {"permissions", "role", "roles"}

SYSTEM_OWNED = OWNERSHIP | RECORDS | PRIVILEGES | ROLES


class Casts:
    """The `cast` calls of the running system that permit a field the system owns.

    `from_requests`   the values visibly come from outside, with that field in them
    `unknown`         no value from outside visibly reaches that field
    `unread_lists`    the permitted fields are not written where a reader can see them
    """

    def __init__(self, workspace):
        self.total = 0
        self.from_requests, self.unknown, self.unread_lists = [], [], []
        calls = [
            (module, node)
            for module in workspace.running_modules
            for node in module.walk()
            if node.kind == "call" and len(node.children) in {3, 4} and module.names(node, CASTS)
        ]
        origins = Origins(workspace) if calls else None
        for module, node in calls:
            self.total += 1
            permitted = permitted_fields(module, node)
            entry = {"where": module.where(node)}
            if permitted is None:
                self.unread_lists.append(entry)
                continue
            owned = sorted(permitted & SYSTEM_OWNED)
            if not owned:
                continue
            given = origins.arguments.get(id(node), [None, None])[1]
            reached = [
                field
                for field in owned
                if isinstance(given, Outside)
                and given.can_set(field)
                and is_fault(field, permitted)
            ]
            if reached:
                self.from_requests.append(entry | {"fields": reached, "from": given.source})
            else:
                self.unknown.append(entry | {"fields": owned})


def is_fault(field, permitted):
    """Is it wrong for a request to set this, beside the other permitted fields?"""
    if field in PRIVILEGES:
        return bool(permitted - SYSTEM_OWNED)
    return field not in ROLES


def permitted_fields(module, node):
    """The names in the third argument: a list, an attribute, or a variable set to one."""
    permitted = node.children[2]
    if permitted.kind != "var":
        return key_names(module, permitted)
    for ancestor, _ in node.ancestors():
        if ancestor.is_call(*DEFINITIONS):
            values = [
                found.children[1]
                for found in ancestor.walk()
                if found.is_call("=") and found.children[0].value == permitted.value
            ]
            return key_names(module, values[0]) if len(values) == 1 else None
    return None
