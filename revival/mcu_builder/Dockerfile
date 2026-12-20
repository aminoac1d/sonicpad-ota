FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends \
      python3 libpython3-stdlib make tar cpp g++ \
      gcc-arm-none-eabi binutils-arm-none-eabi libnewlib-arm-none-eabi \
      gcc-avr binutils-avr avr-libc \
    >/dev/null 2>&1 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/sonicpad-mcu-builder
COPY mcu_builder /opt/sonicpad-mcu-builder/mcu_builder
ENV PYTHONPATH=/opt/sonicpad-mcu-builder
ENV MCU_BUILDER_SOURCE_ARCHIVE=/opt/sonicpad-mcu-builder/mcu_builder/sources/klipper-v0.14.0.tar.gz
ENV MCU_BUILDER_SOURCE_SHA256=ab4d61a91d81803d06921c4168769cc1673dad0a5aa7345e447e1063932b1d03
ENV MCU_BUILDER_WORKSPACE_ROOT=/mnt/UDISK/sonicpad-runtime/mcu-build/workspaces
ENV MCU_BUILDER_OUTPUT_ROOT=/mnt/UDISK/.crealityprint/klipper_out
ENV MCU_BUILDER_LOGS_ROOT=/mnt/UDISK/sonicpad-runtime/mcu-build/logs
ENV MCU_BUILDER_EXPORT_ROOT=/mnt/exUDISK
ENV MCU_BUILDER_JOBS=6
ENV MCU_BUILDER_MIN_FREE_BYTES=268435456
EXPOSE 8070
CMD ["python3", "-m", "mcu_builder.service", "--host", "0.0.0.0", "--port", "8070"]
