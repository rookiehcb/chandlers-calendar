import json
import os
import shutil
import tempfile
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from uuid import uuid4
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

from model import KINDS, Store


SETTINGS_FILE = "backup.json"
MANIFEST = "manifest.json"
ROOT_FILES = {"tags.json", "window.json"}
DATA_FOLDERS = {"records": ".json", "notes": ".md"}
TRANSACTION_MARKER = ".chandler-restore"


def managed_name(name):
    path = PurePosixPath(name)
    parts = path.parts
    if path.as_posix() != name or any(
        part in {".", "..", "/"} or part.endswith((" ", "."))
        or any(char in part for char in '\\:*?"<>|') or any(ord(char) < 32 for char in part)
        or Path(part).is_reserved()
        for part in parts
    ):
        return False
    if len(parts) == 1:
        return name in ROOT_FILES
    return len(parts) == 2 and DATA_FOLDERS.get(parts[0]) == path.suffix.lower()


def regular_file(path):
    return path.is_file() and not linked(path)


def linked(path):
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def managed_files(directory):
    for name in sorted(ROOT_FILES):
        path = directory / name
        if path.exists() or path.is_symlink():
            if not regular_file(path):
                raise ValueError(f"无法复制数据文件 {name}")
            yield name, path
    for name in DATA_FOLDERS:
        folder = directory / name
        if linked(folder) or (folder.exists() and not folder.is_dir()):
            raise ValueError(f"无法读取数据文件夹 {name}")
        if folder.is_dir():
            for path in sorted(folder.iterdir()):
                relative = f"{name}/{path.name}"
                if managed_name(relative):
                    if not regular_file(path):
                        raise ValueError(f"无法复制数据文件 {relative}")
                    yield relative, path


def source_data_directory(source):
    for directory in (source, source / "data"):
        if directory.is_dir() and any((directory / name).exists() for name in DATA_FOLDERS.keys() | ROOT_FILES):
            return directory.resolve()
    raise ValueError("选中的位置没有找到月历数据。请选择旧版的 data 文件夹或它所在的程序目录。")


def validate_store(directory):
    try:
        metadata = {}
        for path in (directory / "records").glob("*.json"):
            values = json.loads(path.read_text(encoding="utf-8"))
            identifier = values.get("id")
            if not isinstance(identifier, str) or not managed_name(f"records/{identifier}.json"):
                raise ValueError(f"无效事项标识 {path.name}")
            if identifier in metadata:
                raise ValueError(f"事项标识重复 {path.name}")
            note = values.get("note_file", "")
            if note and (not isinstance(note, str) or not managed_name(f"notes/{note}")):
                raise ValueError(f"无效笔记路径 {path.name}")
            metadata[identifier] = values
        store = Store(directory)
        config = store.window_state()
        if not isinstance(config, dict):
            raise ValueError("窗口配置应为 JSON 对象")
        for field in ("left", "top", "width", "height", "archive_hours", "opacity"):
            if field in config and type(config[field]) is not int:
                raise ValueError(f"窗口配置字段 {field} 应为整数")
        if not isinstance(config.get("folders", []), list) or not isinstance(config.get("theme", ""), str):
            raise ValueError("窗口配置中的主题或文件夹列表无效")
        for record in store.records.values():
            if record.kind not in KINDS or not managed_name(f"records/{record.id}.json"):
                raise ValueError("存在无效事项")
            if not isinstance(record.title, str) or not isinstance(record.body, str):
                raise ValueError("事项标题或正文无效")
            for value in (record.start, record.end, *record.excluded_days):
                if value:
                    date.fromisoformat(value)
            for value in (record.completed_at, record.archive_hold_until):
                if value:
                    datetime.fromisoformat(value)
        # Store skips missing Markdown files when loading. Restore must report that loss.
        for identifier, values in metadata.items():
            if values.get("kind") == "note" and identifier not in store.records:
                raise ValueError("笔记缺少正文文件")
        return store
    except (TypeError, AttributeError, KeyError, UnicodeError, ValueError) as error:
        raise ValueError(f"月历数据无法读取：{error}") from error


