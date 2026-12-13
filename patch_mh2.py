#!/usr/bin/env python3
"""
Standalone MIPS R5900 assembler & patcher for MH2 Controls-Only mod.
Assembles the controls-only subset of MH2Plus and patches SLPM_662.80
and DATA.BIN (sub_main.ovl & game.ovl inside unnamed_1.bin) on top of
Monster Hunter 2 (SLPM_662.80).
"""

import os
import re
import shutil
import struct
import sys

REGS = {
    'zero': 0, '$0': 0, 'r0': 0,
    'at': 1, '$1': 1, 'r1': 1,
    'v0': 2, 'v1': 3,
    'a0': 4, 'a1': 5, 'a2': 6, 'a3': 7,
    't0': 8, 't1': 9, 't2': 10, 't3': 11, 't4': 12, 't5': 13, 't6': 14, 't7': 15,
    's0': 16, 's1': 17, 's2': 18, 's3': 19, 's4': 20, 's5': 21, 's6': 22, 's7': 23,
    't8': 24, 't9': 25,
    'k0': 26, 'k1': 27,
    'gp': 28, 'sp': 29, 'fp': 30, 's8': 30, 'ra': 31,
}

def strip_comments(text):
    out = []
    in_block = False
    for line in text.splitlines():
        if in_block:
            if '*/' in line:
                in_block = False
                line = line.split('*/', 1)[1]
            else:
                out.append('')
                continue
        while '/*' in line:
            before, after = line.split('/*', 1)
            if '*/' in after:
                line = before + after.split('*/', 1)[1]
            else:
                in_block = True
                line = before
                break
        line = line.split(';', 1)[0].strip()
        out.append(line)
    return out

def parse_reg(tok):
    t = tok.strip().lower()
    if t.startswith('$') and t[1:] in REGS:
        return REGS[t[1:]]
    if t in REGS:
        return REGS[t]
    raise ValueError(f"Unknown register: {tok}")

def eval_expr(expr, equs, labels, local_labels, scope_id, pc=0):
    expr = expr.strip()
    if expr == '.':
        return pc
    # Handle .+(offset)
    m = re.match(r'^\.\s*\+\s*\((.+)\)$', expr)
    if m:
        return pc + eval_expr(m.group(1), equs, labels, local_labels, scope_id, pc)
    # Check local label
    if expr.startswith('@@'):
        key = (scope_id, expr.lower())
        if key not in local_labels:
            raise KeyError(f"Undefined local label {expr} in scope {scope_id}")
        return local_labels[key]
    # Check equ / global label
    low = expr.lower()
    if low in equs:
        return equs[low]
    if low in labels:
        return labels[low]
    # Numeric literal
    return int(expr, 0)

def parse_mem_op(op, equs, labels, local_labels, scope_id, pc):
    m = re.match(r'^(.*)\(([^)]+)\)$', op.strip())
    if not m:
        raise ValueError(f"Invalid memory operand: {op}")
    off_str = m.group(1).strip()
    base = parse_reg(m.group(2))
    off = 0 if off_str == '' else eval_expr(off_str, equs, labels, local_labels, scope_id, pc)
    return off, base

def encode_r(rs, rt, rd, shamt, funct):
    return ((rs & 0x1F) << 21) | ((rt & 0x1F) << 16) | ((rd & 0x1F) << 11) | ((shamt & 0x1F) << 6) | (funct & 0x3F)

def encode_i(op, rs, rt, imm):
    return ((op & 0x3F) << 26) | ((rs & 0x1F) << 21) | ((rt & 0x1F) << 16) | (imm & 0xFFFF)

def encode_j(op, target):
    return ((op & 0x3F) << 26) | ((target >> 2) & 0x03FFFFFF)

