import argparse
import os

from promptql_api_sdk import PromptQLClient
from promptql_api_sdk.exceptions import PromptQLAPIError


def main():
    parser = argparse.ArgumentParser(description="Query the configured Hasura PromptQL project")
    parser.add_argument("prompt")
    args = parser.parse_args()
    key = os.getenv("PROMPTQL_API_KEY")
    if not key:
        parser.error("set PROMPTQL_API_KEY in this terminal first")
    settings = {"api_key": key, "timezone": "Asia/Karachi"}
    for env, name in (
        ("PROMPTQL_BUILD_VERSION", "build_version"),
        ("PROMPTQL_API_BASE_URL", "api_base_url"),
    ):
        if value := os.getenv(env):
            settings[name] = value
    try:
        result = PromptQLClient(**settings).query(args.prompt)
    except PromptQLAPIError:
        parser.exit(1, "PromptQL query failed. Check project access, API key, and build configuration.\n")
    for action in result.assistant_actions:
        if action.message:
            print(action.message)


if __name__ == "__main__":
    main()
