"""Budget-manager interface, its permissive implementation (Phase 3 M3d; ADR-004, A-43) and, in ``enforcing``, the one with
limits (Phase 4 M4c; A-106 to A-108). The Phase 4 modules are imported by name, so Phase 3 code never loads them."""
from .permissive import PermissiveBudgetManager
from .protocol import (CANDIDATE, COMPLETED, FAILED, INITIAL, Admission, BudgetError, BudgetEvent, BudgetManager,
                       BudgetState, FitJob, FitResult, InitialFit)

__all__ = ["CANDIDATE", "COMPLETED", "FAILED", "INITIAL", "Admission", "BudgetError", "BudgetEvent", "BudgetManager",
           "BudgetState", "FitJob", "FitResult", "InitialFit", "PermissiveBudgetManager"]
