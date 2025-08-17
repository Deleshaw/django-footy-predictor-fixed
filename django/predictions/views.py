from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
import pandas as pd
from .models import FixturePrediction, EmailLog
from .services import fetch_and_score_weekend, DEFAULT_TZ

def index(request):
    # Show most recent prediction batch (or fetch live if none stored)
    latest = FixturePrediction.objects.order_by('-created_at')[:1]
    if not latest:
        # generate on the fly (does not store)
        df = fetch_and_score_weekend(tz_name=DEFAULT_TZ)
        very_high = df[df['confidence'] == 'Very High']
        table_html = very_high.to_html(index=False, classes='table table-striped table-sm')
        return render(request, 'predictions/index.html', {
            'generated_now': True,
            'table_html': table_html,
            'count': len(very_high)
        })
    # else show the newest batch (same created_at timestamp)
    newest_time = latest[0].created_at
    batch = FixturePrediction.objects.filter(created_at__date=newest_time.date()).order_by('-score')
    # convert to DataFrame for compact rendering
    rows = []
    for fp in batch:
        rows.append({
            "Date/Time": fp.kickoff_local.strftime("%Y-%m-%d %H:%M"),
            "League": fp.league,
            "Match": f"{fp.home_team} vs {fp.away_team}",
            "Score": fp.score,
            "Confidence": fp.confidence
        })
    df = pd.DataFrame(rows)
    very_high = df[df['Confidence'] == 'Very High']
    table_html = very_high.to_html(index=False, classes='table table-striped table-sm') if not very_high.empty else "<p>No Very High matches saved.</p>"
    return render(request, 'predictions/index.html', {
        'generated_now': False,
        'table_html': table_html,
        'count': len(very_high)
    })

def send_email_view(request):
    # Sends email using current weekend (live) Very High set
    df = fetch_and_score_weekend(tz_name=DEFAULT_TZ)
    vh = df[df['confidence'] == 'Very High']
    if vh.empty:
        return HttpResponse("No Very High matches to email.")
    temp = vh.copy()
    temp['Date/Time'] = pd.to_datetime(temp['kickoff_local']).dt.strftime('%Y-%m-%d %H:%M')
    temp['Match'] = temp['home_team'] + ' vs ' + temp['away_team']
    temp = temp[['Date/Time', 'league', 'Match', 'score', 'confidence']].rename(columns={'league':'League','score':'Score','confidence':'Confidence'})
    html_table = temp.to_html(index=False, classes='table table-striped table-sm')

    subject = "Weekend Football Predictions (Very High Confidence)"
    recipients = [e.strip() for e in request.GET.get('to', settings.EMAIL_HOST_USER).split(',') if e.strip()]
    if not recipients:
        return HttpResponse("No recipients provided. Use ?to=email1,email2")

    email = EmailMultiAlternatives(subject, "", settings.DEFAULT_FROM_EMAIL, recipients)
    email.attach_alternative(html_table, "text/html")
    # attach CSV
    csv_bytes = df.to_csv(index=False).encode('utf-8')
    email.attach('weekend_predictions.csv', csv_bytes, 'text/csv')
    email.send()

    EmailLog.objects.create(recipients=",".join(recipients), subject=subject, very_high_count=len(vh))
    return HttpResponse(f"Emailed Very High picks to {', '.join(recipients)}")

def history(request):
    logs = EmailLog.objects.order_by('-sent_at')[:50]
    return render(request, 'predictions/history.html', {'logs': logs})
