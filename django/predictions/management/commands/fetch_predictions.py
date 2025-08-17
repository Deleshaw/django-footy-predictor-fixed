from django.core.management.base import BaseCommand
from django.utils import timezone
from predictions.services import fetch_and_score_weekend, DEFAULT_TZ
from predictions.models import FixturePrediction
import pandas as pd

class Command(BaseCommand):
    help = "Fetch and store weekend predictions (all leagues) into the database."

    def add_arguments(self, parser):
        parser.add_argument('--start', help='YYYY-MM-DD (local TZ)')
        parser.add_argument('--end', help='YYYY-MM-DD (local TZ)')

    def handle(self, *args, **opts):
        df = fetch_and_score_weekend(start_date=opts.get('start'), end_date=opts.get('end'), tz_name=DEFAULT_TZ)
        if df.empty:
            self.stdout.write(self.style.WARNING("No fixtures/predictions generated."))
            return
        # Save rows
        created = 0
        for _, row in df.iterrows():
            FixturePrediction.objects.create(
                league=row['league'],
                kickoff_local=row['kickoff_local'],
                venue=row.get('venue') or '',
                home_team=row['home_team'],
                away_team=row['away_team'],
                score=float(row['score']),
                confidence=row['confidence'],
                details=row.to_dict()
            )
            created += 1
        self.stdout.write(self.style.SUCCESS(f"Saved {created} predictions."))
