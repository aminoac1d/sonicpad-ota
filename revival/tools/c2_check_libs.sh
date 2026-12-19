#!/bin/bash
echo "== libsodium in device rootfs =="; find /root/sp_rootfs -name "libsodium*" 2>/dev/null | head -20
echo "== python standalone libs =="; find /root/c2/python -maxdepth 3 -name "libs*" -o -name "libssl*" -o -name "libcrypto*" -o -name "libsqlite*" -o -name "libffi*" 2>/dev/null | head -30
echo "== stream/preprocess sdists meta =="; cd /root/c2/dl; curl -fsSL -o stream.tar.gz "https://files.pythonhosted.org/packages/source/s/streaming-form-data/streaming_form_data-2.1.0.tar.gz" 2>/dev/null || true; ls -l stream.tar.gz 2>/dev/null