from __future__ import annotations

import codecs
import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from lunar_python import Solar

KINDS = {"event": "日程", "task": "待办", "note": "笔记"}
REPEATS = {"none": "从不", "daily": "每天", "weekly": "每周", "monthly": "每月", "yearly": "每年"}
COLORS = {
    "湖蓝": "#3579b2",
    "青绿": "#197966",
    "青紫": "#7256bc",
    "玫红": "#af5075",
    "茶橙": "#ac6026",
    "墨蓝": "#496690",
}

# State Council holiday schedules for 2026 and 2027.
HOLIDAYS = {
    2026: (
        [("01-01", "01-03"), ("02-15", "02-23"), ("04-04", "04-06"),
         ("05-01", "05-05"), ("06-19", "06-21"), ("09-25", "09-27"), ("10-01", "10-07")],
        ("01-04", "02-14", "02-28", "05-09", "09-20", "10-10"),
    ),
    2027: (
        [("01-01", "01-03"), ("02-05", "02-13"), ("04-03", "04-05"),
         ("05-01", "05-05"), ("06-09", "06-09"), ("09-15", "09-15"), ("10-01", "10-07")],
        ("01-31", "02-14", "05-08", "09-26", "10-09"),
    ),
}


@lru_cache(maxsize=180)
def day_labels(day: date) -> tuple[str, str]:
    lunar = Solar.fromYmd(day.year, day.month, day.day).getLunar()
    subtext = lunar.getJieQi() or (
        lunar.getMonthInChinese() + "月" if lunar.getDay() == 1 else lunar.getDayInChinese()
    )
    breaks, workdays = HOLIDAYS.get(day.year, ((), ()))
    month_day = day.isoformat()[5:]
    badge = ""
    if month_day in workdays:
        badge = "班"
    elif any(start <= month_day <= end for start, end in breaks):
        badge = "休"
    return subtext, badge


@dataclass
class Tag:
    name: str
    color: str
    id: str = field(default_factory=lambda: uuid4().hex)


@dataclass
class Record:
    kind: str
    title: str = ""
    body: str = ""
    start: str = ""
    end: str = ""
    start_time: str = ""
    end_time: str = ""
    repeat: str = "none"
    tag_ids: list[str] = field(default_factory=list)
    pinned: bool = False
    done: bool = False
    id: str = field(default_factory=lambda: uuid4().hex)
    note_file: str = ""
    completed_at: str = ""
    archived: bool = False
    archive_hold_until: str = ""
    excluded_days: list[str] = field(default_factory=list)

    def covers(self, day: date) -> bool:
        return self.occurrence_on(day) is not None

    def occurrence_on(self, day: date) -> date | None:
        if not self.start or day.isoformat() in self.excluded_days:
            return None
        first = date.fromisoformat(self.start)
        if self.kind != "event":
            return first if first == day else None
        duration = (date.fromisoformat(self.end or self.start) - first).days
        if self.repeat == "none":
            return first if first <= day <= first + timedelta(days=duration) else None
        if day < first:
            return None
        earliest = max(first, day - timedelta(days=duration))
        if self.repeat in ("daily", "weekly"):
            interval = 1 if self.repeat == "daily" else 7
            occurrence = day - timedelta(days=(day - first).days % interval)
            return occurrence if occurrence >= earliest else None
        period = 1 if self.repeat == "monthly" else 12
        start_month = first.year * 12 + first.month - 1
        last_month = day.year * 12 + day.month - 1
        offset = (last_month - start_month) // period * period
        for month in range(start_month + offset, start_month - 1, -period):
            year, month_zero = divmod(month, 12)
            if (year, month_zero + 1) < (earliest.year, earliest.month):
                return None
            try:
                occurrence = date(year, month_zero + 1, first.day)
            except ValueError:
                continue
            if earliest <= occurrence <= day:
                return occurrence
        return None

    def spans_other_days(self) -> bool:
        return self.kind == "event" and (self.repeat != "none" or bool(self.end and self.end != self.start))

    def matches(self, query: str, kind: str, tag_id: str) -> bool:
        return (
            (not kind or kind == self.kind)
            and (not tag_id or tag_id in self.tag_ids)
            and query.casefold() in f"{self.title}\n{self.body}".casefold()
        )


def task_order(record: Record, today: str) -> tuple:
    if not record.start:
        group = 1
    else:
        group = 0 if record.start <= today else 2
    return (not record.pinned, group, record.start, record.title.casefold(), record.id)


def task_sections(records, today: str):
    tasks = [item for item in records if item.kind == "task" and not item.archived]
    active = {"置顶": [], "今天到期": [], "无截止日期": [], "未来": []}
    overdue = []
    for record in sorted((item for item in tasks if not item.done), key=lambda item: task_order(item, today)):
        if record.start and record.start < today:
            overdue.append(record)
        elif record.pinned:
            active["置顶"].append(record)
        elif not record.start:
            active["无截止日期"].append(record)
        elif record.start == today:
            active["今天到期"].append(record)
        else:
            active["未来"].append(record)
    finished = sorted(
        (item for item in tasks if item.done),
        key=lambda item: (item.completed_at, item.id),
        reverse=True,
    )
    return active, overdue, finished[:5]


def task_status(record: Record, today: str) -> str:
    if record.done:
        return "done"
    if record.start and record.start < today:
        return "overdue"
    return "task"


