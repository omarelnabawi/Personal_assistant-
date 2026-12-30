"""Windows implementation of the directory-anchored primitives in ``fs``.

Win32 paths are re-resolved from the drive root on every call, so a parent
directory swapped for a junction between two calls would redirect the second
one.  The native ``Nt*`` calls accept an open directory handle plus one entry
name, which is what ``dir_fd`` gives on POSIX.  Every open here also passes
``FILE_OPEN_REPARSE_POINT``, so links are opened as themselves, never followed,
and then refused.

Handles are returned as C runtime descriptors: ``os.read``, ``os.write``,
``os.fsync``, ``os.fstat`` and ``os.close`` work on them as usual.  This module
is imported on Windows only.
"""

from __future__ import annotations

import ctypes
import errno
import msvcrt
import os
import stat
from ctypes import wintypes

_ntdll = ctypes.WinDLL("ntdll")
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Access rights
_DELETE = 0x00010000
_SYNCHRONIZE = 0x00100000
_READ_DATA = 0x0001  # FILE_LIST_DIRECTORY for a directory
_WRITE_DATA = 0x0002  # FILE_ADD_FILE for a directory
_ADD_SUBDIRECTORY = 0x0004
_TRAVERSE = 0x0020
_READ_ATTRIBUTES = 0x0080
_WRITE_ATTRIBUTES = 0x0100
_SHARE_ALL = 0x7

_DIR_ACCESS = (
    _READ_DATA | _WRITE_DATA | _ADD_SUBDIRECTORY | _TRAVERSE | _READ_ATTRIBUTES | _SYNCHRONIZE
)

# NtCreateFile dispositions and options
_FILE_OPEN = 1
_FILE_CREATE = 2
_FILE_OPEN_IF = 3
_FILE_OVERWRITE = 4
_FILE_OVERWRITE_IF = 5
_OPT_DIRECTORY = 0x00000001
_OPT_SYNC_NONALERT = 0x00000020
_OPT_NON_DIRECTORY = 0x00000040
_OPT_OPEN_REPARSE_POINT = 0x00200000

_OBJ_CASE_INSENSITIVE = 0x40
_ATTRIBUTE_NORMAL = 0x80

# NtSetInformationFile classes and flags
_INFO_RENAME = 10
_INFO_LINK = 11
_INFO_DISPOSITION = 13
_INFO_DISPOSITION_EX = 64
_INFO_RENAME_EX = 65
_RENAME_REPLACE = 0x1
_RENAME_POSIX = 0x2
_DISPOSITION_DELETE = 0x1
_DISPOSITION_POSIX = 0x2
_DISPOSITION_IGNORE_READONLY = 0x10

# CreateFileW, used only for the workspace root
_OPEN_EXISTING = 3
_FLAG_BACKUP_SEMANTICS = 0x02000000
_FLAG_OPEN_REPARSE_POINT = 0x00200000
_INVALID_HANDLE = ctypes.c_void_p(-1).value

_STATUS_INVALID_INFO_CLASS = 0xC0000003
_STATUS_INVALID_PARAMETER = 0xC000000D
_STATUS_INVALID_DEVICE_REQUEST = 0xC0000010
_STATUS_NOT_SUPPORTED = 0xC00000BB

# The filesystem or Windows version lacks the POSIX-style variant.
_NO_EX_SUPPORT = {
    _STATUS_INVALID_INFO_CLASS,
    _STATUS_INVALID_PARAMETER,
    _STATUS_INVALID_DEVICE_REQUEST,
    _STATUS_NOT_SUPPORTED,
}

# Statuses whose generic Win32 translation loses the meaning we need.
_STATUS_ERRNO = {
    0xC0000033: errno.EINVAL,  # OBJECT_NAME_INVALID
    0xC00000BA: errno.EISDIR,  # FILE_IS_A_DIRECTORY
    0xC0000103: errno.ENOTDIR,  # NOT_A_DIRECTORY
    _STATUS_INVALID_DEVICE_REQUEST: errno.ENOTSUP,
    _STATUS_NOT_SUPPORTED: errno.ENOTSUP,
}


class _UnicodeString(ctypes.Structure):
    _fields_ = (
        ("Length", wintypes.USHORT),
        ("MaximumLength", wintypes.USHORT),
        ("Buffer", ctypes.c_void_p),
    )


class _ObjectAttributes(ctypes.Structure):
    _fields_ = (
        ("Length", wintypes.ULONG),
        ("RootDirectory", wintypes.HANDLE),
        ("ObjectName", ctypes.POINTER(_UnicodeString)),
        ("Attributes", wintypes.ULONG),
        ("SecurityDescriptor", ctypes.c_void_p),
        ("SecurityQualityOfService", ctypes.c_void_p),
    )


class _IoStatusBlock(ctypes.Structure):
    _fields_ = (("Status", ctypes.c_void_p), ("Information", ctypes.c_void_p))


