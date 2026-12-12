# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TypeVar

from aether_di.exceptions import DependencyError

T = TypeVar("T")
_MISSING = object()
_INJECTABLE_ATTRIBUTE = "__aether_injectable__"


class Scope(StrEnum):
    """Supported provider lifetimes."""

    SINGLETON = "singleton"
    REQUEST = "request"
    TRANSIENT = "transient"


@dataclass(frozen=True, slots=True)
class InjectableOptions:
    """Metadata attached by ``Injectable`` to a provider class."""

    scope: Scope


def Injectable(*, scope: Scope | str = Scope.SINGLETON) -> Callable[[type[T]], type[T]]:
    """Attach a default lifetime to a provider class without constructing it.

    Args:
        scope: Default provider lifetime (``Scope.SINGLETON``,
            ``Scope.REQUEST``, or ``Scope.TRANSIENT``).

    Returns:
        Class decorator preserving the decorated class type.
    """
    normalized_scope = Scope(scope)

    def decorate(provider_class: type[T]) -> type[T]:
        setattr(
            provider_class,
            _INJECTABLE_ATTRIBUTE,
            InjectableOptions(scope=normalized_scope),
        )
        return provider_class

    return decorate


@dataclass(frozen=True, slots=True, init=False)
class Provider:
    """Declare a class, factory, value, or alias provider."""

    provide: object
    use_class: type[object] | None
    use_factory: Callable[..., object] | None
    use_value: object
    use_existing: object
    inject: tuple[object, ...]
    scope: Scope | None

    def __init__(
        self,
        *,
        provide: object,
        use_class: type[object] | None = None,
        use_factory: Callable[..., object] | None = None,
        use_value: object = _MISSING,
        use_existing: object = _MISSING,
        inject: Sequence[object] = (),
        scope: Scope | str | None = None,
    ) -> None:
        """Create a provider mapping a token to exactly one source.

        Args:
            provide: Injection token (class or ``Token`` instance).
            use_class: Concrete class to instantiate for the token.
            use_factory: Sync or async factory callable producing the value.
            use_value: Pre-built value bound directly to the token.
            use_existing: Alias token pointing to an existing provider.
            inject: Positional dependency tokens passed to ``use_factory``.
            scope: Optional lifetime overriding ``@Injectable(scope=...)``.

        Raises:
            ValueError: If zero or more than one provider source is given.
            TypeError: If ``provide`` is not hashable.
        """
        sources = sum(
            (
                use_class is not None,
                use_factory is not None,
                use_value is not _MISSING,
                use_existing is not _MISSING,
            )
        )
        if sources != 1:
            raise ValueError("Provider requires exactly one provider source")
        try:
            hash(provide)
        except TypeError as error:
            raise TypeError("Provider token must be hashable") from error

        object.__setattr__(self, "provide", provide)
        object.__setattr__(self, "use_class", use_class)
        object.__setattr__(self, "use_factory", use_factory)
        object.__setattr__(self, "use_value", use_value)
        object.__setattr__(self, "use_existing", use_existing)
        object.__setattr__(self, "inject", tuple(inject))
        object.__setattr__(self, "scope", Scope(scope) if scope is not None else None)


def provider_scope(provider: Provider) -> Scope:
    """Return the explicit or class-declared scope, defaulting to singleton."""
    if provider.scope is not None:
        return provider.scope
    if provider.use_class is not None:
        options = getattr(provider.use_class, "__aether_injectable__", None)
        if isinstance(options, InjectableOptions):
            return options.scope
    return Scope.SINGLETON


def as_provider(declaration: object) -> Provider:
    """Normalize a class or provider declaration into a Provider record."""
    if isinstance(declaration, Provider):
        return declaration
    if isinstance(declaration, type):
        if getattr(declaration, "_is_protocol", False):
            raise DependencyError(
                f"Protocol {declaration.__qualname__} cannot be constructed; "
                "register a concrete implementation with Provider"
            )
        return Provider(provide=declaration, use_class=declaration)
    raise TypeError(
        "Module providers must be classes or Provider declarations; "
        f"received {declaration!r}"
    )
