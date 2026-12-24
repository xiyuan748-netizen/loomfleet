"""Bounded-memory encrypted checkpoints. Older Fernet checkpoints remain readable."""

import base64
import contextlib
import os
import secrets
import tempfile
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import filepolicy
from . import mesh as m

MAGIC = b"Loomfleet\x00\x02"
LEGACY_LIMIT = 192 * m.LIMIT
MAX = 16 * 1024 * m.LIMIT
EXTRA = 64 * m.LIMIT
MAX_ITEMS = 100_000


def key_bytes(path, *, create=False):
    m.check(not filepolicy.linked(path), "Choose a regular key file.")
    if create and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(Fernet.generate_key())
            output.flush()
            os.fsync(output.fileno())
    m.check(
        path.is_file() and path.stat().st_size == 44, "Expected a Loomfleet key file."
    )
    data = path.read_bytes()
    try:
        raw = base64.b64decode(data, altchars=b"-_", validate=True)
    except ValueError:
        raw = b""
    m.check(
        len(raw) == 32 and base64.urlsafe_b64encode(raw) == data, "Invalid backup key."
    )
    return raw


def cipher(master, salt, iv, tag=None):
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=MAGIC).derive(
        master
    )
    return Cipher(algorithms.AES(key), modes.GCM(iv, tag))


class EncryptedWriter:
    """Non-seekable target for ZipFile. No plaintext archive is created on backup."""

    def __init__(self, out, key):
        self.out = out
        self.count = 0
        salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
        header = MAGIC + salt + iv
        self.enc = cipher(key, salt, iv).encryptor()
        self.enc.authenticate_additional_data(header)
        out.write(header)

    def tell(self):
        return self.count

    def write(self, data):
        self.count += len(data)
        m.check(
            self.count <= MAX + EXTRA, "Checkpoint exceeds the encrypted archive limit."
        )
        self.out.write(self.enc.update(data))
        return len(data)

    def flush(self):
        self.out.flush()

    def finish(self):
        self.out.write(self.enc.finalize())
        self.out.write(self.enc.tag)
        self.out.flush()
        os.fsync(self.out.fileno())


@contextlib.contextmanager
def writer(path, key, *, replace=False):
    m.check(not filepolicy.linked(path), "Choose a regular archive file.")
    if not replace:
        m.check(
            not path.exists(),
            "Backup exists. Choose a new filename or explicitly allow replacement.",
        )
    if path.exists():
        m.check(path.is_file(), "Choose an archive filename.")
        with path.open("rb") as previous:
            start = previous.read(len(MAGIC))
        m.check(
            start == MAGIC or start.startswith(b"gAAAA"),
            "Refusing to replace an unrelated file.",
        )
    secret = key_bytes(key, create=not path.exists())
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            target = EncryptedWriter(out, secret)
            with zipfile.ZipFile(
                target, "w", zipfile.ZIP_DEFLATED, compresslevel=1
            ) as archive:
                yield archive
            target.finish()
            out.close()
            if replace:
                os.replace(tmp, path)
            else:
                # Preserve an unrelated file even if it appeared during the backup.
                os.link(tmp, path)
        finally:
            out.close()
            tmp.unlink(missing_ok=True)


def decrypt(source, data, master):
    size = os.fstat(source.fileno()).st_size
    m.check(size <= MAX + EXTRA + 128, "Archive is over the supported size.")
    if source.read(len(MAGIC)) != MAGIC:
        m.check(size <= LEGACY_LIMIT, "Unknown backup format.")
        source.seek(0)
        data.write(Fernet(base64.urlsafe_b64encode(master)).decrypt(source.read()))
        return 1
    salt = source.read(16)
    iv = source.read(12)
    count = size - source.tell() - 16
    m.check(count > 0, "Incomplete checkpoint.")
    source.seek(-16, os.SEEK_END)
    dec = cipher(master, salt, iv, source.read(16)).decryptor()
    header = MAGIC + salt + iv
    dec.authenticate_additional_data(header)
    source.seek(len(header))
    while count > 0:
        part = source.read(min(count, m.LIMIT))
        m.check(part, "Incomplete checkpoint.")
        data.write(dec.update(part))
        count -= len(part)
    data.write(dec.finalize())
    return 2


@contextlib.contextmanager
def reader(path, key):
    """Never parse or expose the temporary ZIP before verifying authentication."""
    m.check(
        path.is_file() and not filepolicy.linked(path),
        "Choose a local checkpoint file.",
    )
    secret = key_bytes(key)
    with tempfile.TemporaryFile() as tmp:
        try:
            with path.open("rb") as source:
                version = decrypt(source, tmp, secret)
        except (InvalidToken, InvalidTag, ValueError):
            raise ValueError(
                "Checkpoint unreadable. Verify the archive and key."
            ) from None
        tmp.seek(0)
        try:
            with zipfile.ZipFile(tmp) as archive:
                yield archive, version
        except (zipfile.BadZipFile, NotImplementedError, EOFError) as error:
            raise ValueError("Invalid checkpoint data.") from error
