from decimal import Decimal

from .contracts import Capabilities, Plan, ProviderError, Request, Result, Usage


class DemoProvider:
    capabilities = Capabilities(structured_output=True, tool_calls=False, usage=True)

    async def plan(self, request: Request) -> Result:
        if request.tools:
            raise ProviderError("unsupported_tools")
        words = request.objective.casefold().split()
        if any("payment" in word or "callback" in word for word in words):
            checks = [
                "Match the synthetic payment identifier across both observations.",
                "Compare event time with observation time and retain each source.",
                "List missing delivery evidence before attributing a provider fault.",
            ]
        elif any("incident" in word or "timeout" in word for word in words):
            checks = [
                "Order incident observations by time.",
                "Identify evidence for each causal hypothesis.",
            ]
        else:
            checks = [
                "Identify the relevant source versions.",
                "Separate observed facts from unresolved hypotheses.",
            ]
        return Result(
            plan=Plan(objective=request.objective, checks=checks),
            usage=Usage(input_tokens=0, output_tokens=0),
            estimated_usd=Decimal(0),
        )
