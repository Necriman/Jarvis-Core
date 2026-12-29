"""Календарь по закрытой ссылке iCal: Google, Outlook, iCloud и любой другой. Только чтение, без входа в аккаунт."""
import re
from datetime import date, datetime, timedelta, timezone

WEEK = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
MAX_EVENTS = 20000


def _lines(text):
    return re.sub(r"\r?\n[ \t]", "", text).splitlines()


def _prop(line):
    head, _, value = line.partition(":")
    name, *params = head.split(";")
    return name.upper(), dict(p.split("=", 1) for p in params if "=" in p), value


def _plain(value):
    return re.sub(r"\\([,;\\])", r"\1", value.replace("\\n", " ").replace("\\N", " ")).strip()


def _stamp(value):
    """«20270105T090000Z» → (naive datetime, весь ли день, UTC ли)."""
    m = re.fullmatch(r"(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d)(Z?))?", value.strip())
    if not m:
        raise ValueError("date")
    y, mo, d = map(int, m.groups()[:3])
    return (datetime(y, mo, d), True, False) if m[4] is None else (datetime(y, mo, d, int(m[4]), int(m[5]), min(59, int(m[6]))), False, bool(m[7]))


def _rule(value):
    return dict(p.split("=", 1) for p in value.upper().split(";") if "=" in p)


def _nth(day: date, codes: list) -> bool:
    """Подходит ли день под BYDAY: «MO», «2SU» (второе воскресенье), «-1FR» (последняя пятница)."""
    after = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    for code in codes:
        m = re.fullmatch(r"([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)", code)
        if m and WEEK[day.weekday()] == m[2]:
            n = int(m[1]) if m[1] else 0
            if not n or n == (day.day - 1) // 7 + 1 or n == -(((after - day).days - 1) // 7) - 1:
                return True
    return False


def occurs(rule: dict, start: date, day: date) -> bool:
    """Повторяется ли событие в этот день. UNTIL и COUNT проверяет вызывающий."""
    if day < start:
        return False
    step = max(1, int(rule.get("INTERVAL", "1") or 1))
    by_day = [c for c in rule.get("BYDAY", "").split(",") if c]
    by_date = [int(n) for n in rule.get("BYMONTHDAY", "").split(",") if n.lstrip("+-").isdigit()]
    months = [int(n) for n in rule.get("BYMONTH", "").split(",") if n.isdigit()]
    if months and day.month not in months:
        return False
    after = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    dated = day.day in by_date or day.day - (after - timedelta(days=1)).day - 1 in by_date
    match rule.get("FREQ"):
        case "DAILY":
            return (day - start).days % step == 0 and (not by_day or _nth(day, by_day))
        case "WEEKLY":
            weeks = ((day - timedelta(days=day.weekday())) - (start - timedelta(days=start.weekday()))).days // 7
            return weeks % step == 0 and (_nth(day, by_day) if by_day else day.weekday() == start.weekday())
        case "MONTHLY":
            if ((day.year - start.year) * 12 + day.month - start.month) % step:
                return False
            if by_date and not dated:
                return False
            return _nth(day, by_day) if by_day else bool(by_date) or day.day == start.day
        case "YEARLY":
            if (day.year - start.year) % step or not months and day.month != start.month:
                return False
            if by_date and not dated:
                return False
            return _nth(day, by_day) if by_day else bool(by_date) or day.day == start.day
    return False


def _within(rule, start: date, day: date, moment: datetime) -> bool:
    if rule.get("UNTIL"):
        until, whole, _ = _stamp(rule["UNTIL"])
        if (day > until.date()) if whole else (moment > until + timedelta(hours=14 if not rule["UNTIL"].endswith("Z") else 0)):
            return False
    if rule.get("COUNT", "").isdigit():
        count, cursor = int(rule["COUNT"]), start
        for _ in range(min(7400, (day - start).days)):  # сколько раз событие уже было до этого дня
            count -= occurs(rule, start, cursor)
            if count <= 0:
                return False
            cursor += timedelta(days=1)
    return True


