# check_ipxe_menu

A Nagios/Icinga plugin for [iPXE](https://ipxe.org/) boot menus served over HTTP,
written in Python 3 with the standard library only.

A menu that loads fine can still be broken: someone bumps the version in the
menu but the new kernel is not there yet, or an image is deleted below a menu
that still names it. The first sign is a machine that fails to boot, usually
when you need it. `check_ipxe_menu` fetches the menu, finds every kernel,
initrd, boot loader and disk image it names, and checks with HTTP `HEAD`
requests that each one exists and is not empty.

```sh
check_ipxe_menu -u http://boot.example.com/boot.ipxe
check_ipxe_menu -u http://boot.example.com/boot.ipxe -v
check_ipxe_menu -u https://boot.example.com/boot.ipxe --follow -D next-server=boot.example.com
```

```
IPXE MENU OK - menu with 3 entries and all 9 boot files there (1.4 GiB) | menu_time=0.004s;;;0 files=9;;;0 size=1503238553B;;;0 entries=3;;;0
IPXE MENU CRITICAL - 1 of 9 boot files missing: http://boot.example.com/grml/grml.squashfs: HTTP 404 | ...
```

## What it understands

The check reads the script the way iPXE does, as far as it matters for finding
files:

- `set name value` and `${name}` (also `${name:type}`), in the order of the
  script.
- `kernel`, `initrd`, `module`, `imgfetch`, `chain`, `chainload`, `sanboot` and
  `sanhook`: the first argument is the file. Options such as `--name boot.wim`
  and `--timeout 5` are skipped, and so are the words after the file, as in
  `initrd -n BCD http://…/BCD BCD`, where the last word is a name for wimboot.
- Relative names (`kernel vmlinuz`) resolve against the URL of the script, as
  in iPXE.
- URLs on a kernel command line are checked too, for example
  `fetch=http://…/grml.squashfs` for GRML.
- Several commands on one line, joined with `&&` or `||`.
- `item` lines count as menu entries (`--gap` separators do not).

A boot menu for GRML, memtest and Windows 11 (wimboot) looks like this, and all
of its files are checked:

```
#!ipxe
set base http://boot.example.com
menu Boot menu
item grml GRML live system
item memtest Memtest86+
item win Windows 11 Setup
choose target && goto ${target}

:grml
kernel ${base}/grml/vmlinuz boot=live fetch=${base}/grml/grml.squashfs
initrd ${base}/grml/initrd.img
boot

:memtest
chain ${base}/memtest/memtest64.efi

:win
kernel ${base}/win/wimboot
initrd -n BCD       ${base}/win/BCD       BCD
initrd -n boot.sdi  ${base}/win/boot.sdi  boot.sdi
initrd -n boot.wim  ${base}/win/boot.wim  boot.wim
boot
```

What it does **not** check: `tftp:`, `iscsi:` and other non-HTTP locations are
skipped. `imgexec`, `imgload` and `boot` are ignored because they also take the
name of an image that is already loaded. Files that a script only builds at run
time, with variables iPXE sets itself such as `${platform}` or `${next-server}`,
cannot be known: give them with `-D name=value`, or the check ends WARNING and
names them. If a variable is set in several branches, the last `set` in the
script wins.

## Options

| Option | Meaning |
|---|---|
| `-u`, `--url` | URL of the iPXE script (required) |
| `-t`, `--timeout` | Timeout of each request in seconds (default: 10) |
| `-k`, `--insecure` | Do not verify the TLS certificate |
| `-D NAME=VALUE` | Value of an iPXE variable the script does not set itself; can be repeated |
| `--follow` | Also read the `.ipxe` scripts the menu chains to, up to three levels |
| `--dir-file FILE` | For every URL ending in `/` on a kernel command line, also check this file below it; can be repeated |
| `--also URL` | Check this file too, relative to the menu or absolute; can be repeated |
| `-v`, `--verbose` | List the menu entries in the output |
| `-V` | Show the version |
| `-h` | Show the help |

`--dir-file` is for boot parameters that name a directory instead of a file.
SystemRescue, for example, gets `archiso_http_srv=http://…/sysresccd/`, and the
files it loads from there are

```sh
check_ipxe_menu -u http://boot.example.com/boot.ipxe \
    --dir-file x86_64/airootfs.sfs --dir-file x86_64/airootfs.sha512
```

Some web servers refuse `HEAD`. The plugin then asks for the first byte of the
file with a ranged `GET`, and reads the size from the answer.

| State | When |
|---|---|
| OK | The menu is an iPXE script and every file it names is there and not empty |
| WARNING | All checked files are there, but some names contain variables that are not defined |
| CRITICAL | The menu cannot be fetched, is not an iPXE script (`#!ipxe`), or names no files; or a file is missing (any HTTP error, no answer) or has size 0 |
| UNKNOWN | Invalid command line |

The performance data are the time to fetch the menu, the number of files, their
total size and the number of menu entries.

## Bash completion

`completions/check_ipxe_menu` completes the options, also when the plugin is
called by its full path. Copy it to bash-completion's directory:

```sh
install -D -m 0644 completions/check_ipxe_menu /usr/share/bash-completion/completions/check_ipxe_menu
```

## Tests

```sh
python3 -m unittest -v
```

The tests start a small HTTP server on localhost, so no iPXE server is needed.

## License

GPL-2.0-or-later, see [LICENSE](LICENSE).
