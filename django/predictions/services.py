import os, sys, time
import datetime as dt
from typing import Dict, Any, List, Tuple, Optional
import pandas as pd
import requests
from dateutil import tz
from django.conf import settings

API_HOST = "https://v3.football.api-sports.io"

LEAGUES = {
    "Premier League": 39,
    "La Liga": 140,
    "Serie A": 135,
    "Bundesliga": 78,
    "Ligue 1": 61
}

WEIGHTS = {
    "home_form": 0.22,
    "away_weakness": 0.18,
    "position_gap": 0.20,
    "head_to_head": 0.10,
    "player_strength": 0.20,
    "injury_factor": 0.10
}

RECENT_N = 5
H2H_RECENT = 6
DEFAULT_TZ = getattr(settings, 'TIME_ZONE', 'Europe/London')

def api_get(endpoint: str, params: Dict[str, Any], retry: int = 2, sleep: float = 0.75) -> Optional[Dict[str, Any]]:
    headers = {"x-apisports-key": settings.API_FOOTBALL_KEY}
    url = f"{API_HOST}/{endpoint.lstrip('/')}"
    for attempt in range(retry + 1):
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=30)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (429, 502, 503):
                time.sleep(sleep * (attempt + 1))
                continue
            sys.stderr.write(f"[WARN] GET {url} {params} -> HTTP {resp.status_code}: {resp.text[:200]}\n")
            return None
        except requests.RequestException as e:
            sys.stderr.write(f"[WARN] Exception GET {url}: {e}\n")
            time.sleep(sleep * (attempt + 1))
    return None

def to_utc_range(start_local: dt.datetime, end_local: dt.datetime, tz_name: str = DEFAULT_TZ) -> Tuple[str, str]:
    tzinfo = tz.gettz(tz_name)
    start = start_local.replace(tzinfo=tzinfo).astimezone(tz.UTC)
    end = end_local.replace(tzinfo=tzinfo).astimezone(tz.UTC)
    return start.date().isoformat(), end.date().isoformat()

def upcoming_weekend_range(now: Optional[dt.datetime] = None, tz_name: str = DEFAULT_TZ) -> Tuple[dt.datetime, dt.datetime]:
    if now is None:
        now = dt.datetime.now(tz=tz.gettz(tz_name))
    weekday = now.weekday()
    days_until_friday = (4 - weekday) % 7
    friday = (now + dt.timedelta(days=days_until_friday)).replace(hour=0, minute=0, second=0, microsecond=0)
    sunday = (friday + dt.timedelta(days=2)).replace(hour=23, minute=59, second=59, microsecond=0)
    return friday, sunday

def get_current_season(league_id: int) -> Optional[int]:
    data = api_get("/leagues", {"id": league_id})
    if not data or not data.get("response"):
        return None
    seasons = data["response"][0].get("seasons", [])
    for s in seasons:
        if s.get("current"):
            return s.get("year")
    years = [s.get("year") for s in seasons if s.get("year")]
    return max(years) if years else None

def get_fixtures(league_id: int, start_date: str, end_date: str) -> List[Dict[str, Any]]:
    data = api_get("/fixtures", {"league": league_id, "from": start_date, "to": end_date})
    if not data or not data.get("response"):
        return []
    return data["response"]

def get_standings_map(league_id: int, season: int) -> Dict[int, Dict[str, Any]]:
    data = api_get("/standings", {"league": league_id, "season": season})
    mapping = {}
    if not data or not data.get("response"):
        return mapping
    try:
        standings_list = data["response"][0]["league"]["standings"][0]
        for row in standings_list:
            team_id = row["team"]["id"]
            mapping[team_id] = {
                "rank": row.get("rank"),
                "points": row.get("points"),
                "goalsDiff": row.get("goalsDiff"),
                "form": row.get("form")
            }
    except Exception as e:
        sys.stderr.write(f"[WARN] parsing standings: {e}\n")
    return mapping

def get_team_stats(league_id: int, season: int, team_id: int) -> Dict[str, Any]:
    data = api_get("/teams/statistics", {"league": league_id, "season": season, "team": team_id})
    return data.get("response", {}) if data else {}

