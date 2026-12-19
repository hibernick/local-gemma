"""Exercise real upstream Python handler and ThinkingConfig without a model."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("policy", Path(__file__).resolve().parents[1] / "local-gemma/scripts/reasoning_budget.py")
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


class Integration(unittest.TestCase):
    def test_upstream(self):
        from litert_lm_cli.commands.serve import openai_common
        from litert_lm_cli.commands.serve.openai_handler import OpenAIHandler
        with patch.object(OpenAIHandler, "parse_request_body", autospec=True) as original, patch.object(openai_common, "parse_thinking_config", openai_common.parse_thinking_config):
            policy.install()
            for endpoint in ("/v1/chat/completions", "/v1/responses"):
                for model in ("gemma4-12b", "gemma4-26b"):
                    for effort, budget in policy.BUDGETS.items():
                        handler = Mock()
                        handler.path = endpoint
                        original.return_value = {"model": model, "reasoning": {"effort": effort}}
                        body = OpenAIHandler.parse_request_body(handler)
                        config = openai_common.parse_thinking_config(body, model_id=model)
                        self.assertEqual(config.thinking_token_budget, budget)
                        self.assertEqual(config.enable_thinking, budget > 0)
                        handler.send_error.assert_not_called()
            handler = Mock()
            handler.path = "/v1/chat/completions"
            original.return_value = {"reasoning_effort": "bad"}
            self.assertIsNone(OpenAIHandler.parse_request_body(handler))
            self.assertEqual(handler.send_error.call_args.args[0], 400)


if __name__ == "__main__":
    unittest.main()
