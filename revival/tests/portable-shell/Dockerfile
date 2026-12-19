FROM sp-qt515:latest

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends \
    nginx xvfb x11-apps imagemagick chromium python3 python3-aiohttp python3-websockets \
    curl socat procps libqt5webchannel5-dev \
    libgl1-mesa-dri libglx-mesa0 libegl-mesa0 libgles2 fonts-dejavu-core \
    >/dev/null 2>&1 && rm -rf /var/lib/apt/lists/*

WORKDIR /work
