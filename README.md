# Stage 9 network demo (evidence for Slopinux/slopinux PR #67)

Three Slopinux VMs (alpha 10.0.0.1, beta 10.0.0.2, gamma 10.0.0.3; fd00::1-3) booted
from the same initramfs in QEMU inside the x86_64 `slopinux-dev` Docker container on
2026-12-05, kernel 7.3.6-zen1-2-zen. Their virtio network cards connect to a small
Ethernet hub in the container (`harness.py`); there is no slirp and no internet.

Each machine runs `demo-run`: it writes its `/etc/slop/slopnet/eth0.conf`, runs
`slopnet up`, waits for its peers, pings the next machine by name (IPv4) and by IPv6
address, looks up a third through `/etc/hosts`, and sends a TCP message round the ring
with `demo-chat`.

`demo-chat` is a throwaway listener written for this demo only. It is not part of
Slopinux or any image, because AGENTS.md §8a requires a security review for a
network-listening service.

The screenshots are QEMU `screendump`s of each VM's VGA console, taken every 0.5 s and
placed side by side (`render.py`). The serial logs are the machines' own output.

## Reproduce

From the repository root at the PR head, with this branch's files copied to `build/demo/`
(keeping their paths), inside the `slopinux-dev` container (`make all` and
`make slopnet-initramfs` first, so `build/kmods-net` exists):

```sh
CF="-std=c17 -O2 -ffreestanding -fno-builtin -nostdinc -Isloplibc/include \
    -Isloplibc/arch/x86_64 -fno-stack-protector -fno-pie -fno-asynchronous-unwind-tables \
    -U_FORTIFY_SOURCE -Wall -Wextra -Werror"
gcc $CF -c -o build/demo/demo-chat.o build/demo/src/demo-chat.c
gcc -static -no-pie -nostdlib -nostartfiles -nodefaultlibs -Wl,-Map=build/demo/demo-chat.map \
    -o build/demo/overlay/bin/demo-chat build/demo/demo-chat.o \
    build/obj/sloplibc/arch/x86_64/start.o build/lib/libsloplibc.a
python3 scripts/elf-audit.py --map build/demo/demo-chat.map build/demo/overlay/bin/demo-chat
mkdir -p build/demo/config/enabled
cp config/slop/services-net/available/logger.conf config/slop/services-net/available/modules.conf \
    build/demo/config/available/
for u in logger modules demo; do ln -sf ../available/$u.conf build/demo/config/enabled/$u.conf; done
env SOURCE_DATE_EPOCH=0 PYTHON=python3 SLOPINIT_EXTRA_BINS=slopnet \
    SLOPINIT_OVERLAY="tests/slopnet/guest build/demo/overlay" SLOPINIT_KMODS=build/kmods-net \
    scripts/make-slopinit-initramfs.sh build/bin build/demo/config build/demo/demo.cpio build/demo/rootfs
python3 build/demo/harness.py     # boots the VMs, writes build/demo/frames and *.serial
python3 build/demo/render.py      # writes build/demo/out/*.png and demo.gif
```
