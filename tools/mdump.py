# -*- coding: utf-8 -*-
# mdump.py — разбор минидампа Windows без отладчика: исключение, модули,
# регистры упавшего потока и «стек» по адресам возврата в модулях.
# Только чтение файла; ничего из дампа не исполняет.
# usage: python -I mdump.py <файл.dmp> [--all-threads]
import struct, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def main(path, all_threads=False):
    d = open(path, "rb").read()
    sig, ver, nstreams, dir_rva = struct.unpack_from("<4sIII", d, 0)
    if sig != b"MDMP":
        print("не минидамп:", sig); return 2
    streams = {}
    for i in range(nstreams):
        st, size, rva = struct.unpack_from("<III", d, dir_rva + 12 * i)
        streams[st] = (size, rva)

    def modname(rva):
        n = struct.unpack_from("<I", d, rva)[0]
        return d[rva + 4:rva + 4 + n].decode("utf-16-le", "replace")

    mods = []
    if 4 in streams:
        _, rva = streams[4]
        n = struct.unpack_from("<I", d, rva)[0]
        p = rva + 4
        for _ in range(n):
            base, size, _cks, _ts, name_rva = struct.unpack_from("<QIIII", d, p)
            mods.append((base, size, modname(name_rva)))
            p += 108
    def where(addr):
        for base, size, name in mods:
            if base <= addr < base + size:
                return "%s+0x%x" % (name.rsplit("\\", 1)[-1], addr - base)
        return None

    # память
    ranges = []
    if 9 in streams:
        _, rva = streams[9]
        n, base_rva = struct.unpack_from("<QQ", d, rva)
        p, cur = rva + 16, base_rva
        for _ in range(n):
            start, size = struct.unpack_from("<QQ", d, p)
            ranges.append((start, d[cur:cur + size]))
            cur += size; p += 16
    elif 5 in streams:
        _, rva = streams[5]
        n = struct.unpack_from("<I", d, rva)[0]
        for i in range(n):
            start, size, r = struct.unpack_from("<QII", d, rva + 4 + 16 * i)
            ranges.append((start, d[r:r + size]))
    def mem(addr, size=None):
        """байты по адресу до конца содержащего его диапазона (или size)"""
        for start, buf in ranges:
            if start <= addr < start + len(buf):
                n = len(buf) - (addr - start) if size is None else min(size, len(buf) - (addr - start))
                return buf[addr - start:addr - start + n]
        return None

    def near(addr):
        below = sorted((b for b, _s, _n in mods if b <= addr), reverse=True)[:3]
        above = sorted((b for b, _s, _n in mods if b > addr))[:2]
        print("  рядом с 0x%x:" % addr)
        for b in below:
            sz = next(s for bb, s, _n in mods if bb == b)
            print("    ниже: %-28s база 0x%x размер 0x%x (адрес на 0x%x за концом)" % (
                next(n for bb, _s, n in mods if bb == b).rsplit("\\", 1)[-1], b, sz, addr - (b + sz)))
        for b in above:
            print("    выше: %-28s база 0x%x" % (next(n for bb, _s, n in mods if bb == b).rsplit("\\", 1)[-1], b))

    threads = {}
    if 3 in streams:
        _, rva = streams[3]
        n = struct.unpack_from("<I", d, rva)[0]
        for i in range(n):
            tid, _s, _pc, _pr, _teb, stack_start, _dsz, _srva, ctx_size, ctx_rva = struct.unpack_from("<IIIIQQIIII", d, rva + 4 + 48 * i)
            threads[tid] = (ctx_rva, ctx_size, stack_start)
    print("потоков: %d, модулей: %d" % (len(threads), len(mods)))

    def describe_thread(tid, ctx_rva):
        regs = {}
        names = ["Rax", "Rcx", "Rdx", "Rbx", "Rsp", "Rbp", "Rsi", "Rdi",
                 "R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15", "Rip"]
        for i, nm in enumerate(names):
            regs[nm] = struct.unpack_from("<Q", d, ctx_rva + 0x78 + 8 * i)[0]
        rip = regs["Rip"]
        print("  поток %d: RIP=%s  RSP=0x%x  RBP=0x%x" % (tid, where(rip) or hex(rip), regs["Rsp"], regs["Rbp"]))
        print("    " + "  ".join("%s=%x" % (k, regs[k]) for k in names if k not in ("Rsp", "Rbp", "Rip")))
        rsp = regs["Rsp"]
        st = mem(rsp)
        if not st:
            print("    (стек потока в дампе нет)"); return
        print("    стек доступен: %d байт от RSP" % len(st))
        seen, out = set(), []
        for off in range(0, len(st) - 7, 8):
            v = struct.unpack_from("<Q", st, off)[0]
            w = where(v)
            if w and v not in seen:
                seen.add(v); out.append("+0x%04x %s" % (off, w))
        print("    адреса в стеке (снизу вверх, возможны лишние):")
        for line in out[:60]:
            print("      " + line)

    if 6 in streams:
        _, rva = streams[6]
        tid = struct.unpack_from("<I", d, rva)[0]
        code, flags, _rec, addr, nparams = struct.unpack_from("<IIQQI", d, rva + 8)
        params = struct.unpack_from("<15Q", d, rva + 8 + 32)
        ctx_size, ctx_rva = struct.unpack_from("<II", d, rva + 8 + 152)
        codes = {0xC0000005: "ACCESS VIOLATION", 0x80000003: "BREAKPOINT (assert/abort)",
                 0xC00000FD: "STACK OVERFLOW", 0xC000001D: "ILLEGAL INSTRUCTION",
                 0xC0000094: "DIVIDE BY ZERO", 0x80000004: "SINGLE STEP",
                 0xC0000409: "STACK BUFFER OVERRUN / fast-fail (abort)", 0xC000041D: "UNHANDLED EXCEPTION IN CALLBACK"}
        print("ИСКЛЮЧЕНИЕ: 0x%08X %s  по адресу %s, поток %d, параметров %d" % (
            code, codes.get(code, ""), where(addr) or hex(addr), tid, nparams))
        near(addr)
        if code == 0xC0000005 and nparams >= 2:
            kind = {0: "чтение", 1: "запись", 8: "исполнение (DEP)"}.get(params[0], params[0])
            print("  нарушение при %s адреса 0x%x" % (kind, params[1]))
        print("--- упавший поток ---")
        describe_thread(tid, ctx_rva)
        if all_threads:
            for t, (cr, cs, _ss) in threads.items():
                if t != tid:
                    print("--- поток %d ---" % t); describe_thread(t, cr)
    else:
        print("потока исключений в дампе нет")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1], "--all-threads" in sys.argv))