def should_auto_archive(record: Record, now: datetime, hours: int = 24) -> bool:
    if record.kind != "task" or record.archived:
        return False
    if record.archive_hold_until and now < datetime.fromisoformat(record.archive_hold_until):
        return False
    if record.done:
        if not record.completed_at:
            return False
        since = datetime.fromisoformat(record.completed_at).astimezone(timezone.utc)
    elif record.start:
        due = date.fromisoformat(record.start)
        if due >= now.astimezone().date():
            return False
        expires = due + timedelta(days=1)
        since = datetime(expires.year, expires.month, expires.day).astimezone(timezone.utc)
    else:
        return False
    return now - since >= timedelta(hours=hours)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
        ) as destination:
            temporary_path = Path(destination.name)
            destination.write(text)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def read_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def read_markdown(path: Path) -> str:
    content = path.read_bytes()
    if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return content.decode("utf-16")
    return content.decode("utf-8-sig", errors="replace")


class Store:
    def __init__(self, directory: Path):
        self.directory = directory
        self.tags = {
            item["id"]: Tag(**item) for item in read_json(directory / "tags.json", [])
        }
        self.records: dict[str, Record] = {}
        managed_notes = set()
        for path in (directory / "records").glob("*.json"):
            record = Record(**read_json(path, {}))
            if record.kind == "task" and record.done and not record.completed_at:
                record.completed_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
            if record.kind == "note":
                note_path = self.path_for(record)
                if not note_path.exists():
                    continue
                record.body = self.read_note(record)
                managed_notes.add(note_path)
            self.records[record.id] = record
        for path in (directory / "notes").glob("*.md"):
            if path in managed_notes:
                continue
            metadata, body = self.split_note(read_markdown(path), path.stem)
            if metadata is not None:
                record = Record(**metadata, body=body)
                self.records[record.id] = record
            else:
                heading = body.lstrip().split("\n", 1)[0].removeprefix("# ").strip()
                self.records[path.stem] = Record(
                    "note", title=heading or path.stem, body=body,
                    start=date.fromtimestamp(path.stat().st_mtime).isoformat(),
                    id=path.stem, note_file=path.name,
                )
        for record in self.records.values():
            record.tag_ids = [item for item in record.tag_ids if item in self.tags]

    def path_for(self, record: Record) -> Path:
        if record.kind == "note":
            name = record.note_file
            if name and Path(name).name == name and Path(name).suffix.lower() == ".md":
                return self.directory / "notes" / name
            return self.directory / "notes" / f"{record.id}.md"
        return self.directory / "records" / f"{record.id}.json"

    def new_note(self, day: date) -> Record:
        title = f"{day.month}月{day.day}日笔记"
        note = Record("note", title=title, start=day.isoformat(), note_file=f"{day.isoformat()} 笔记.md")
        number = 1
        while self.path_for(note).exists():
            number += 1
            note.note_file = f"{day.isoformat()} 笔记 {number}.md"
            note.title = f"{title} {number}"
        return note

    @staticmethod
    def split_note(text: str, note_id: str) -> tuple:
        header, separator, body = text.partition("\n")
        header = header.removesuffix("\r")
        if separator and header.startswith("<!-- ") and header.endswith(" -->"):
            try:
                metadata = json.loads(header[5:-4])
            except ValueError:
                return None, text
            if isinstance(metadata, dict) and metadata.get("kind") == "note" and metadata.get("id") == note_id:
                return metadata, body
        return None, text

    def read_note(self, record: Record) -> str:
        path = self.path_for(record)
        if not path.exists():
            return ""
        return self.split_note(read_markdown(path), record.id)[1]

    def sync_note_content(self) -> None:
        for record in self.records.values():
            if record.kind == "note":
                try:
                    record.body = self.read_note(record)
                except (OSError, UnicodeError):
                    continue

    def prepare_note(self, record: Record) -> Path:
        path = self.path_for(record)
        metadata_path = self.directory / "records" / f"{record.id}.json"
        values = asdict(record)
        values.pop("body")
        if path.exists():
            metadata, body = self.split_note(read_markdown(path), record.id)
            write_text(metadata_path, json.dumps(values, ensure_ascii=False, indent=2) + "\n")
            if metadata:
                write_text(path, body)
        else:
            body = record.body or f"# {record.title}\n\n"
            write_text(path, body)
            try:
                write_text(metadata_path, json.dumps(values, ensure_ascii=False, indent=2) + "\n")
            except OSError:
                path.unlink(missing_ok=True)
                raise
        record.body = body
        self.records[record.id] = record
        return path

    def save(self, record: Record) -> None:
        if record.kind == "note":
            self.prepare_note(record)
            return
        values = asdict(record)
        values.pop("note_file")
        text = json.dumps(values, ensure_ascii=False, indent=2) + "\n"
        write_text(self.path_for(record), text)
        self.records[record.id] = record

    def remove(self, record: Record) -> None:
        path = self.path_for(record)
        meta_path = self.directory / "records" / f"{record.id}.json"
        staged = None
        if record.kind == "note" and meta_path.exists():
            staged = meta_path.with_name(f".{record.id}.{uuid4().hex}.deleting")
            meta_path.replace(staged)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            if staged is not None:
                staged.replace(meta_path)
            raise
        self.records.pop(record.id, None)
        if staged is not None:
            staged.unlink(missing_ok=True)

    def save_tags(self, tags: dict[str, Tag]) -> None:
        text = json.dumps([asdict(tag) for tag in tags.values()], ensure_ascii=False, indent=2)
        write_text(self.directory / "tags.json", text + "\n")
        self.tags = tags
        for record in self.records.values():
            record.tag_ids = [item for item in record.tag_ids if item in tags]

    def window_state(self) -> dict:
        return read_json(self.directory / "window.json", {})

    def save_window_state(self, geometry: dict) -> None:
        write_text(self.directory / "window.json", json.dumps(geometry, indent=2) + "\n")
