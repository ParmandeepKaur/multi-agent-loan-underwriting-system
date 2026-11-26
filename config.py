"""Central configuration and Semantic Kernel bootstrap for the underwriting system."""

from typing import Any, Optional

DEFAULT_ANNUAL_INTEREST_RATE = 12.0
MAX_DTI_RATIO = 0.40
MAX_TENURE_MONTHS = 84
MONEY_PRECISION = 2

try:
    from semantic_kernel import Kernel
    from semantic_kernel.functions import kernel_function

    SEMANTIC_KERNEL_AVAILABLE = True
except Exception:  # pragma: no cover - exercised only when SK is absent
    SEMANTIC_KERNEL_AVAILABLE = False
    Kernel = None

    def kernel_function(
        name: Optional[str] = None, description: Optional[str] = None
    ):
        """Minimal stand-in so the deterministic pipeline runs without the SDK."""

        def decorator(func):
            func.__kernel_function_name__ = name or func.__name__
            func.__kernel_function_description__ = description or (func.__doc__ or "")
            return func

        return decorator


def build_kernel(plugin_name: str, plugin: Any):
    """Register one agent plugin in a fresh Semantic Kernel instance.

    ponytail: registration is best-effort. The underwriting pipeline is fully
    deterministic, so tests and demos never require an LLM endpoint or API key.
    Upgrade path: pass the kernel into a ChatCompletionAgent if free-text
    reasoning is ever required alongside the audited tool calls.
    """
    if not SEMANTIC_KERNEL_AVAILABLE:
        return None
    try:
        kernel = Kernel()
        kernel.add_plugin(plugin, plugin_name=plugin_name)
        return kernel
    except Exception:
        return None