def assemble_files(base_dir, file_list):
    equs = {}
    labels = {}
    local_labels = {}

    # Pass 0: collect equs & global .definelabel from addresses.asm / defines.asm and all files
    parsed_files = []
    for rel in file_list:
        path = os.path.join(base_dir, rel)
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            lines = strip_comments(f.read())
        parsed_files.append((rel, lines))

    # Pre-scan equs and static .definelabel
    for rel, lines in parsed_files:
        for line in lines:
            if not line:
                continue
            m = re.match(r'^(\w+)\s+equ\s+(.+)$', line, re.I)
            if m:
                equs[m.group(1).lower()] = int(m.group(2).strip(), 0)
                continue
            m = re.match(r'^\.definelabel\s+([@\w]+)\s*,\s*(.+)$', line, re.I)
            if m and m.group(2).strip() != '.':
                val = eval_expr(m.group(2), equs, labels, local_labels, 0)
                labels[m.group(1).lower()] = val

    def run_pass(collect_labels):
        chunks = []  # list of (pc, bytearray, source_file)
        cur_pc = None
        cur_buf = None
        cur_start = None
        cur_chunk_file = None
        scope_id = 0

        def flush():
            nonlocal cur_buf, cur_start, cur_chunk_file
            if cur_buf is not None and len(cur_buf) > 0:
                chunks.append((cur_start, bytes(cur_buf), cur_chunk_file))
            cur_buf = None
            cur_start = None
            cur_chunk_file = None

        for rel, lines in parsed_files:
            cur_file = rel
            for lineno, line in enumerate(lines, 1):
                if not line:
                    continue
                if re.match(r'^\w+\s+equ\s+', line, re.I):
                    continue
                m = re.match(r'^\.definelabel\s+([@\w]+)\s*,\s*(.+)$', line, re.I)
                if m:
                    if m.group(2).strip() == '.':
                        scope_id += 1
                        if collect_labels:
                            labels[m.group(1).lower()] = cur_pc
                    continue
                if line.lower().startswith('.org '):
                    flush()
                    expr = line[5:].strip()
                    cur_pc = eval_expr(expr, equs, labels, local_labels, scope_id, cur_pc or 0)
                    cur_start = cur_pc
                    cur_buf = bytearray()
                    cur_chunk_file = rel
                    scope_id += 1
                    continue
                if line.startswith('@@') and line.endswith(':'):
                    if collect_labels:
                        local_labels[(scope_id, line[:-1].lower())] = cur_pc
                    continue
                if line.endswith(':'):
                    scope_id += 1
                    if collect_labels:
                        labels[line[:-1].lower()] = cur_pc
                    continue
                if line.lower().startswith('.db '):
                    vals = [eval_expr(x, equs, labels, local_labels, scope_id, cur_pc) for x in line[4:].split(',')]
                    for v in vals:
                        cur_buf.append(v & 0xFF)
                        cur_pc += 1
                    continue
                if line.lower().startswith('.dh '):
                    vals = [eval_expr(x, equs, labels, local_labels, scope_id, cur_pc) for x in line[4:].split(',')]
                    for v in vals:
                        cur_buf.extend(struct.pack('<H', v & 0xFFFF))
                        cur_pc += 2
                    continue

                # MIPS instruction
                parts = line.split(None, 1)
                mnem = parts[0].lower()
                ops = [x.strip() for x in parts[1].split(',')] if len(parts) > 1 else []

                if collect_labels:
                    # Just advance PC by instruction size (li can be 1 or 2 words)
                    if mnem == 'li':
                        imm = eval_expr(ops[1], equs, labels, local_labels, scope_id, cur_pc)
                        nwords = 1 if (-0x8000 <= imm <= 0xFFFF) else 2
                    else:
                        nwords = 1
                    cur_pc += 4 * nwords
                    cur_buf.extend(b'\x00' * (4 * nwords))
                    continue

                words = []
                if mnem == 'nop':
                    words.append(0)
                elif mnem == 'jr':
                    words.append(encode_r(parse_reg(ops[0]), 0, 0, 0, 0x08))
                elif mnem in ('addu', 'slt'):
                    funct = 0x21 if mnem == 'addu' else 0x2A
                    if len(ops) == 2:
                        rd = rs = parse_reg(ops[0])
                        rt = parse_reg(ops[1])
                    else:
                        rd = parse_reg(ops[0])
                        rs = parse_reg(ops[1])
                        rt = parse_reg(ops[2])
                    words.append(encode_r(rs, rt, rd, 0, funct))
                elif mnem == 'dmove':
                    words.append(encode_r(parse_reg(ops[1]), 0, parse_reg(ops[0]), 0, 0x2D))
                elif mnem == 'move':
                    words.append(encode_r(parse_reg(ops[1]), 0, parse_reg(ops[0]), 0, 0x21))
                elif mnem in ('sll', 'dsll32', 'dsra32'):
                    functs = {'sll': 0x00, 'dsll32': 0x3C, 'dsra32': 0x3F}
                    if len(ops) == 2:
                        rd = rt = parse_reg(ops[0])
                        sa = eval_expr(ops[1], equs, labels, local_labels, scope_id, cur_pc)
                    else:
                        rd = parse_reg(ops[0])
                        rt = parse_reg(ops[1])
                        sa = eval_expr(ops[2], equs, labels, local_labels, scope_id, cur_pc)
                    words.append(encode_r(0, rt, rd, sa, functs[mnem]))
                elif mnem in ('addiu', 'andi', 'ori', 'slti', 'sltiu'):
                    opcodes = {'addiu': 0x09, 'slti': 0x0A, 'sltiu': 0x0B, 'andi': 0x0C, 'ori': 0x0D}
                    if len(ops) == 2:
                        rt = rs = parse_reg(ops[0])
                        imm = eval_expr(ops[1], equs, labels, local_labels, scope_id, cur_pc)
                    else:
                        rt = parse_reg(ops[0])
                        rs = parse_reg(ops[1])
                        imm = eval_expr(ops[2], equs, labels, local_labels, scope_id, cur_pc)
                    words.append(encode_i(opcodes[mnem], rs, rt, imm))
                elif mnem == 'li':
                    rt = parse_reg(ops[0])
                    imm = eval_expr(ops[1], equs, labels, local_labels, scope_id, cur_pc)
                    if -0x8000 <= imm <= 0x7FFF:
                        words.append(encode_i(0x09, 0, rt, imm))
                    elif 0 <= imm <= 0xFFFF:
                        words.append(encode_i(0x0D, 0, rt, imm))
                    else:
                        hi = (imm >> 16) & 0xFFFF
                        lo = imm & 0xFFFF
                        words.append(encode_i(0x0F, 0, rt, hi))
                        words.append(encode_i(0x0D, rt, rt, lo))
                elif mnem in ('lbu', 'lh', 'lhu', 'ld', 'lq', 'sb', 'sw', 'sd', 'sq'):
                    opcodes = {
                        'lq': 0x1E, 'sq': 0x1F,
                        'lh': 0x21, 'lbu': 0x24, 'lhu': 0x25,
                        'sb': 0x28, 'sw': 0x2B,
                        'ld': 0x37, 'sd': 0x3F,
                    }
                    rt = parse_reg(ops[0])
                    off, base = parse_mem_op(ops[1], equs, labels, local_labels, scope_id, cur_pc)
                    words.append(encode_i(opcodes[mnem], base, rt, off))
                elif mnem in ('b', 'beq', 'beqz', 'bne', 'bnez', 'blez'):
                    if mnem == 'b':
                        rs, rt, target_str, opcode = 0, 0, ops[0], 0x04
                    elif mnem == 'beqz':
                        rs, rt, target_str, opcode = parse_reg(ops[0]), 0, ops[1], 0x04
                    elif mnem == 'bnez':
                        rs, rt, target_str, opcode = parse_reg(ops[0]), 0, ops[1], 0x05
                    elif mnem == 'blez':
                        rs, rt, target_str, opcode = parse_reg(ops[0]), 0, ops[1], 0x06
                    elif mnem == 'beq':
                        rs, rt, target_str, opcode = parse_reg(ops[0]), parse_reg(ops[1]), ops[2], 0x04
                    elif mnem == 'bne':
                        rs, rt, target_str, opcode = parse_reg(ops[0]), parse_reg(ops[1]), ops[2], 0x05
                    target = eval_expr(target_str, equs, labels, local_labels, scope_id, cur_pc)
                    rel_off = (target - (cur_pc + 4)) >> 2
                    if not (-0x8000 <= rel_off <= 0x7FFF):
                        raise ValueError(f"Branch out of range at 0x{cur_pc:08x}: {line}")
                    words.append(encode_i(opcode, rs, rt, rel_off))
                elif mnem == 'jal':
                    target = eval_expr(ops[0], equs, labels, local_labels, scope_id, cur_pc)
                    words.append(encode_j(0x03, target))
                else:
                    raise ValueError(f"Unsupported instruction '{mnem}' in {rel}:{lineno}: {line}")

                for w in words:
                    cur_buf.extend(struct.pack('<I', w))
                    cur_pc += 4

        flush()
        return chunks

    run_pass(collect_labels=True)
    return run_pass(collect_labels=False), labels

