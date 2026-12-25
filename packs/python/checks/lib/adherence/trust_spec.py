import pytest

from adherence.memory_disk import workspace_of
from adherence.trust import check_security, check_stored_data, check_untrusted_input


def verdict_of(check, code, **files):
    return check(workspace_of({"app.py": code} | files), {})


class DescribeSecurity:
    @pytest.mark.parametrize(
        "code",
        [
            "exec(rule, {})",
            "exec(text)",
            "import yaml\nyaml.load(text, Loader=yaml.Loader)",
            "import yaml\nyaml.unsafe_load(text)",
            "import ssl\nssl._create_unverified_context()",
            "import ssl\ncontext.verify_mode = ssl.CERT_NONE",
            "app.add_middleware(CORS, allow_origins=['*'], allow_credentials=True)",
        ],
    )
    def should_refute_a_protection_that_is_off(self, code):
        assert verdict_of(check_security, code)["followed"] is False

    @pytest.mark.parametrize(
        "code",
        [
            "import subprocess\nsubprocess.run(f'ls {name}', shell=True)",
            "import os\ncommand = 'ls ' + name\nos.system(command)",
            "import pickle\npickle.load(stream)",
            "cursor.execute(f'SELECT * FROM {table}')",
        ],
    )
    def should_ask_about_what_can_be_sound(self, code):
        verdict = verdict_of(check_security, code)

        assert verdict["followed"] is None
        assert len(verdict["to_judge"]) == 1

    @pytest.mark.parametrize(
        "code",
        [
            "model.eval()",
            "exec('x = 1')",
            "import yaml\nyaml.load(text, Loader=OurSafeLoader)",
            "import shlex, subprocess\nsubprocess.run(f'ls {shlex.quote(name)}', shell=True)",
            "cursor.execute('SELECT * FROM boat WHERE id = ?', (number,))",
            "app.add_middleware(CORS, allow_origins=['*'])",
        ],
    )
    def should_find_nothing_wrong_with_sound_code(self, code):
        verdict = verdict_of(check_security, code)

        assert verdict["followed"] is None
        assert "to_judge" not in verdict


DATACLASS = "from dataclasses import dataclass\n@dataclass\nclass Boat:\n    name: str\n"


class DescribeUntrustedInput:
    @pytest.mark.parametrize(
        "code",
        [
            "import json\nfrom typing import cast\nboat = cast(Boat, json.loads(text))",
            "import json\nboat: Boat = json.loads(text)",
            "import json\nboat = Boat.model_construct(**json.loads(text))",
            DATACLASS + "import json\nboat = Boat(**json.loads(text))",
            DATACLASS + "import json\ndef read(text):\n    found = json.loads(text)\n"
            "    return Boat(**found)",
            "async def read(response):\n    boat: Boat = await response.json()",
        ],
    )
    def should_refute_a_type_that_nothing_checks(self, code):
        assert verdict_of(check_untrusted_input, code)["followed"] is False

    @pytest.mark.parametrize(
        "code",
        [
            "import json\nboat = Boat(**json.loads(text))",
            "import json\nboat = Boat.model_validate(json.loads(text))",
            "import json\nfound: dict[str, object] = json.loads(OWN)",
            "import json\nfrom typing import Any, cast\n"
            "found = cast(dict[str, Any], json.loads(OWN))",
        ],
    )
    def should_find_nothing_wrong_with_data_that_is_checked(self, code):
        verdict = verdict_of(check_untrusted_input, code)

        assert verdict["followed"] is None
        assert "to_judge" not in verdict

    def should_ask_about_an_answer_that_is_used_as_it_came(self):
        verdict = verdict_of(
            check_untrusted_input, "def read(response):\n    return response.json()"
        )

        assert verdict["followed"] is None
        assert len(verdict["to_judge"]) == 1


SCHEMA = "CREATE TABLE stay (boat INTEGER REFERENCES boat (id));"


class DescribeStoredData:
    def should_refute_references_that_sqlite_does_not_look_at(self):
        verdict = verdict_of(check_stored_data, f"import sqlite3\nSCHEMA = '{SCHEMA}'")

        assert verdict["locations"] == [{"path": "app.py", "line": 2}]

    def should_read_a_schema_in_a_file_of_its_own(self):
        workspace = workspace_of({"app.py": "import sqlite3", "schema.sql": SCHEMA})

        assert check_stored_data(workspace, {})["locations"] == [{"path": "schema.sql"}]

    def should_find_nothing_wrong_when_the_pragma_is_set(self):
        code = f"import sqlite3\nSCHEMA = '{SCHEMA}'\nstore.execute('PRAGMA foreign_keys = ON')"

        assert verdict_of(check_stored_data, code)["followed"] is None

    def should_not_apply_to_another_store(self):
        assert verdict_of(check_stored_data, f"SCHEMA = '{SCHEMA}'")["applicable"] is False
