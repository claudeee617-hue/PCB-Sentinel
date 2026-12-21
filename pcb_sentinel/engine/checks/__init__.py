"""Check registry: import all check modules so decorators register them."""
from . import schematic  # noqa: F401
from . import pcb  # noqa: F401
from . import cross  # noqa: F401
from . import dfm  # noqa: F401
from . import analysis  # noqa: F401
from . import simulation  # noqa: F401
from . import specialists  # noqa: F401
from .base import REGISTRY, Check, CheckContext, aggregate_state, finding  # noqa: F401
