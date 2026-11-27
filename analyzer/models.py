from django.db import models


class DailyAnalysisUsage(models.Model):
    """Tracks per-IP daily analysis counts to protect API quota."""

    ip_hash = models.CharField(max_length=64)
    usage_date = models.DateField()
    count = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["ip_hash", "usage_date"],
                name="unique_ip_usage_per_day",
            )
        ]
        indexes = [
            models.Index(fields=["ip_hash", "usage_date"]),
        ]
        verbose_name = "Daily analysis usage"
        verbose_name_plural = "Daily analysis usages"

    def __str__(self) -> str:
        return f"{self.ip_hash[:10]}... ({self.usage_date}): {self.count}"
