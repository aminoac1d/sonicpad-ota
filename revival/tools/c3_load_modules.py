import ctypes
import os
import sys

libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long

# aarch64 init_module(void *module_image, unsigned long len, const char *opts)
for path in sys.argv[1:]:
    try:
        data = open(path, "rb").read()
    except Exception as e:
        print(f"LOAD_READ_FAIL {path}: {e!r}", flush=True)
        continue
    buf = ctypes.create_string_buffer(data)
    ctypes.set_errno(0)
    rc = libc.syscall(105, ctypes.cast(buf, ctypes.c_void_p),
                      ctypes.c_size_t(len(data)), ctypes.c_char_p(b""))
    err = ctypes.get_errno()
    print(f"LOAD {os.path.basename(path)} rc={rc} errno={err}", flush=True)
