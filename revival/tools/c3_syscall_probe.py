import ctypes
import os
import platform

libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long
ENOSYS = 38

def syscall(number, *args):
    ctypes.set_errno(0)
    rc = libc.syscall(number, *args)
    return rc, ctypes.get_errno()

print("uname", platform.uname())
print("python", platform.python_version())
print()

# Newer Linux ABIs that are absent from 4.9; each call deliberately passes
# NULL/invalid operands so successful kernels cannot create useful state.
new_calls = [
    ("statx", 291, (-100, None, 0, 0, None)),
    ("rseq", 293, (None, 0, 0, 0)),
    ("io_uring_setup", 425, (0, None)),
    ("memfd_create", 279, (None, 0)),
    ("pidfd_open", 434, (1, 0)),
    ("clone3", 435, (None, 0)),
    ("openat2", 437, (-100, None, None, 0)),
    ("epoll_pwait2", 441, (-1, None, 0, None, 0)),
    ("futex_waitv", 449, (None, 0, 0, None, 0)),
]
for name, nr, args in new_calls:
    rc, err = syscall(nr, *args)
    extra = ""
    if name == "pidfd_open" and rc >= 0:
        os.close(rc)
        extra = " (closed returned fd)"
    print(f"{name:16s} syscall={nr} rc={rc} errno={err} ENOSYS={err == ENOSYS}{extra}")

print()
# Existing primitives that the runtime depends on.
old_calls = [
    ("epoll_create1", 20, (0,)),
    ("eventfd2", 19, (0, 0)),
    ("timerfd_create", 85, (1, 2048)),  # CLOCK_MONOTONIC, TFD_NONBLOCK
]
for name, nr, args in old_calls:
    rc, err = syscall(nr, *args)
    print(f"{name:16s} syscall={nr} rc={rc} errno={err}")
    if rc >= 0:
        os.close(rc)

buf = ctypes.create_string_buffer(16)
# GRND_NONBLOCK keeps this diagnostic from hanging if the offline VM has no
# seeded CRNG (the real target has hardware entropy and normal randomness).
rc, err = syscall(278, ctypes.c_void_p(ctypes.addressof(buf)), ctypes.c_size_t(16), 1)
print(f"{'getrandom':16s} syscall=278 rc={rc} errno={err}")

sock_rc, sock_err = syscall(198, 1, 1, 0)  # AF_UNIX, SOCK_STREAM
print(f"{'socket(AF_UNIX)':16s} syscall=198 rc={sock_rc} errno={sock_err}")
if sock_rc >= 0:
    os.close(sock_rc)

# futex as used by CPython/threads: FUTEX_WAKE with no waiters.
rc, err = syscall(98, None, 0, 1, None, None, 0)
print(f"{'futex':16s} syscall=98 rc={rc} errno={err}")
