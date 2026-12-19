"""Opt-in LiteRT-LM 0.21.0 launcher; no site-packages modifications."""
from importlib.metadata import version

BUDGETS = dict(none=0, minimal=128, low=512, medium=2048, high=4096, xhigh=8192)
DEFAULT_EFFORT = "medium"
ANSWER_RESERVE = 1024
MAX_OUTPUT = 12288


def prepare(body, endpoint):
    """Normalize effort and bound output before upstream request parsing."""
    nested = body.get("reasoning", {})
    if not isinstance(nested, dict):
        raise ValueError("reasoning must be an object")
    values = []
    for obj, key in ((body, "reasoning_effort"), (nested, "effort")):
        if key in obj:
            value = obj[key]
            if not isinstance(value, str) or value.lower() not in BUDGETS:
                raise ValueError("invalid reasoning effort")
            values.append(value.lower())
    if len(set(values)) > 1:
        raise ValueError("conflicting reasoning effort fields")
    effort = values[0] if values else DEFAULT_EFFORT
    keys = ("max_output_tokens",) if endpoint == "responses" else (
        "max_completion_tokens", "max_tokens")
    other_keys = ("max_completion_tokens", "max_tokens") if endpoint == "responses" else ("max_output_tokens",)
    if any(key in body for key in other_keys):
        raise ValueError("output limit belongs to another endpoint")
    limits = []
    for key in keys:
        if key in body:
            value = body[key]
            if type(value) is not int or value <= 0:
                raise ValueError("output limit must be a positive integer")
            limits.append(value)
    if len(set(limits)) > 1:
        raise ValueError("conflicting output limits")
    limit = min(limits[0] if limits else MAX_OUTPUT, MAX_OUTPUT)
    budget = min(BUDGETS[effort], max(0, limit - ANSWER_RESERVE))
    body[keys[0]] = limit
    body["reasoning_effort"] = effort
    return budget


def install():
    if version("litert-lm") != "0.21.0":
        raise RuntimeError("reasoning adapter requires LiteRT-LM 0.21.0")
    from litert_lm_cli.commands.serve import openai_common
    import litert_lm
    from litert_lm_cli.commands.serve.openai_handler import OpenAIHandler
    original_body = OpenAIHandler.parse_request_body
    original = openai_common.parse_thinking_config

    def parse_body(self):
        body = original_body(self)
        endpoint = self.path.split("?", 1)[0]
        if body is None or endpoint not in ("/v1/responses", "/v1/chat/completions"):
            return body
        try:
            if not isinstance(body, dict):
                raise ValueError("request must be an object")
            prepare(body, "responses" if endpoint == "/v1/responses" else "chat")
        except ValueError as exc:
            self.send_error(400, str(exc))
            return None
        return body

    OpenAIHandler.parse_request_body = parse_body

    def parse(body, model_id=None):
        # Both upstream endpoints call this parser. Chat parses its output
        # limit earlier, so the HTTP handler must normalize before dispatch.
        effort = body.get("reasoning_effort")
        if effort is None:
            return original(body, model_id=model_id)
        if effort not in BUDGETS:
            raise ValueError("invalid reasoning effort")
        limit = body.get("max_output_tokens", body.get("max_completion_tokens", MAX_OUTPUT))
        budget = min(BUDGETS[effort], max(0, limit - ANSWER_RESERVE))
        return litert_lm.ThinkingConfig(enable_thinking=budget > 0,
                                        thinking_token_budget=budget)
    openai_common.parse_thinking_config = parse


if __name__ == "__main__":
    install()
    from litert_lm_cli.main import main
    main()
