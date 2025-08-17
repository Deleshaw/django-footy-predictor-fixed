from django.contrib import admin
from .models import League, FixturePrediction, EmailLog

@admin.register(League)
class LeagueAdmin(admin.ModelAdmin):
    list_display = ('name', 'api_id')

@admin.register(FixturePrediction)
class FixturePredictionAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'league', 'home_team', 'away_team', 'score', 'confidence', 'kickoff_local')
    list_filter = ('league', 'confidence')
    search_fields = ('home_team', 'away_team', 'venue')

@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = ('sent_at', 'recipients', 'subject', 'very_high_count')
