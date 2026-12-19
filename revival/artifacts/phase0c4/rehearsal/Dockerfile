FROM sp-runtime:c3
COPY bin/busybox /opt/c3-busybox/busybox
COPY scripts/ /opt/rehearsal/scripts/
COPY stock_moonraker.py stock_klippy.py stock_klipper_mcu.py port_holder.py driver.py /opt/rehearsal/
RUN chmod 755 /opt/c3-busybox/busybox \
 && touch /opt/rehearsal/runtime.tar.gz /opt/fake_meminfo
ENTRYPOINT ["/opt/runtime/python/bin/python3.12", "/opt/rehearsal/driver.py"]
