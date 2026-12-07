#
# Copyright (c) Siemens AG, 2023
#
# Authors:
#  Su Baocheng <baocheng.su@siemens.com>
#
# This file is subject to the terms and conditions of the MIT License.  See
# COPYING.MIT file in the top-level directory.
#

# debug tools
IOT2050_DEBIAN_DEBUG_PACKAGES = " \
    busybox \
    bash-completion \
    less \
    vim \
    psmisc \
    bsdmainutils \
    nano \
    ifupdown \
    iputils-ping \
    ssh \
    pciutils \
    usbutils \
    ethtool \
    rt-tests \
    stress-ng \
    build-essential \
    python3 \
    python-is-python3 \
    gawk \
    curl \
    wget \
    ca-certificates \
    resolvconf \
    python3-newt \
    gdb \
    gdbserver \
    gpiod \
    network-manager \
    modemmanager \
    ppp \
    isc-dhcp-client \
    cmake \
    autoconf \
    autotools-dev \
    default-jdk \
    nodejs \
    npm \
    teamd \
    rsyslog \
    net-tools \
    i2c-tools \
    sudo \
    usb-modeswitch \
    systemd-timesyncd \
    efitools \
    mmc-utils \
    dmidecode \
    mokutil \
    util-linux-extra \
    auditd \
    audispd-plugins \
    "

# wifi support
IOT2050_DEBIAN_WIFI_PACKAGES = " \
    iw \
    wpasupplicant \
    firmware-ath9k-htc \
    firmware-atheros \
    firmware-brcm80211 \
    firmware-iwlwifi \
    firmware-libertas \
    firmware-ralink \
    firmware-realtek \
    firmware-ti-connectivity \
    "

# bluetooth support
IOT2050_DEBIAN_BT_PACKAGES = " \
    bluez \
    pulseaudio-module-bluetooth \
    "

# alsa support
IOT2050_DEBIAN_ALSA_PACKAGES = " \
    alsa-utils \
    alsa-tools \
    "

# multiarch support
IOT2050_DEBIAN_MULTIARCH_PACKAGES = " \
    libc6:armhf \
    libstdc++6:armhf \
    "

# docker support
IOT2050_DEBIAN_DOCKER_PACKAGES = " \
    docker.io \
    docker-compose \
    "

IOT2050_DEBIAN_COCKPIT_PACKAGES = " \
    cockpit \
    cockpit-system \
    cockpit-networkmanager \
    pkexec \
    "

# industrial control / PLC communication support
IOT2050_DEBIAN_INDUSTRIAL_PACKAGES = " \
    libsnap7-1 \
    libsnap7-dev \
    libopen62541-1.4 \
    libopen62541-1.4-dev \
    libopen62541-1.4-tools \
    libmodbus5 \
    libmodbus-dev \
    python3-pymodbus \
    python3-serial \
    mbpoll \
    mosquitto \
    mosquitto-clients \
    libmosquitto1 \
    libmosquitto-dev \
    libmosquittopp1 \
    libmosquittopp-dev \
    libpaho-mqtt1.3 \
    libpaho-mqtt-dev \
    libpaho-mqttpp3-1 \
    libpaho-mqttpp-dev \
    python3-paho-mqtt \
    python3-asyncio-mqtt \
    "

# vpn client support
IOT2050_DEBIAN_VPN_PACKAGES = " \
    openvpn \
    network-manager-openvpn \
    "
