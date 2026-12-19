set -u
R=/root/sp_rootfs
export LD_LIBRARY_PATH=$R/usr/lib
export QT_QPA_PLATFORM=eglfs
export QT_QPA_EGLFS_INTEGRATION=none
export QT_PLUGIN_PATH=$R/usr/lib/qt5/plugins
echo "=== qemu + vendor glibc 2.23, eglfs ==="
timeout 40 qemu-aarch64 -L $R $R/usr/bin/qt-browser --no-sandbox 2>&1 | head -25
echo "rc=$?"
echo "=== vendor glibc, offscreen (expected: plugin missing message) ==="
QT_QPA_PLATFORM=offscreen timeout 40 qemu-aarch64 -L $R $R/usr/bin/qt-browser --no-sandbox 2>&1 | head -10
echo "rc=$?"