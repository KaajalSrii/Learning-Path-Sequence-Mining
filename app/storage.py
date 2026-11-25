"""
File storage abstraction. LocalStorage writes to instance/uploads under random names.
To use cloud/object storage later, implement the same two methods (save, path_for)
in another class and return it from get_storage(); nothing else needs to change.
Validation: extension allow-list per kind + magic-byte check + size cap.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

from werkzeug.utils import secure_filename

MB = 1024 * 1024
KINDS = {
    "video": {"ext": {"mp4", "webm"}, "max": 100 * MB},
    "material": {"ext": {"pdf", "pptx", "docx", "zip", "txt", "csv", "png", "jpg", "jpeg"}, "max": 20 * MB},
    "submission": {"ext": {"pdf", "docx", "txt", "zip", "png", "jpg", "jpeg", "csv", "py"}, "max": 10 * MB},
    "avatar": {"ext": {"png", "jpg", "jpeg"}, "max": 2 * MB},
}
TEXT_EXT = {"txt", "csv", "py"}


class UploadError(ValueError):
    pass


def _magic_ok(ext: str, head: bytes) -> bool:
    if ext == "mp4":
        return head[4:8] == b"ftyp"
    if ext == "webm":
        return head[:4] == b"\x1a\x45\xdf\xa3"
    if ext == "pdf":
        return head[:4] == b"%PDF"
    if ext == "png":
        return head[:8] == b"\x89PNG\r\n\x1a\n"
    if ext in ("jpg", "jpeg"):
        return head[:3] == b"\xff\xd8\xff"
    if ext in ("zip", "docx", "pptx"):
        return head[:4] == b"PK\x03\x04"
    if ext in TEXT_EXT:
        return b"\x00" not in head
    return False


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, file_storage, kind: str) -> dict:
        rule = KINDS[kind]
        original = secure_filename(file_storage.filename or "")
        if not original or "." not in original:
            raise UploadError("Choose a file with a valid name and extension.")
        ext = original.rsplit(".", 1)[1].lower()
        if ext not in rule["ext"]:
            raise UploadError(f"File type .{ext} is not allowed here. Allowed: {', '.join(sorted(rule['ext']))}.")
        head = file_storage.stream.read(512)
        file_storage.stream.seek(0)
        if not _magic_ok(ext, head):
            raise UploadError("The file content does not match its extension.")
        stored = f"{uuid.uuid4().hex}.{ext}"
        path = self.root / stored
        file_storage.save(path)
        size = os.path.getsize(path)
        if size > rule["max"] or size == 0:
            path.unlink(missing_ok=True)
            raise UploadError(f"File must be between 1 byte and {rule['max'] // MB} MB.")
        return {"stored_name": stored, "original_name": original, "size_bytes": size}

    def path_for(self, stored_name: str) -> Path:
        p = (self.root / Path(stored_name).name).resolve()
        if self.root.resolve() not in p.parents:
            raise UploadError("Invalid file reference.")
        return p


def get_storage(app) -> LocalStorage:
    return LocalStorage(app.config["UPLOAD_DIR"])
