#!/usr/bin/env python3
"""Three-machine network demo harness (throwaway; runs inside the Docker container).

Starts an Ethernet hub on a Unix socket, boots three QEMU VMs whose virtio cards
connect to it (QEMU `-netdev stream`), takes a VGA screendump of each VM every
INTERVAL seconds over QMP, and stops once every machine printed DEMO-DONE (or on
timeout). Frames go to build/demo/frames/NAME-NNNN.ppm, serial logs to
build/demo/NAME.serial.
"""

import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time

ROOT = os.getcwd()
DEMO = os.path.join(ROOT, "build", "demo")
FRAMES = os.path.join(DEMO, "frames")
RUN = "/tmp/demo"
KERNEL = os.environ.get("KERNEL", "/usr/lib/modules/7.3.6-zen1-2-zen/vmlinuz")
INTERVAL = 0.5
TIMEOUT = 420
MACHINES = [("alpha", 1), ("beta", 2), ("gamma", 3)]


def hub(path):
    """A dumb Ethernet hub: every frame from one port goes to all other ports."""
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(8)
    ports = []
    lock = threading.Lock()
    stats = {"frames": 0}

    def read_exact(conn, n):
        buf = b""
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                return None
            buf += chunk
        return buf

    def port(conn):
        while True:
            head = read_exact(conn, 4)
            if head is None:
                break
            (length,) = struct.unpack(">I", head)
            data = read_exact(conn, length)
            if data is None:
                break
            with lock:
                stats["frames"] += 1
                for other in ports:
                    if other is not conn:
                        try:
                            other.sendall(head + data)
                        except OSError:
                            pass

    def accept():
        while True:
            conn, _ = srv.accept()
            with lock:
                ports.append(conn)
            threading.Thread(target=port, args=(conn,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    return stats


class Qmp:
    def __init__(self, path):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        for _ in range(100):
            try:
                self.sock.connect(path)
                break
            except OSError:
                time.sleep(0.1)
        self.file = self.sock.makefile("rwb")
        self.file.readline()  # greeting
        self.cmd("qmp_capabilities")

    def cmd(self, name, **args):
        msg = {"execute": name}
        if args:
            msg["arguments"] = args
        self.file.write(json.dumps(msg).encode() + b"\n")
        self.file.flush()
        while True:
            line = self.file.readline()
            if not line:
                return None
            reply = json.loads(line)
            if "return" in reply or "error" in reply:
                return reply


def main():
    os.makedirs(RUN, exist_ok=True)
    os.makedirs(FRAMES, exist_ok=True)
    for name in os.listdir(FRAMES):
        os.unlink(os.path.join(FRAMES, name))
    hub_path = os.path.join(RUN, "hub.sock")
    if os.path.exists(hub_path):
        os.unlink(hub_path)
    stats = hub(hub_path)

    procs = {}
    for name, n in MACHINES:
        qmp_path = os.path.join(RUN, name + ".qmp")
        if os.path.exists(qmp_path):
            os.unlink(qmp_path)
        serial = os.path.join(DEMO, name + ".serial")
        args = [
            "qemu-system-x86_64", "-m", "256", "-smp", "1", "-no-reboot",
            "-kernel", KERNEL, "-initrd", os.path.join(DEMO, "demo.cpio"),
            "-append", "console=ttyS0 console=tty0 quiet loglevel=1 panic=1 "
                       "demo.name=%s demo.ip=%d" % (name, n),
            "-display", "none", "-vga", "std",
            "-serial", "file:" + serial,
            "-qmp", "unix:%s,server=on,wait=off" % qmp_path,
            "-netdev", "stream,id=n0,server=off,addr.type=unix,addr.path=" + hub_path,
            "-device", "virtio-net-pci,netdev=n0,mac=52:54:00:00:00:0%d" % n,
        ]
        procs[name] = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                       stderr=open(os.path.join(DEMO, name + ".qemu.err"), "w"))
        time.sleep(0.3)

    qmps = {name: Qmp(os.path.join(RUN, name + ".qmp")) for name, _ in MACHINES}
    start = time.time()
    frame = 0
    done_at = None
    while True:
        tick = time.time()
        for name, _ in MACHINES:
            path = os.path.join(FRAMES, "%s-%04d.ppm" % (name, frame))
            qmps[name].cmd("screendump", filename=path)
        frame += 1
        finished = []
        for name, _ in MACHINES:
            try:
                with open(os.path.join(DEMO, name + ".serial"), "rb") as f:
                    text = f.read()
            except OSError:
                text = b""
            finished.append(b"DEMO-DONE" in text or b"DEMO-FAIL" in text)
        if all(finished) and done_at is None:
            done_at = time.time()
        if done_at is not None and time.time() - done_at > 4:
            break
        if time.time() - start > TIMEOUT:
            print("demo: timeout", file=sys.stderr)
            break
        time.sleep(max(0.0, INTERVAL - (time.time() - tick)))

    for name, _ in MACHINES:
        qmps[name].cmd("quit")
    for p in procs.values():
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
    print("demo: %d frames per machine over %.1f s; hub forwarded %d Ethernet frames"
          % (frame, time.time() - start, stats["frames"]))
    for name, _ in MACHINES:
        with open(os.path.join(DEMO, name + ".serial"), "rb") as f:
            text = f.read().decode(errors="replace")
        print("demo: %s %s" % (name, "DONE" if "DEMO-DONE" in text else "NOT DONE"))


if __name__ == "__main__":
    main()
