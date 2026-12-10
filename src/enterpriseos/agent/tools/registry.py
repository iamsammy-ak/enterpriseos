"""The tool registry: every capability of the agent is a typed tool registered here.

A tool has a Pydantic argument model, the permission it needs, a risk tier and an executor that calls the service
layer with the signed-in user's ``Principal``. There is no other way for the agent to read or change anything.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from ...errors import NotFound
from ...permissions import Principal
from ..schemas import Check, Executor, Previewer, Tool, Verifier

REGISTRY: dict[str, Tool] = {}


def tool(name: str, *, title: str, description: str, args: type[BaseModel], risk: str = "read",
         permissions: tuple[str, ...] = (), allowed_if: Check | None = None, plan: tuple[str, ...] = (),
         link: str = "/", examples: tuple[str, ...] = (), preview: Previewer | None = None,
         verify: Verifier | None = None) -> Callable[[Executor], Executor]:
    """Register ``fn`` as the executor of a tool."""

    def wrap(fn: Executor) -> Executor:
        if name in REGISTRY:
            raise ValueError(f"duplicate tool {name}")
        REGISTRY[name] = Tool(name=name, module=name.split(".")[0], title=title, description=description,
                              args_model=args, risk=risk, run=fn, permissions=permissions, allowed_if=allowed_if,
                              plan=plan, link=link, examples=examples, preview=preview, verify=verify)
        return fn

    return wrap


def get(name: str) -> Tool:
    if name not in REGISTRY:
        raise NotFound(f"Tool '{name}'")
    return REGISTRY[name]


def all_tools() -> list[Tool]:
    return sorted(REGISTRY.values(), key=lambda t: t.name)


def permitted(core: Any, p: Principal) -> list[Tool]:
    """The tools ``p`` may call. Only these are offered to a connected model."""
    return [t for t in all_tools() if t.permitted(core, p)]


class NoArgs(BaseModel):
    """A tool without arguments."""
