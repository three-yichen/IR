from __future__ import annotations

import unittest

from scripts.feedback.evaluate import official_image


class OfficialImageTests(unittest.TestCase):
    def test_uses_issue_suffix_and_repository_1776_encoding(self):
        gold = {"repo": "django/django", "qid": "django__django-13033"}
        self.assertEqual(
            official_image(gold),
            "swebench/sweb.eval.x86_64.django_1776_django-13033:latest",
        )

    def test_handles_hyphenated_owner_and_repository(self):
        gold = {"repo": "pylint-dev/pylint", "qid": "pylint-dev__pylint-6528"}
        self.assertEqual(
            official_image(gold),
            "swebench/sweb.eval.x86_64.pylint-dev_1776_pylint-6528:latest",
        )


if __name__ == "__main__":
    unittest.main()
