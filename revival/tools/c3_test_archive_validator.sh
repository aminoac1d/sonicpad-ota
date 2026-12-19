#!/bin/bash
set -u
. "/mnt/h/Ai projects/SonicPad/tools/c3_physical_lib.sh"
if c3_validate_archive /root/c2/c3-runtime-bundle.tar.gz; then echo "actual_bundle_archive_valid=yes"; else echo "actual_bundle_archive_valid=no"; fi