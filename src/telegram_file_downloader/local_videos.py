"""List, preview and recycle videos directly in the download root."""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path
from stat import S_ISREG
from uuid import uuid4

from .playback import VIDEO_TYPES
from .storage import RecycleBin, file_version, inside, internal_directory

PAGE_SIZE = 60


def video_type(name):
    suffix = Path(name).suffix.lower()
    mime = VIDEO_TYPES.get(suffix) or mimetypes.guess_type("file" + suffix)[0]
    return mime if mime and mime.startswith("video/") else None


def list_videos(root, page, search):
    needle = search.casefold()
    items = []
    with os.scandir(inside(root)) as entries:
        for entry in entries:
            name = entry.name
            if needle not in name.casefold() or internal_directory(name) or not video_type(name):
                continue
            try:
                # DirEntry.stat omits file identity on Windows.
                info = os.stat(entry.path, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if S_ISREG(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400:
                items.append(dict(name=name, size=info.st_size, version=file_version(info)))
    items.sort(key=lambda item: (item["name"].casefold(), item["name"]))
    total = len(items)
    page = min(page, max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE))
    start = (page - 1) * PAGE_SIZE
    return dict(items=items[start:start + PAGE_SIZE], total=total, page=page, page_size=PAGE_SIZE)


def selected_video(root, name, version):
    if Path(name).name != name or internal_directory(name):
        raise ValueError("请选择下载根目录中的视频")
    mime = video_type(name)
    if not mime:
        raise ValueError("请选择视频文件")
    file = inside(root, name)
    try:
        info = file.stat(follow_symlinks=False)
    except FileNotFoundError:
        raise ValueError("视频已移走或不存在，请刷新列表") from None
    if (not S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
            or file_version(info) != version):
        raise ValueError("视频已变化，请刷新后重新选择")
    return file, mime


def recycle_videos(root, selection):
    moved, failures = [], []
    with RecycleBin(root) as recycle:
        for name, version in selection.items():
            try:
                file, _ = selected_video(root, name, version)
                recycle.move(file, uuid4().hex, "local_video")
            except (OSError, ValueError) as exc:
                failures.append(dict(name=name, error=str(exc)))
            else:
                moved.append(name)
    return dict(moved=moved, failures=failures)