def parse_form_string(form_str: Optional[str]) -> float:
    if not form_str:
        return 0.5
    total = 0.0
    count = 0
    for ch in form_str.strip():
        if ch == "W":
            total += 1.0; count += 1
        elif ch == "D":
            total += 0.5; count += 1
        elif ch == "L":
            count += 1
    return (total / count) if count else 0.5

def get_h2h(home_id: int, away_id: int, last_n: int = H2H_RECENT) -> List[Dict[str, Any]]:
    data = api_get("/fixtures/headtohead", {"h2h": f"{home_id}-{away_id}", "last": last_n})
    if not data or not data.get("response"):
        return []
    return data["response"]

def h2h_home_edge(h2h_list: List[Dict[str, Any]], home_id: int) -> float:
    if not h2h_list:
        return 0.5
    wins = 0.0; games = 0
    for fx in h2h_list:
        games += 1
        teams = fx.get("teams", {})
        bonus = 0.1 if teams.get("home", {}).get("id") == home_id and teams.get("home", {}).get("winner") else 0.0
        if teams.get("home", {}).get("winner"):
            wins += 1.0 + bonus
        elif teams.get("away", {}).get("winner"):
            wins += 0.0
        else:
            wins += 0.5
    return min(1.0, max(0.0, wins / games))

def get_injuries_count(team_id: int, season: int) -> int:
    data = api_get("/injuries", {"team": team_id, "season": season})
    if not data or not data.get("response"):
        return 0
    players = set()
    for row in data["response"]:
        pid = (row.get("player") or {}).get("id")
        if pid:
            players.add(pid)
    return len(players)

def get_recent_player_strength(team_id: int, season: int, last_n: int = RECENT_N) -> float:
    fixtures_data = api_get("/fixtures", {"team": team_id, "season": season, "last": last_n})
    if not fixtures_data or not fixtures_data.get("response"):
        return 0.5
    fixture_ids = [fx["fixture"]["id"] for fx in fixtures_data["response"] if fx.get("fixture", {}).get("id")]
    if not fixture_ids:
        return 0.5
    per_fixture_scores = []
    for fid in fixture_ids:
        pl_data = api_get("/fixtures/players", {"fixture": fid})
        if not pl_data or not pl_data.get("response"):
            continue
        ratings = []
        try:
            for team_block in pl_data["response"]:
                if team_block.get("team", {}).get("id") != team_id:
                    continue
                for p in team_block.get("players", []):
                    stat = p.get("statistics", [{}])[0]
                    rating = (stat.get("games") or {}).get("rating")
                    if rating is None:
                        continue
                    try:
                        ratings.append(float(rating))
                    except:
                        continue
        except Exception as e:
            sys.stderr.write(f"[WARN] parsing player ratings for fixture {fid}: {e}\n")
        if ratings:
            ratings.sort(reverse=True)
            top11 = ratings[:11]
            per_fixture_scores.append(sum(top11) / len(top11))
    if not per_fixture_scores:
        return 0.5
    avg_rating = sum(per_fixture_scores) / len(per_fixture_scores)
    def norm(r: float) -> float:
        return min(1.0, max(0.0, (r - 5.0) / (8.5 - 5.0)))
    return norm(avg_rating)

def normalize_gap(value: float, max_abs: float, invert: bool = False) -> float:
    if max_abs <= 0:
        return 0.5
    x = max(-max_abs, min(max_abs, value)) / max_abs
    val = (x + 1.0) / 2.0
    return 1.0 - val if invert else val