class Backups:
    def __init__(self, data, destination=None):
        self.data = Path(data).resolve()
        self.default_destination = self.data.parent / "Backups"
        self.destination = self.default_destination
        self.set_destination(destination)
        self.previous = self.data.with_name(f".{self.data.name}.calendar-restore")

    def set_destination(self, destination):
        folder = Path(destination).expanduser().resolve() if destination else self.default_destination.resolve()
        if folder.is_relative_to(self.data):
            raise ValueError("备份目录需在 data 文件夹之外。")
        self.destination = folder

    def recover_interrupted_restore(self):
        if not self.previous.exists():
            return
        if self.previous.resolve() != self.previous or not (self.previous / TRANSACTION_MARKER).is_file():
            raise OSError("发现无法识别的恢复目录，月历数据尚未更改。")
        previous_data = self.previous / "previous"
        if not self.data.exists() and previous_data.is_dir():
            previous_data.rename(self.data)
        if self.previous.is_dir():
            self.clean_transaction()

    def clean_transaction(self):
        # Only remove the dedicated transaction directory next to the selected data directory.
        if self.previous.resolve() == self.previous and (self.previous / TRANSACTION_MARKER).is_file():
            shutil.rmtree(self.previous)

    def snapshot(self, reason="manual", *, now=None):
        now = now or datetime.now().astimezone()
        destination = self.destination
        destination.mkdir(parents=True, exist_ok=True)
        if reason == "daily":
            target = destination / f"chandler-daily-{now:%Y-%m-%d}.zip"
        else:
            target = destination / f"chandler-{reason}-{now:%Y-%m-%d_%H%M%S}-{uuid4().hex[:8]}.zip"
        if target.is_file():
            return target
        with tempfile.TemporaryDirectory(dir=destination, prefix=".calendar-backup-") as temporary:
            staged = Path(temporary) / "backup.zip"
            entries = {}
            with ZipFile(staged, "w", compression=ZIP_DEFLATED, strict_timestamps=False) as archive:
                for name, path in managed_files(self.data):
                    info = path.stat()
                    archive.write(path, name)
                    self.check_unchanged(path, info)
                    entries[name] = info.st_mtime_ns
                archive.writestr(MANIFEST, json.dumps(
                    {"version": 1, "created": now.isoformat(), "files": entries}, ensure_ascii=False
                ))
            os.replace(staged, target)
        return target

    @staticmethod
    def check_unchanged(path, original):
        current = path.stat()
        if (original.st_size, original.st_mtime_ns) != (current.st_size, current.st_mtime_ns):
            raise OSError(f"文件正在保存，请稍后再试：{path.name}")

    def read_archive(self, source, stage):
        try:
            with ZipFile(source) as archive:
                names = archive.namelist()
                if len(names) != len({name.casefold() for name in names}):
                    raise ValueError("备份含有重复文件名。")
                if MANIFEST not in names or not all(name == MANIFEST or managed_name(name) for name in names):
                    raise ValueError("此文件不是受支持的月历备份。")
                manifest = json.loads(archive.read(MANIFEST).decode("utf-8"))
                files = manifest.get("files")
                if manifest.get("version") != 1 or not isinstance(files, dict) or set(files) != set(names) - {MANIFEST}:
                    raise ValueError("备份版本或文件清单无效。")
                for name, mtime in files.items():
                    target = stage / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as item, target.open("wb") as output:
                        shutil.copyfileobj(item, output)
                    os.utime(target, ns=(int(mtime), int(mtime)))
        except (BadZipFile, EOFError, KeyError, RuntimeError, TypeError, AttributeError, OverflowError) as error:
            raise ValueError("备份文件已损坏，或格式不受支持。") from error

    def copy_source(self, source, stage):
        directory = source_data_directory(source)
        if directory.is_relative_to(self.data) or self.data.is_relative_to(directory):
            raise ValueError("请选择与当前 data 分开的旧数据目录。")
        for name, path in managed_files(directory):
            info = path.stat()
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            self.check_unchanged(path, info)

    def prepare(self, source, *, migration=False):
        if self.previous.exists():
            raise OSError("有尚未完成的数据恢复，请重新启动月历后再试。")
        # Stage on the same volume. No live file is replaced until validation succeeds.
        self.previous.mkdir()
        (self.previous / TRANSACTION_MARKER).touch()
        stage = self.previous / "staged"
        stage.mkdir()
        try:
            if migration:
                self.copy_source(source, stage)
            else:
                self.read_archive(source, stage)
            return validate_store(stage)
        except Exception:
            self.clean_transaction()
            raise

    def replace_with(self, prepared):
        if prepared.directory != self.previous / "staged":
            raise ValueError("恢复数据尚未验证。")
        # Keep unrelated files, backup preferences and user files alongside the new data.
        def preserve(original, target, relative=""):
            for path in original.iterdir():
                name = f"{relative}{path.name}"
                if managed_name(name) or name == "calendar.lock":
                    continue
                destination = target / path.name
                if linked(path):
                    if not path.is_symlink():
                        raise ValueError(f"无法保留目录联接 {name}")
                    shutil.copy2(path, destination, follow_symlinks=False)
                elif path.name in DATA_FOLDERS and not relative and path.is_dir():
                    destination.mkdir(exist_ok=True)
                    preserve(path, destination, name + "/")
                elif path.is_dir():
                    shutil.copytree(path, destination, symlinks=True)
                else:
                    shutil.copy2(path, destination, follow_symlinks=False)

        preserve(self.data, prepared.directory)
        try:
            safety_copy = self.snapshot("before-restore")
        except OSError:
            if self.destination == self.default_destination:
                raise
            safety_copy = Backups(self.data).snapshot("before-restore")
        older = self.previous / "previous"
        self.data.rename(older)
        try:
            prepared.directory.rename(self.data)
        except OSError:
            older.rename(self.data)
            raise
        prepared.directory = self.data
        # Once installed, a cleanup failure leaves a recoverable old directory for the next launch.
        try:
            self.clean_transaction()
        except OSError:
            pass
        return prepared, safety_copy