class Calendar:
    def __init__(self, text: str):
        if "BEGIN:VCALENDAR" not in text[:2000].upper():
            raise ValueError("not a calendar")
        self.zones, self.events = {}, []
        zone, part, event, nested = None, None, None, 0
        for line in _lines(text):
            name, params, value = _prop(line)
            kind = value.strip().upper()
            if name == "BEGIN":
                if kind == "VTIMEZONE":
                    zone = {"id": "", "parts": []}
                elif kind in ("STANDARD", "DAYLIGHT") and zone is not None:
                    part = {}
                elif kind == "VEVENT":
                    event = {"skip": set(), "rule": {}}
                elif event is not None:
                    nested += 1  # напоминание внутри события: его поля не наши
            elif name == "END":
                if kind == "VTIMEZONE" and zone:
                    self.zones[zone["id"]] = zone["parts"]
                    zone = None
                elif kind in ("STANDARD", "DAYLIGHT") and part is not None:
                    if "at" in part and "offset" in part:
                        zone["parts"].append(part)
                    part = None
                elif kind == "VEVENT" and event is not None:
                    if "start" in event and event.get("status") != "CANCELLED" and len(self.events) < MAX_EVENTS:
                        self.events.append(event)
                    event, nested = None, 0
                elif event is not None:
                    nested = max(0, nested - 1)
            elif part is not None:
                self._zone_field(part, name, value)
            elif zone is not None:
                if name == "TZID":
                    zone["id"] = value.strip()
            elif event is not None and not nested:
                self._event_field(event, name, params, value)
        # Перенесённый один раз экземпляр повторяющегося события заменяет исходный
        moved = {(e["uid"], e["instead"]) for e in self.events if e.get("instead")}
        for e in self.events:
            if not e.get("instead"):
                e["skip"] |= {d for uid, d in moved if uid == e.get("uid")}

    @staticmethod
    def _zone_field(part, name, value):
        try:
            if name == "DTSTART":
                part["at"] = _stamp(value)[0]
            elif name == "TZOFFSETTO":
                m = re.fullmatch(r"([+-])(\d\d)(\d\d)(\d\d)?", value.strip())
                part["offset"] = timedelta(hours=int(m[2]), minutes=int(m[3])) * (1 if m[1] == "+" else -1)
            elif name == "RRULE":
                part["rule"] = _rule(value)
        except (ValueError, TypeError):
            pass

    @staticmethod
    def _event_field(event, name, params, value):
        try:
            if name in ("DTSTART", "DTEND"):
                at, whole, utc = _stamp(value)
                event["start" if name == "DTSTART" else "end"] = at
                if name == "DTSTART":
                    event.update(whole=whole, zone="UTC" if utc else params.get("TZID", "").strip('"'))
            elif name == "SUMMARY":
                event["title"] = _plain(value)[:200]
            elif name == "LOCATION":
                event["place"] = _plain(value)[:120]
            elif name == "UID":
                event["uid"] = value.strip()
            elif name == "STATUS":
                event["status"] = value.strip().upper()
            elif name == "RRULE":
                event["rule"] = _rule(value)
            elif name == "EXDATE":
                event["skip"] |= {_stamp(v)[0].date() for v in value.split(",")}
            elif name == "RECURRENCE-ID":
                event["instead"] = _stamp(value)[0].date()
        except ValueError:
            pass

    def _offset(self, zone, moment) -> timedelta | None:
        """Сдвиг пояса в этот момент с учётом летнего времени: по правилам из самого календаря."""
        best = None
        for part in self.zones.get(zone, []):
            onset = part["at"] if part["at"] <= moment else None
            if onset and part.get("rule"):
                for back in range(370):
                    day = moment.date() - timedelta(days=back)
                    if day < part["at"].date():
                        break
                    at = datetime.combine(day, part["at"].time())
                    if at <= moment and occurs(part["rule"], part["at"].date(), day) and _within(part["rule"], part["at"].date(), day, at):
                        onset = at
                        break
            if onset and (best is None or onset > best[0]):
                best = onset, part["offset"]
        if best is None and self.zones.get(zone):
            return self.zones[zone][0]["offset"]
        return best[1] if best else None

    def _here(self, event, moment) -> datetime:
        """Время события по часам этого компьютера."""
        if event["whole"]:
            return moment
        offset = timedelta() if event["zone"] == "UTC" else self._offset(event["zone"], moment)
        if offset is None:
            return moment  # пояс не указан: событие и так по местному времени
        return moment.replace(tzinfo=timezone(offset)).astimezone().replace(tzinfo=None)

    def on(self, day: date) -> list[dict]:
        """События дня по порядку: [{at, whole, title, place}]."""
        found = []
        for e in self.events:
            for shift in (0,) if e["whole"] else (-1, 0, 1):  # у автора события могла быть другая дата
                there = day + timedelta(days=shift)
                start = e["start"].date()
                if e["rule"]:
                    at = datetime.combine(there, e["start"].time())
                    if there in e["skip"] or not occurs(e["rule"], start, there) or not _within(e["rule"], start, there, at):
                        continue
                elif e["whole"]:
                    if not start <= day < max(e.get("end", e["start"]).date(), start + timedelta(days=1)):
                        continue
                    at = datetime.combine(day, e["start"].time())
                elif there != start:
                    continue
                else:
                    at = e["start"]
                here = self._here(e, at)
                if here.date() == day:
                    found.append({"at": here, "whole": e["whole"], "title": e.get("title") or "Без названия", "place": e.get("place", "")})
        return sorted(found, key=lambda x: (not x["whole"], x["at"], x["title"]))
