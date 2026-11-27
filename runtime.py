"""Explicit composition boundary for legacy HTTP modules.

New domain services should accept narrow dependencies in constructors. The
adapter is transitional: no reverse import of app or module-name discovery.
"""
from collections.abc import Mapping


class RuntimeServices:
    def __init__(self, providers: Mapping):
        self._providers = providers

    def __getattr__(self, name):
        try:
            return self._providers[name]
        except KeyError:
            raise AttributeError(f'Nie zarejestrowano usługi RK: {name}') from None


def require_runtime(handler):
    runtime = getattr(handler, 'rk_runtime', None)
    if runtime is None:
        raise RuntimeError('Brak jawnie przekazanego kontekstu RK')
    return runtime


def validate_mixins(mixins, runtime):
    owners = {}
    for cls in mixins:
        for name in cls.__dict__:
            if name.startswith('__') or name == 'rk_required_services':
                continue
            if name in owners:
                raise RuntimeError(f'Kolizja modułów: {name} ({owners[name]}, {cls.__name__})')
            owners[name] = cls.__name__
        for name in getattr(cls, 'rk_required_services', ()):
            getattr(runtime, name)
