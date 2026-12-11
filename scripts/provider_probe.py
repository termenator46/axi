"""Validate one structured planning response from an explicitly selected deployment."""

import argparse
import asyncio
import json

from packages.providers.catalog import enabled, plan


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("provider", choices=["demo", "ollama", "nim", "openai", "anthropic"])
    p.add_argument("--allow-remote-inference", action="store_true")
    args = p.parse_args()
    if args.provider not in ("demo", "ollama") and not args.allow_remote_inference:
        p.error("Remote inference may incur charges. Explicit opt-in required.")
    model = enabled().get(args.provider)
    if not model:
        p.error("Select the deployment in AXI_ENABLED_PROVIDERS first.")
    result = await plan(args.provider, model, "Compare timestamped synthetic payment observations.")
    assert result.plan and result.plan.checks
    print(
        json.dumps(
            {
                "provider": args.provider,
                "model": model,
                "checks": result.plan.checks,
                "usage": result.usage.model_dump() if result.usage else None,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