class _NameInfoHeader(ctypes.Structure):
    """Shared head of FILE_RENAME_INFORMATION(_EX) and FILE_LINK_INFORMATION."""

    _fields_ = (
        ("Flags", wintypes.ULONG),
        ("RootDirectory", wintypes.HANDLE),
        ("FileNameLength", wintypes.ULONG),
    )


_ntdll.NtCreateFile.argtypes = (
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.ULONG,
    ctypes.POINTER(_ObjectAttributes),
    ctypes.POINTER(_IoStatusBlock),
    ctypes.c_void_p,
    wintypes.ULONG,
    wintypes.ULONG,
    wintypes.ULONG,
    wintypes.ULONG,
    ctypes.c_void_p,
    wintypes.ULONG,
)
_ntdll.NtCreateFile.restype = ctypes.c_ulong
_ntdll.NtSetInformationFile.argtypes = (
    wintypes.HANDLE,
    ctypes.POINTER(_IoStatusBlock),
    ctypes.c_void_p,
    wintypes.ULONG,
    ctypes.c_int,
)
_ntdll.NtSetInformationFile.restype = ctypes.c_ulong
_ntdll.RtlNtStatusToDosError.argtypes = (ctypes.c_ulong,)
_ntdll.RtlNtStatusToDosError.restype = wintypes.ULONG
_kernel32.CreateFileW.argtypes = (
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
)
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def unsupported_reason() -> str | None:
    """The native calls exist on every Windows version Python 3.13 runs on.

    A filesystem without hard links or stable identities still fails closed,
    at the operation that needs them.
    """

    return None


def _raise_status(status: int) -> None:
    code = _STATUS_ERRNO.get(status)
    if code is not None:
        raise OSError(code, os.strerror(code))
    # OSError maps the Win32 code to errno and to the right subclass.
    raise ctypes.WinError(_ntdll.RtlNtStatusToDosError(status))


def _check_name(name: str) -> str:
    """Accept one plain entry name.

    ``:`` would address an alternate data stream, and a separator would walk
    past the anchored directory.
    """

    if not name or name in {".", ".."} or any(char in '\\/:*?"<>|\x00' for char in name):
        raise OSError(errno.EINVAL, os.strerror(errno.EINVAL))
    return name


def _open_handle(name: str, dir_fd: int, access: int, disposition: int, options: int) -> int:
    buffer = ctypes.create_unicode_buffer(_check_name(name))
    size = ctypes.sizeof(buffer) - ctypes.sizeof(ctypes.c_wchar)
    unicode_name = _UnicodeString(size, size, ctypes.addressof(buffer))
    attributes = _ObjectAttributes(
        ctypes.sizeof(_ObjectAttributes),
        msvcrt.get_osfhandle(dir_fd),
        ctypes.pointer(unicode_name),
        _OBJ_CASE_INSENSITIVE,
        None,
        None,
    )
    handle = wintypes.HANDLE()
    status = _ntdll.NtCreateFile(
        ctypes.byref(handle),
        access | _READ_ATTRIBUTES | _SYNCHRONIZE,
        ctypes.byref(attributes),
        ctypes.byref(_IoStatusBlock()),
        None,
        _ATTRIBUTE_NORMAL,
        _SHARE_ALL,
        disposition,
        options | _OPT_SYNC_NONALERT | _OPT_OPEN_REPARSE_POINT,
        None,
        0,
    )
    if status:
        _raise_status(status)
    return handle.value


def _to_fd(handle: int, flags: int = os.O_RDONLY) -> int:
    try:
        return msvcrt.open_osfhandle(handle, flags | os.O_NOINHERIT)
    except OSError:
        _kernel32.CloseHandle(handle)
        raise


