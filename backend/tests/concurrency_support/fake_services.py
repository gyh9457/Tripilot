"""Run the guarded concurrency supplier without the browser-specific gate."""

import os

from tests.browser_support.fake_services import create_app


def main():
    from tests.browser_support.guard import install_from_env

    install_from_env()
    import uvicorn

    uvicorn.run(create_app(browser_gate=False, stateful_mcp=True), host="127.0.0.1",
                port=int(os.environ["E2E_FAKE_PORT"]), loop="asyncio")


if __name__ == "__main__":
    main()
