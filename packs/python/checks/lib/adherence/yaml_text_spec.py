import pytest

from adherence.yaml_text import Unreadable, parse_yaml


class DescribeParseYaml:
    def should_read_tables_lists_and_text_with_their_lines(self):
        node = parse_yaml(
            "jobs:\n  test:\n    steps:\n      - run: uv sync\n      - uses: a/b@v1\n"
        )

        steps = node.items("jobs", "test", "steps")

        assert [(step.text("run"), step.text("uses")) for step in steps] == [
            ("uv sync", None),
            (None, "a/b@v1"),
        ]
        assert steps[0].at("run").line == 4

    def should_read_blocks_of_text(self):
        node = parse_yaml(
            "run: |\n  uv sync\n  uv run pytest\nfolded: >-\n  one\n  two\n\n  three\n"
        )

        assert node.text("run").splitlines() == ["uv sync", "uv run pytest"]
        assert node.text("folded") == "one \\\ntwo\n\nthree"

    def should_read_what_is_on_one_line(self):
        node = parse_yaml('on: {push: {branches: [main, "a b"]}}  # both\n')

        assert node.at("on", "push", "branches").texts() == ["main", "a b"]

    @pytest.mark.parametrize("source", ["a: &x 1\nb: *x", "a: !!str 1", "a: [1", "a:\n\t- b"])
    def should_refuse_what_it_does_not_know(self, source):
        with pytest.raises(Unreadable):
            parse_yaml(source)
