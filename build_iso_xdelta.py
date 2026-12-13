#!/usr/bin/env python3
import hashlib
import os
import shutil
import struct
import subprocess
import sys

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(4 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

def find_iso_files(iso_path):
    with open(iso_path, 'rb') as f:
        f.seek(16 * 2048)
        pvd = f.read(2048)
        assert pvd[0:6] == b'\x01CD001', f"Invalid ISO9660 PVD: {pvd[0:6]}"
        root_rec = pvd[156:156+34]
        root_lba = struct.unpack('<I', root_rec[2:6])[0]
        root_size = struct.unpack('<I', root_rec[10:14])[0]

        f.seek(root_lba * 2048)
        dir_data = f.read(root_size)
        pos = 0
        found = {}
        while pos < len(dir_data):
            rec_len = dir_data[pos]
            if rec_len == 0:
                pos = ((pos // 2048) + 1) * 2048
                continue
            rec = dir_data[pos:pos+rec_len]
            lba = struct.unpack('<I', rec[2:6])[0]
            sz = struct.unpack('<I', rec[10:14])[0]
            name_len = rec[32]
            name = rec[33:33+name_len].decode('ascii', errors='replace').split(';')[0]
            found[name] = (lba * 2048, sz)
            pos += rec_len
    return found

def main():
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src_iso = os.path.join(root_dir, 'Monster Hunter 2 (English).iso')
    mod_iso = os.path.join(root_dir, 'Monster Hunter 2 (English - Controls Only).iso')
    xdelta_exe = os.path.join(root_dir, 'xdelta.exe')
    xdelta_out = os.path.join(root_dir, 'MH2_ControlsOnly.xdelta')
    unpacked_dir = os.path.join(root_dir, 'Unpacked MH2')
    patched_dir = os.path.join(root_dir, 'Patched MH2')

    found = find_iso_files(src_iso)
    for fname in ('SLPM_662.80', 'DATA.BIN'):
        assert fname in found, f"{fname} not found in ISO root!"
        off, sz = found[fname]
        print(f"Found {fname} in ISO at offset 0x{off:09x}, size {sz}")
        unpacked_path = os.path.join(unpacked_dir, fname)
        assert os.path.getsize(unpacked_path) == sz, f"Size mismatch for {fname}"
        with open(src_iso, 'rb') as f:
            f.seek(off)
            h_iso = hashlib.sha256(f.read(sz)).hexdigest()
        h_unp = sha256_file(unpacked_path)
        assert h_iso == h_unp, f"SHA256 mismatch between ISO and Unpacked MH2 for {fname}"
        print(f"  Verified {fname} matches Unpacked MH2 (SHA256: {h_iso[:16]}...)")

    print("Copying source ISO...")
    shutil.copy2(src_iso, mod_iso)

    with open(mod_iso, 'r+b') as f:
        for fname in ('SLPM_662.80', 'DATA.BIN'):
            off, sz = found[fname]
            patched_path = os.path.join(patched_dir, fname)
            with open(patched_path, 'rb') as pf:
                pdata = pf.read()
            assert len(pdata) == sz, f"Patched {fname} size changed!"
            f.seek(off)
            f.write(pdata)
            print(f"  Wrote patched {fname} into modified ISO at 0x{off:09x}")

    if os.path.exists(xdelta_out):
        os.remove(xdelta_out)
    print("Creating xdelta patch...")
    subprocess.run([xdelta_exe, '-e', '-s', src_iso, mod_iso, xdelta_out], check=True)
    print(f"Created {xdelta_out} ({os.path.getsize(xdelta_out)} bytes)")

    # Verify xdelta by decoding into a temp ISO and comparing hashes
    verify_iso = os.path.join(root_dir, '_verify_tmp.iso')
    if os.path.exists(verify_iso):
        os.remove(verify_iso)
    print("Verifying xdelta patch with xdelta.exe -d...")
    subprocess.run([xdelta_exe, '-d', '-s', src_iso, xdelta_out, verify_iso], check=True)
    h_mod = sha256_file(mod_iso)
    h_ver = sha256_file(verify_iso)
    assert h_mod == h_ver, f"Verification failed: {h_mod} != {h_ver}"
    print(f"Verification PASSED! Decoded ISO matches modified ISO (SHA256: {h_ver[:16]}...)")

    os.remove(verify_iso)
    os.remove(mod_iso)
    print("Cleaned up temporary ISOs.")

if __name__ == '__main__':
    main()
