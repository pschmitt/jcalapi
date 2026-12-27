import asyncio
import datetime

from jcalapi import app as app_module


def test_the_range_moves_with_the_day(monkeypatch):
    """A jcalapi that runs for weeks must keep finding new events."""
    today = datetime.datetime(2026, 1, 30, 15, 0, tzinfo=datetime.timezone.utc)

    class Clock(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return today

    ends = []

    async def fetch(**kwargs):
        ends.append(kwargs["end"].date())
        return []

    monkeypatch.setattr(app_module.datetime, "datetime", Clock)
    monkeypatch.setattr(app_module, "get_google_events", fetch)
    # The fake clock cannot be pickled
    monkeypatch.setattr(app_module, "cache_events", lambda key: None)
    monkeypatch.setattr(app_module, "FUTURE_DAYS_IMPORT", 14)
    monkeypatch.setenv("GOOGLE_CREDENTIALS", "/credentials.json")
    asyncio.run(app_module.reload_google())
    today += datetime.timedelta(days=20)
    asyncio.run(app_module.reload_google())
    assert ends == [datetime.date(2026, 2, 13), datetime.date(2026, 3, 5)]


def test_past_days(monkeypatch):
    monkeypatch.setattr(app_module, "PAST_DAYS_IMPORT", 0)
    assert app_module.import_range()[0] is None
    monkeypatch.setattr(app_module, "PAST_DAYS_IMPORT", 3)
    monkeypatch.setattr(app_module, "FUTURE_DAYS_IMPORT", 4)
    start, end = app_module.import_range()
    assert (end.date() - start.date()).days == 7
