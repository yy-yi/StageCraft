"""Model names confirmed to identify the same model in evaluation records."""


def canonical_model(model: str, effort: str) -> str:
    if model == "deepseek-flash[1m]":
        return "deepseek-flash"
    aliases = {"gpt-6-astra", "openai/gpt-6-astra",
               "openai/openai/gpt-6-astra"}
    return "gpt-6-astra" if effort == "high" and model in aliases else model
