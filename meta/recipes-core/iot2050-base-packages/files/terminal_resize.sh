#!/bin/sh
#
# Copyright (c) Siemens AG, 2022-2026
#
# Authors:
#  Chao Zeng <chao.zeng@siemens.com>
#  Baocheng Su <baocheng.su@siemens.com>
#
# SPDX-License-Identifier: MIT

terminal_resize() {
    # Run in a subshell to keep temporary variables and traps out of the login shell.
    (
        old_stty=$(stty -g) || exit 0
        trap 'stty "$old_stty" 2>/dev/null' EXIT INT TERM

        # Disable canonical mode and echo with a 5s read timeout (50 * 0.1s).
        stty -icanon -echo min 0 time 50
        # Save cursor, move to bottom-right, query cursor position (CPR), restore cursor.
        printf '\0337\033[r\033[999;999H\033[6n\0338'

        # Read the terminal reply ("\033[<rows>;<cols>R") one byte at a time until 'R'.
        response=""
        i=0
        while [ "$i" -lt 32 ]; do
            ch=$(dd bs=1 count=1 2>/dev/null)
            [ -n "$ch" ] || break
            response="${response}${ch}"
            case "$ch" in
                R) break ;;
            esac
            i=$((i + 1))
        done

        # Restore terminal settings before parsing or applying the new size.
        stty "$old_stty"
        trap - EXIT INT TERM

        case "$response" in
            *\[*\;*R)
                screen_size="${response##*\[}"
                screen_size="${screen_size%R}"
                rows="${screen_size%%;*}"
                cols="${screen_size##*;}"
                ;;
            *)
                echo "Unable to detect the size of the current terminal emulator." >&2
                exit 0
                ;;
        esac

        # Ensure rows and cols are non-empty positive integers.
        case "$rows:$cols" in
            *[!0-9:]*|:*|*:)
                echo "Unable to change the size of the current terminal emulator." >&2
                exit 0
                ;;
        esac

        if [ "$cols" -gt 0 ] && [ "$rows" -gt 0 ]; then
            stty cols "$cols" rows "$rows"
        else
            echo "Unable to change the size of the current terminal emulator." >&2
            exit 0
        fi
    )
}

# Only resize on the IOT2050 serial console.
case "$(/usr/bin/tty 2>/dev/null)" in
    /dev/ttyS3)
        terminal_resize
        ;;
esac
