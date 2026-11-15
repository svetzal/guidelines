import importlib.util
from pathlib import Path
import tempfile
import unittest


SCRIPT = (Path(__file__).resolve().parents[1] / "skills" / "simplified-technical-english"
          / "scripts" / "ste_check.py")
SPEC = importlib.util.spec_from_file_location("ste_check", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

LONG = ("The operator who starts the pump on the east side of the plant must look at "
        "the gauge on the north wall before the valve opens and the pressure goes up "
        "again.")


class SteCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.document = Path(self.temp.name) / "document.md"

    def check(self, text):
        self.document.write_text(text, encoding="utf-8")
        return [(line, kind) for _, line, kind, _ in MODULE.check_file(self.document)]

    def wrap(self, text, width=40):
        lines, current = [], ""
        for word in text.split():
            if current and len(current) + 1 + len(word) > width:
                lines.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
        return "\n".join(lines + [current]) + "\n"

    def test_long_sentence_is_found_across_wrapped_lines_at_its_first_line(self):
        self.assertGreater(len(LONG.split()), MODULE.DESCRIPTIVE_LIMIT)

        findings = self.check("Short start.\n" + self.wrap(LONG))

        self.assertEqual(findings, [(2, "sentence-length")])

    def test_short_sentences_on_wrapped_lines_are_clean(self):
        text = self.wrap("The pump starts. The gauge shows the pressure. The valve opens "
                         "when the pressure is correct. The operator writes the value.")

        self.assertEqual(self.check(text), [])

    def test_procedural_sentence_has_the_lower_limit(self):
        words = "Remove the cover from the pump and the motor and the gauge and the valve"
        sentence = words + " and the pipe and the seal and the bolt.\n"
        count = len(sentence.split())
        self.assertTrue(MODULE.PROCEDURAL_LIMIT < count <= MODULE.DESCRIPTIVE_LIMIT)

        descriptive = "Operators r" + sentence[1:]
        self.assertLessEqual(len(descriptive.split()), MODULE.DESCRIPTIVE_LIMIT)

        self.assertEqual(self.check(sentence), [(1, "sentence-length")])
        self.assertEqual(self.check(descriptive), [])

    def test_paragraph_of_seven_wrapped_sentences_is_found_and_six_is_not(self):
        seven = self.wrap(" ".join(f"Step {n} is done." for n in range(7)))
        six = self.wrap(" ".join(f"Step {n} is done." for n in range(6)))

        self.assertEqual(self.check("# Title\n\n" + seven), [(3, "paragraph-length")])
        self.assertEqual(self.check("# Title\n\n" + six), [])

    def test_wrapped_lines_are_not_counted_as_sentences(self):
        text = self.wrap("The pump on the east side starts when the operator pushes the "
                         "green button on the panel. The gauge shows the pressure.", 12)

        self.assertEqual(self.check(text), [])

    def test_list_items_and_their_continuation_lines_are_not_a_paragraph(self):
        items = "".join(f"- Item {n} is here.\n  It has a second line. And a third.\n"
                        for n in range(8))

        self.assertEqual(self.check("Do these steps:\n" + items), [])

    def test_numbers_versions_and_abbreviations_do_not_end_a_sentence(self):
        text = ("Version 1.12.1 stopped in 0.08 seconds, e.g. on the first run, as "
                "Vol. 6 and No. 3 show.\n")

        self.assertEqual(len(MODULE.sentences(text)), 1)

    def test_initial_in_a_name_does_not_end_a_sentence(self):
        self.assertEqual(len(MODULE.sentences("LeRoy W. Gross wrote the game. It runs.")), 2)
        self.assertEqual(len(MODULE.sentences("Use option B. Then stop.")), 2)

    def test_sentence_that_starts_with_inline_code_is_a_new_sentence(self):
        text = MODULE.clean("The tool reads the file. `check` compares each byte.")

        self.assertEqual(len(MODULE.sentences(text)), 2)

    def test_citation_link_and_bold_label_alone_are_not_sentences(self):
        text = MODULE.clean("**Measured result.** The pump stopped. [Manual, PDF 8][manual] "
                            "It started again. [Log](log.md)")

        self.assertEqual([sent for _, sent in MODULE.sentences(text)],
                         ["The pump stopped.", "It started again."])

    def test_phrase_is_found_as_whole_words_and_across_a_line_wrap(self):
        self.assertEqual(self.check("Run the command then stop.\n"), [])
        self.assertEqual(self.check("Open the valve and\nthen close it.\n"), [(1, "phrase")])

    def test_quoted_word_or_phrase_is_a_mention_and_is_not_found(self):
        text = 'Split a sentence joined by "and then". Write "use", not "utilize".\n'

        self.assertEqual(self.check(text), [])

    def test_semicolon_is_found_on_its_own_line(self):
        self.assertEqual(self.check("The pump starts.\nIt stops; it starts again.\n"),
                         [(2, "semicolon")])

    def test_word_choice_is_found_in_prose_and_headings(self):
        findings = self.check("# Verify the pump\n\nThe gauge indicates the pressure.\n")

        self.assertEqual(findings, [(1, "word-choice"), (3, "word-choice")])

    def test_text_that_is_not_prose_is_not_checked(self):
        text = ("---\ndescription: ensure; verify\n---\n\n"
                "```sh\nensure; and then verify\n```\n\n"
                "| ensure | verify; |\n\n"
                "[ensure]: https://example.com/verify;\n\n"
                "Use `ensure; verify` and read [the page](https://example.com/a;b).\n")

        self.assertEqual(self.check(text), [])

    def test_url_counts_as_one_word(self):
        text = "Read <https://example.com/a/very/long/path/with/many/parts/in/it> now.\n"

        self.assertEqual(len(MODULE.words(MODULE.clean(text))), 3)

    def test_grammar_heuristics_are_not_reported(self):
        text = "The smoke test tooling repository was closed. The value is one.\n"

        self.assertEqual(self.check(text), [])


if __name__ == "__main__":
    unittest.main()
