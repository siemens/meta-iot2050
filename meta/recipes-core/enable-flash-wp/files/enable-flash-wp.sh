#!/bin/sh
#
# Copyright (c) Siemens AG, 2026
#
# SPDX-License-Identifier: MIT
#
# First-boot routine to enable SPI-NOR flash WPS write protection on IOT2050
# when WPS is not yet enabled: locks the entire flash and unlocks only the
# U-Boot "env" and "env.backup" partitions.

set -eu

WP_SYSFS="/sys/kernel/iot2050_flash_wp"
MODULE_NAME="iot2050_flash_wp"

ENV_OFFSET=""
ENV_SIZE=""
ENV_BK_OFFSET=""
ENV_BK_SIZE=""

log_info() {
    echo "INFO: $*"
}

log_err() {
    echo "ERROR: $*" >&2
}

ensure_wp_sysfs() {
    if [ ! -d "$WP_SYSFS" ]; then
        log_info "Loading kernel module $MODULE_NAME..."
        if ! modprobe "$MODULE_NAME"; then
            log_err "Failed to load kernel module $MODULE_NAME"
            exit 1
        fi
    fi

    if [ ! -d "$WP_SYSFS" ]; then
        log_err "Sysfs interface $WP_SYSFS not available; cannot configure flash WP"
        exit 1
    fi
}

# Locate U-Boot "env" and "env.backup" offsets by accumulating contiguous
# OSPI partition sizes from /proc/mtd.
find_env_partitions() {
    cur_offset=0

    if [ ! -r /proc/mtd ]; then
        log_err "/proc/mtd is not readable; cannot determine U-Boot env partitions"
        exit 1
    fi

    while read -r dev size_hex _erasesize name; do
        case "$dev" in
            mtd*:)
                part_size=$((0x${size_hex}))
                clean_name=$(printf '%s' "$name" | tr -d '"')
                if [ "$clean_name" = "env" ]; then
                    ENV_OFFSET=$cur_offset
                    ENV_SIZE=$part_size
                elif [ "$clean_name" = "env.backup" ]; then
                    ENV_BK_OFFSET=$cur_offset
                    ENV_BK_SIZE=$part_size
                fi
                cur_offset=$((cur_offset + part_size))
                ;;
        esac
    done < /proc/mtd

    if [ -z "$ENV_OFFSET" ] || [ -z "$ENV_BK_OFFSET" ] ||
       [ "$ENV_SIZE" -le 0 ] || [ "$ENV_BK_SIZE" -le 0 ]; then
        log_err "Failed to locate valid \"env\" and \"env.backup\" partitions in /proc/mtd"
        exit 1
    fi
}

enable_wps_protection() {
    env_off_hex=$(printf '0x%x' "$ENV_OFFSET")
    env_size_hex=$(printf '0x%x' "$ENV_SIZE")
    env_bk_off_hex=$(printf '0x%x' "$ENV_BK_OFFSET")
    env_bk_size_hex=$(printf '0x%x' "$ENV_BK_SIZE")

    log_info "WPS is disabled; enabling WPS=1, locking full flash, and unlocking env [$env_off_hex+$env_size_hex] and env.backup [$env_bk_off_hex+$env_bk_size_hex]"

    # Enable WPS=1 (SR3 bit 2, non-volatile) and lock the entire flash
    if ! echo 1 > "$WP_SYSFS/wps"; then
        log_err "Failed to enable WPS=1"
        exit 1
    fi
    if ! echo 1 > "$WP_SYSFS/global_lock"; then
        log_err "Failed to execute global_lock"
        exit 1
    fi

    # Unlock only U-Boot env and env.backup so environment updates keep working
    if ! echo "$env_off_hex $env_size_hex" > "$WP_SYSFS/block_unlock"; then
        log_err "Failed to unlock env [$env_off_hex+$env_size_hex]"
        exit 1
    fi
    if ! echo "$env_bk_off_hex $env_bk_size_hex" > "$WP_SYSFS/block_unlock"; then
        log_err "Failed to unlock env.backup [$env_bk_off_hex+$env_bk_size_hex]"
        exit 1
    fi

    wps_after=$(cat "$WP_SYSFS/wps")
    locked_after=$(tr '\n' ',' < "$WP_SYSFS/block_locked" | sed 's/,$//')
    log_info "Flash WPS enabled: WPS=$wps_after locked_ranges=[$locked_after]"
}

main() {
    ensure_wp_sysfs

    wps=$(cat "$WP_SYSFS/wps")
    log_info "Current flash state: WPS=$wps"

    if [ "$wps" = "1" ]; then
        log_info "Flash WPS is already enabled (WPS=1); keeping existing configuration"
        exit 0
    fi

    find_env_partitions
    enable_wps_protection
}

main "$@"