def score_match(league_id: int, season: int, fixture: Dict[str, Any]) -> Dict[str, Any]:
    home = fixture["teams"]["home"]; away = fixture["teams"]["away"]
    home_id, away_id = home["id"], away["id"]
    home_name, away_name = home["name"], away["name"]

    stats_home = get_team_stats(league_id, season, home_id)
    stats_away = get_team_stats(league_id, season, away_id)

    home_form_score = parse_form_string(stats_home.get("form"))
    try:
        away_record = (stats_away.get("fixtures") or {}).get("played", {}).get("away", 0)
        away_wins = (stats_away.get("fixtures") or {}).get("wins", {}).get("away", 0)
        away_win_pct = (away_wins / away_record) if away_record else parse_form_string(stats_away.get("form"))
    except Exception:
        away_win_pct = parse_form_string(stats_away.get("form"))
    away_weakness = 1.0 - away_win_pct

    standings = get_standings_map(league_id, season)
    home_rank = standings.get(home_id, {}).get("rank")
    away_rank = standings.get(away_id, {}).get("rank")
    if home_rank is None or away_rank is None:
        position_component = 0.5; pos_gap = None
    else:
        raw_gap = (away_rank - home_rank)
        position_component = normalize_gap(raw_gap, max_abs=18)
        pos_gap = raw_gap

    h2h_list = get_h2h(home_id, away_id, last_n=H2H_RECENT)
    h2h_component = h2h_home_edge(h2h_list, home_id)

    home_players_strength = get_recent_player_strength(home_id, season, last_n=RECENT_N)
    away_players_strength = get_recent_player_strength(away_id, season, last_n=RECENT_N)
    ps_delta = home_players_strength - away_players_strength
    player_strength_component = normalize_gap(ps_delta, max_abs=0.6)

    home_inj = get_injuries_count(home_id, season)
    away_inj = get_injuries_count(away_id, season)
    inj_diff = away_inj - home_inj
    injury_component = normalize_gap(inj_diff, max_abs=6)

    score = 100.0 * (
        WEIGHTS["home_form"] * home_form_score +
        WEIGHTS["away_weakness"] * away_weakness +
        WEIGHTS["position_gap"] * position_component +
        WEIGHTS["head_to_head"] * h2h_component +
        WEIGHTS["player_strength"] * player_strength_component +
        WEIGHTS["injury_factor"] * injury_component
    )

    return {
        "league_id": league_id,
        "season": season,
        "fixture_id": fixture["fixture"]["id"],
        "date_utc": fixture["fixture"]["date"],
        "venue": fixture["fixture"]["venue"]["name"] if fixture["fixture"].get("venue") else None,
        "home_team": home_name,
        "away_team": away_name,
        "home_form_component": round(home_form_score, 3),
        "away_weakness_component": round(away_weakness, 3),
        "position_component": round(position_component, 3),
        "h2h_component": round(h2h_component, 3),
        "player_strength_component": round(player_strength_component, 3),
        "injury_component": round(injury_component, 3),
        "home_player_strength": round(home_players_strength, 3),
        "away_player_strength": round(away_players_strength, 3),
        "home_injuries": home_inj,
        "away_injuries": away_inj,
        "position_gap": pos_gap,
        "score": round(score, 1),
        "confidence": "Very High" if score >= 75 else "High" if score >= 65 else "Medium" if score >= 55 else "Low"
    }

def fetch_and_score_weekend(start_date: Optional[str]=None, end_date: Optional[str]=None, tz_name: str=DEFAULT_TZ) -> pd.DataFrame:
    # decide window
    if start_date and end_date:
        s_local = dt.datetime.fromisoformat(start_date)
        e_local = dt.datetime.fromisoformat(end_date).replace(hour=23, minute=59, second=59)
    else:
        friday, sunday = upcoming_weekend_range(tz_name=tz_name)
        s_local, e_local = friday, sunday
    s_utc, e_utc = to_utc_range(s_local, e_local, tz_name=tz_name)

    rows = []
    for league_name, league_id in LEAGUES.items():
        season = get_current_season(league_id)
        if not season: 
            continue
        fixtures = get_fixtures(league_id, s_utc, e_utc)
        for fx in fixtures:
            try:
                status_short = (fx.get("fixture") or {}).get("status", {}).get("short")
                if status_short in ("PST", "CANC", "TBD"):
                    continue
                scored = score_match(league_id, season, fx)
                scored["league"] = league_name
                rows.append(scored)
            except Exception as e:
                sys.stderr.write(f"[WARN] scoring fixture failed: {e}\n")
                continue

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    dt_utc = pd.to_datetime(df["date_utc"], utc=True, errors="coerce")
    df["kickoff_local"] = dt_utc.dt.tz_convert(tz_name)
    cols = [
        "league", "kickoff_local", "venue", "home_team", "away_team",
        "score", "confidence",
        "home_form_component", "away_weakness_component", "position_component",
        "h2h_component", "player_strength_component", "injury_component",
        "home_player_strength", "away_player_strength", "home_injuries", "away_injuries",
        "position_gap", "fixture_id", "season", "league_id", "date_utc"
    ]
    df = df[cols].sort_values(["score", "league", "kickoff_local"], ascending=[False, True, True])
    return df