def apply_patches(buf, base_addr, chunks, name):
    buf = bytearray(buf)
    written = []
    for addr, data, src in chunks:
        off = addr - base_addr
        if off < 0 or off + len(data) > len(buf):
            raise ValueError(f"{name}: patch from {src} at 0x{addr:08x} (size {len(data)}) out of bounds!")
        # Check overlap with previous chunks
        for w_off, w_end, w_src in written:
            if not (off + len(data) <= w_off or off >= w_end):
                raise ValueError(f"{name}: overlap between {src} (0x{addr:08x}) and {w_src}!")
        buf[off:off + len(data)] = data
        written.append((off, off + len(data), src))
    return bytes(buf)

def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    root_dir = os.path.dirname(script_dir)
    in_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(root_dir, 'Unpacked MH2')
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(root_dir, 'Patched MH2')

    os.makedirs(out_dir, exist_ok=True)

    common = ['asm/addresses.asm', 'asm/defines.asm']
    elf_files = common + ['asm/ElfFuncs.asm']
    sub_files = common + ['asm/ElfFuncs.asm', 'asm/ChatQuest.asm', 'asm/controls/camera.asm']
    game_files = common + ['asm/ElfFuncs.asm'] + [
        'asm/controls/general.asm',
        'asm/controls/SnS_Basic_ck.asm', 'asm/controls/SnS_attack_combo.asm',
        'asm/controls/GS_Basic_ck.asm', 'asm/controls/GS_attack_combo.asm',
        'asm/controls/Hammer_Basic_ck.asm', 'asm/controls/Hammer_attack_combo.asm',
        'asm/controls/Lance_Basic_ck.asm', 'asm/controls/Lance_attack_combo.asm',
        'asm/controls/LS_Basic_ck.asm', 'asm/controls/LS_attack_combo.asm',
        'asm/controls/GL_Basic_ck.asm', 'asm/controls/GL_attack_combo.asm',
        'asm/controls/HH_Basic_ck.asm', 'asm/controls/HH_attack_combo.asm',
        'asm/controls/DB_Basic_ck.asm', 'asm/controls/DB_attack_combo.asm',
        'asm/controls/Bow_Basic_ck.asm', 'asm/controls/Bow_attack_combo.asm',
        'asm/controls/Gun_Basic_ck.asm', 'asm/controls/Gun_attack_combo.asm',
    ]

    # Assemble ElfFuncs first to know its labels for sub_main & game
    elf_chunks, _ = assemble_files(script_dir, elf_files)

    # Assemble sub_main (exclude ElfFuncs' own chunks, only keep ChatQuest + camera)
    sub_all_chunks, _ = assemble_files(script_dir, sub_files)
    sub_chunks = [c for c in sub_all_chunks if c[2] in ('asm/ChatQuest.asm', 'asm/controls/camera.asm')]

    # Assemble game (exclude ElfFuncs' own chunks)
    game_all_chunks, _ = assemble_files(script_dir, game_files)
    game_chunks = [c for c in game_all_chunks if c[2].startswith('asm/controls/')]

    # Patch SLPM_662.80
    slpm_in = os.path.join(in_dir, 'SLPM_662.80')
    slpm_out = os.path.join(out_dir, 'SLPM_662.80')
    with open(slpm_in, 'rb') as f:
        slpm_data = f.read()
    slpm_patched = apply_patches(slpm_data, 0xFFD80, elf_chunks, 'SLPM_662.80')
    with open(slpm_out, 'wb') as f:
        f.write(slpm_patched)
    print(f"Patched SLPM_662.80 -> {slpm_out} ({len(elf_chunks)} chunk(s), {sum(len(c[1]) for c in elf_chunks)} bytes)")

    # Patch DATA.BIN (unnamed_1.bin -> sub_main.ovl [0] and game.ovl [2])
    data_in = os.path.join(in_dir, 'DATA.BIN')
    data_out = os.path.join(out_dir, 'DATA.BIN')
    shutil.copy2(data_in, data_out)

    with open(data_out, 'r+b') as f:
        f.seek(0)
        assert f.read(4) == b'AFS\x00'
        count = struct.unpack('<I', f.read(4))[0]
        assert count == 2
        f.seek(8 + 8)  # entry 1 (unnamed_1.bin)
        unn1_off, unn1_size = struct.unpack('<II', f.read(8))

        f.seek(unn1_off)
        assert f.read(4) == b'AFS\x00'
        unn1_count = struct.unpack('<I', f.read(4))[0]
        entries = [struct.unpack('<II', f.read(8)) for _ in range(unn1_count)]

        sub_off, sub_size = entries[0]
        f.seek(unn1_off + sub_off)
        sub_data = f.read(sub_size)
        sub_patched = apply_patches(sub_data, 0x002E3900, sub_chunks, 'sub_main.ovl')
        f.seek(unn1_off + sub_off)
        f.write(sub_patched)
        print(f"Patched sub_main.ovl -> {data_out} ({len(sub_chunks)} chunk(s), {sum(len(c[1]) for c in sub_chunks)} bytes)")

        game_off, game_size = entries[2]
        f.seek(unn1_off + game_off)
        game_data = f.read(game_size)
        game_patched = apply_patches(game_data, 0x006AF200, game_chunks, 'game.ovl')
        f.seek(unn1_off + game_off)
        f.write(game_patched)
        print(f"Patched game.ovl -> {data_out} ({len(game_chunks)} chunk(s), {sum(len(c[1]) for c in game_chunks)} bytes)")

    print("Done! Controls-only patch applied cleanly.")

if __name__ == '__main__':
    main()