def _is_reparse_point(st: os.stat_result) -> bool:
    return bool(st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _refuse_link(fd: int) -> int:
    """Return *fd*, or close it and fail with ELOOP if it is any kind of link."""

    try:
        if _is_reparse_point(os.fstat(fd)):
            raise OSError(errno.ELOOP, os.strerror(errno.ELOOP))
    except BaseException:
        os.close(fd)
        raise
    return fd


def open_root(path: str) -> int:
    handle = _kernel32.CreateFileW(
        path,
        _DIR_ACCESS,
        _SHARE_ALL,
        None,
        _OPEN_EXISTING,
        _FLAG_BACKUP_SEMANTICS | _FLAG_OPEN_REPARSE_POINT,
        None,
    )
    if handle == _INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    fd = _refuse_link(_to_fd(handle))
    if not stat.S_ISDIR(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError(errno.ENOTDIR, os.strerror(errno.ENOTDIR))
    return fd


def open_dir(name: str, *, dir_fd: int) -> int:
    handle = _open_handle(name, dir_fd, _DIR_ACCESS, _FILE_OPEN, _OPT_DIRECTORY)
    return _refuse_link(_to_fd(handle))


def open_file(name: str, flags: int, mode: int = 0o600, *, dir_fd: int) -> int:
    """Open a regular file.  New files inherit the folder's permissions."""

    writing = flags & (os.O_WRONLY | os.O_RDWR)
    access = _WRITE_DATA | _WRITE_ATTRIBUTES if writing else _READ_DATA
    if flags & os.O_RDWR:
        access |= _READ_DATA
    if flags & os.O_CREAT and flags & os.O_EXCL:
        disposition = _FILE_CREATE
    elif flags & os.O_CREAT:
        disposition = _FILE_OVERWRITE_IF if flags & os.O_TRUNC else _FILE_OPEN_IF
    else:
        disposition = _FILE_OVERWRITE if flags & os.O_TRUNC else _FILE_OPEN
    handle = _open_handle(name, dir_fd, access, disposition, _OPT_NON_DIRECTORY)
    return _refuse_link(_to_fd(handle, flags & (os.O_WRONLY | os.O_RDWR)))


def lstat(name: str, *, dir_fd: int) -> os.stat_result:
    """Stat one entry; every reparse point is reported as a symlink.

    Junctions, mount points and links made by WSL all redirect a path, and
    only some of them look like symlinks to ``os.lstat``.
    """

    fd = _to_fd(_open_handle(name, dir_fd, 0, _FILE_OPEN, 0))
    try:
        st = os.fstat(fd)
    finally:
        os.close(fd)
    if not _is_reparse_point(st):
        return st
    return os.stat_result((stat.S_IFLNK | stat.S_IMODE(st.st_mode), *st[1:]))


def mkdir(name: str, *, dir_fd: int) -> None:
    _kernel32.CloseHandle(_open_handle(name, dir_fd, 0, _FILE_CREATE, _OPT_DIRECTORY))


def _set_information(handle: int, info: ctypes.Array, info_class: int) -> int:
    return _ntdll.NtSetInformationFile(
        handle, ctypes.byref(_IoStatusBlock()), info, len(info), info_class
    )


def _name_info(flags: int, dir_fd: int, name: str) -> ctypes.Array:
    encoded = _check_name(name).encode("utf-16-le")
    header = _NameInfoHeader(flags, msvcrt.get_osfhandle(dir_fd), len(encoded))
    # The name starts right after its length, inside the structure's padding.
    offset = _NameInfoHeader.FileNameLength.offset + ctypes.sizeof(wintypes.ULONG)
    raw = bytes(header)[:offset] + encoded
    return ctypes.create_string_buffer(raw, max(len(raw), ctypes.sizeof(header)))


def link(source: str, target: str, *, dir_fd: int) -> None:
    """Create *target* for *source*; fail if *target* already exists."""

    handle = _open_handle(source, dir_fd, _WRITE_ATTRIBUTES, _FILE_OPEN, _OPT_NON_DIRECTORY)
    try:
        status = _set_information(handle, _name_info(0, dir_fd, target), _INFO_LINK)
    finally:
        _kernel32.CloseHandle(handle)
    if status:
        _raise_status(status)


def rename(source: str, target: str, *, dir_fd: int) -> None:
    """Atomically replace *target* with *source*; a read-only target is kept."""

    handle = _open_handle(source, dir_fd, _DELETE, _FILE_OPEN, _OPT_NON_DIRECTORY)
    try:
        info = _name_info(_RENAME_REPLACE | _RENAME_POSIX, dir_fd, target)
        status = _set_information(handle, info, _INFO_RENAME_EX)
        if status in _NO_EX_SUPPORT:
            info = _name_info(_RENAME_REPLACE, dir_fd, target)
            status = _set_information(handle, info, _INFO_RENAME)
    finally:
        _kernel32.CloseHandle(handle)
    if status:
        _raise_status(status)


def unlink(name: str, *, dir_fd: int, ignore_readonly: bool = False) -> None:
    """Remove one entry; a read-only file is kept unless *ignore_readonly*."""

    handle = _open_handle(name, dir_fd, _DELETE, _FILE_OPEN, _OPT_NON_DIRECTORY)
    try:
        flags = _DISPOSITION_DELETE | _DISPOSITION_POSIX
        if ignore_readonly:
            flags |= _DISPOSITION_IGNORE_READONLY
        info = ctypes.create_string_buffer(flags.to_bytes(4, "little"), 4)
        status = _set_information(handle, info, _INFO_DISPOSITION_EX)
        if status in _NO_EX_SUPPORT:
            info = ctypes.create_string_buffer(b"\x01", 1)
            status = _set_information(handle, info, _INFO_DISPOSITION)
    finally:
        _kernel32.CloseHandle(handle)
    if status:
        _raise_status(status)
