import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("reasoning_budget", Path(__file__).resolve().parents[1] / "local-gemma/scripts/reasoning_budget.py")
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


class BudgetTests(unittest.TestCase):
    def test_levels(self):
        for endpoint in ("chat", "responses"):
            for effort, budget in policy.BUDGETS.items():
                with self.subTest(endpoint=endpoint, effort=effort):
                    body = {"reasoning_effort": effort}
                    self.assertEqual(policy.prepare(body, endpoint), budget)

    def test_nested_and_default(self):
        self.assertEqual(policy.prepare({"reasoning": {"effort": "HIGH"}}, "responses"), 4096)
        self.assertEqual(policy.prepare({}, "chat"), 2048)

    def test_reserve_and_cap(self):
        body = {"reasoning_effort": "high", "max_tokens": 1500}
        self.assertEqual(policy.prepare(body, "chat"), 476)
        self.assertEqual(body["max_completion_tokens"], 1500)
        body = {"max_output_tokens": 999999}
        policy.prepare(body, "responses")
        self.assertEqual(body["max_output_tokens"], 12288)

    def test_invalid(self):
        for body in ({"reasoning_effort": None}, {"reasoning_effort": "bad"},
                     {"reasoning": []}, {"max_tokens": True},
                     {"max_tokens": 0}, {"max_tokens": 1, "max_completion_tokens": 2},
                     {"reasoning_effort": "low", "reasoning": {"effort": "high"}}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                policy.prepare(body, "chat")
