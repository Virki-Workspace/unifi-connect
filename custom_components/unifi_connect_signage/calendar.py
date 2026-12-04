"""A calendar per screen: when Connect automations switch it, and to what.

Connect schedules are switch moments, not periods: at 08:00 a screen changes to a playlist and keeps it until the
next switch. A calendar event needs an end, so each switch shows as a short event of SWITCH_LENGTH. Automations
without a schedule (run by hand) and disabled ones are not shown; run them with the run_automation action.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .client import automation_runs
from .coordinator import describe_shadow
from .entity import ConnectEntity, screens

SWITCH_LENGTH = timedelta(minutes=15)
LOOK_AHEAD = timedelta(days=60)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    async_add_entities(ScheduleCalendar(coord, i) for i in screens(coord))


class ScheduleCalendar(ConnectEntity, CalendarEntity):
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "schedule")

    def _events(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        data = self.coordinator.data
        out = []
        for run in automation_runs(data.automations, start - SWITCH_LENGTH, end, self.coordinator.console_tz,
                                   device_id=self._device_id):
            shadow = run["devices"][0]["shadow"] if run["devices"] else {}
            what = describe_shadow(data, shadow)
            out.append(CalendarEvent(
                start=run["at"], end=run["at"] + SWITCH_LENGTH, summary=f"{what} ({run['name']})",
                description=(f"Connect automation '{run['name']}' switches this screen to: {what}. "
                             "The screen keeps this until the next switch. Offline screens miss it."),
                uid=f"{run['automation']}-{run['at'].isoformat()}"))
        return out

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.utcnow()
        events = self._events(now, now + LOOK_AHEAD)
        return next((e for e in events if e.end > now), None)

    async def async_get_events(self, hass: HomeAssistant, start_date: datetime, end_date: datetime) -> list[CalendarEvent]:
        return [e for e in self._events(start_date, end_date) if e.end > start_date]
