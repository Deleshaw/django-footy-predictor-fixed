from django.db import models

class League(models.Model):
    name = models.CharField(max_length=100)
    api_id = models.IntegerField(unique=True)

    def __str__(self):
        return self.name

class FixturePrediction(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    league = models.CharField(max_length=100)
    kickoff_local = models.DateTimeField()
    venue = models.CharField(max_length=200, null=True, blank=True)
    home_team = models.CharField(max_length=120)
    away_team = models.CharField(max_length=120)
    score = models.FloatField()
    confidence = models.CharField(max_length=20)
    details = models.JSONField(default=dict)  # store components & raw fields

    class Meta:
        indexes = [
            models.Index(fields=['created_at']),
            models.Index(fields=['league', 'kickoff_local']),
            models.Index(fields=['confidence']),
        ]

class EmailLog(models.Model):
    sent_at = models.DateTimeField(auto_now_add=True)
    recipients = models.TextField()
    subject = models.CharField(max_length=200)
    very_high_count = models.IntegerField(default=0)

    def __str__(self):
        return f"{self.sent_at:%Y-%m-%d %H:%M} to {self.recipients}"
