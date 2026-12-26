"""Live, read-only readings of this PC.  Nothing is stored."""

from .service import MetricsService, get_metrics_service

__all__ = ["MetricsService", "get_metrics_service"]
