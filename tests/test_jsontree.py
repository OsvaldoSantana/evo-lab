"""The JSON walks that must not depend on the Python stack (src/evo/jsontree.py)."""

from __future__ import annotations

import json
import math
import sys
import unittest

from hypothesis import given, settings, strategies as st

from evo import jsontree

TOO_DEEP = "input JSON is nested too deeply"

scalars = st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text()
documents = st.recursive(
    scalars,
    lambda children: (
        st.lists(children, max_size=4) | st.dictionaries(st.text(), children, max_size=4)
    ),
    max_leaves=25,
)


def nest(containers: int, kind: str = "list") -> object:
    value: object = [] if kind == "list" else {}
    for _ in range(containers - 1):
        value = [value] if kind == "list" else {"k": value}
    return value


def containers(value: object) -> list[int]:
    """The identity of every list and object, walked without recursion."""
    found, pending = [], [value]
    while pending:
        node = pending.pop()
        if isinstance(node, (dict, list)):
            found.append(id(node))
            pending.extend(node.values() if isinstance(node, dict) else node)
    return found


# Defined inside each test, as in test_export: mutmut runs the suite twice in one
# process, and Hypothesis refuses a @given method called on a second instance.
EXAMPLES = settings(max_examples=300, deadline=None, derandomize=True, database=None)


class Text(unittest.TestCase):
    def test_indented_text_is_that_of_the_standard_library(self) -> None:
        @EXAMPLES
        @given(documents)
        def check(value: object) -> None:
            expected = json.dumps(value, ensure_ascii=False, indent=2)
            self.assertEqual(jsontree.indented(value), expected)

        check()

    def test_examples(self) -> None:
        for value in (
            {},
            [],
            [[], {}],
            {"b": 1, "a": [True, None, -0.0, 1.5e300, 'ü\U0001f600\n"']},
            [math.pi, 10**40, {"": {"x": []}}],
            "text",
            7,
        ):
            with self.subTest(value=value):
                self.assertEqual(
                    jsontree.indented(value), json.dumps(value, ensure_ascii=False, indent=2)
                )


class Copy(unittest.TestCase):
    def test_equal_text_same_key_order_and_no_shared_container(self) -> None:
        @EXAMPLES
        @given(documents)
        def check(value: object) -> None:
            copy = jsontree.copy_json(value)
            # Without sort_keys the text shows the order of the keys.
            self.assertEqual(json.dumps(copy), json.dumps(value))
            self.assertFalse(set(containers(copy)) & set(containers(value)))

        check()

    def test_changing_the_copy_leaves_the_original(self) -> None:
        value = {"z": [{"y": [1]}], "a": {}}
        copy = jsontree.copy_json(value)
        copy["z"][0]["y"].append(2)
        copy["a"]["new"] = 1
        self.assertEqual(value, {"z": [{"y": [1]}], "a": {}})


class Check(unittest.TestCase):
    def too_deep(self):
        return self.assertRaisesRegex(jsontree.TooDeep, f"^{TOO_DEEP}$")

    def test_the_constants(self) -> None:
        self.assertEqual(jsontree.MAX_ACTION_DEPTH, 1000)
        self.assertEqual(
            (jsontree.EVENT_DEPTH, jsontree.PLANS_DEPTH),
            (1001, 1002),
        )
        self.assertEqual((jsontree.DOCUMENT_DEPTH, jsontree.SEALED_DEPTH), (1003, 1004))
        self.assertTrue(issubclass(jsontree.TooDeep, ValueError))

    def test_the_limit_counts_every_container(self) -> None:
        for kind in ("list", "dict"):
            with self.subTest(kind):
                for limit in (1, 2, 5, 1004, 5000):
                    jsontree.check_json(nest(limit, kind), limit)
                    with self.too_deep():
                        jsontree.check_json(nest(limit + 1, kind), limit)
        jsontree.check_json([1, "a", None, True, 1.5], 1)
        jsontree.check_json("scalar", 0)
        with self.too_deep():
            jsontree.check_json({"a": [1], "b": [[1]]}, 2)

    def test_only_json_data_passes(self) -> None:
        class Named(str):
            pass

        for value in (
            (1,),
            {1: 2},
            [{"a": (1,)}],
            {"a": {Named("b"): 1}},
            object(),
            [Named("a")],
            b"bytes",
            {"a": {1.0}},
        ):
            with self.subTest(value=repr(value)):
                with self.assertRaisesRegex(ValueError, "^Value is not JSON data$") as caught:
                    jsontree.check_json(value, 10)
                self.assertNotIsInstance(caught.exception, jsontree.TooDeep)

    def test_a_value_that_contains_itself_is_refused_at_once(self) -> None:
        once: list = []
        once.append(once)
        twice: list = []
        twice.extend([twice, twice])  # breadth first would take 2**1000 steps
        mapping: dict = {}
        mapping.update(a=mapping, b=mapping)
        for name, value in (("once", once), ("twice", twice), ("object", mapping)):
            with self.subTest(name), self.too_deep():
                jsontree.check_json(value, jsontree.SEALED_DEPTH)

    def test_no_walk_recurses(self) -> None:
        value = nest(3000)
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(200)
        try:
            jsontree.check_json(value, 3000)
            copy = jsontree.copy_json(value)
            text = jsontree.indented(value)
        finally:
            sys.setrecursionlimit(limit)
        self.assertEqual(len(containers(copy)), 3000)
        self.assertEqual(text.count("["), 3000)


if __name__ == "__main__":
    unittest.main()
