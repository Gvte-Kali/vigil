// Modified by Vigil on 2026-12-01: selected rules only.
// Source: https://github.com/JPCERTCC/jpcert-yara/blob/7837438e7bcb100bcc7f9d2be09152b19d967c0c/other/sqroot.yara

rule malware_sqroot_coreloader {
   meta:
     description = "loader downloaded by sqroot"
     author = "JPCERT/CC Incident Response Group"
     
   strings:
     $query = "%s?hid=%s&uid=%s&cid=%x" ascii
     $decode_routine = {8A 8A ?? ?? ?? ?? 02 C1 32 C1 2A C1 0F B6 8E ?? ?? ?? ?? 88 86 ?? ?? ?? ?? 8D 46 ?? 99 F7 FF 8A 82 ?? ?? ?? ?? 02 C8 32 C8 2A C8 88 8E ?? ?? ?? ?? 83 C6 02 81 FE 0A 04 00 00}
     
   condition:
     uint16(0) == 0x5A4D and
     uint32(uint32(0x3c)) == 0x00004550 and
     all of them
}

rule malware_sqroot_corerat {
   meta:
     description = "RAT downloaded by sqroot"
     author = "JPCERT/CC Incident Response Group"
     
   strings:
     $a1 = "openfile %s error!" ascii
     $a2 = "remote file error!" ascii
     $a3 = "upload well!" ascii
     $a4 = "%s?hid=%s&uid=%s&cid=%x" ascii
     $a5 = "%s|%s|%s|%s|%s|%s|%d|%s|" ascii
     $b1 = {68 24 11 00 00 E8}
     $b2 = {C7 03 37 11 00 00}
     
   condition:
     uint16(0) == 0x5A4D and
     uint32(uint32(0x3c)) == 0x00004550 and
     (all of ($a*) or all of ($b*))
}
