// Modified by Vigil on 2026-12-01: selected rules only.
// Source: https://github.com/JPCERTCC/jpcert-yara/blob/7837438e7bcb100bcc7f9d2be09152b19d967c0c/other/doplugs.yara

rule malware_DOPLUGSLoader {
    meta:
        description = "DOPLUGS Loader"
        author = "JPCERT/CC Incident Response Group"
        hash = "c7e9c45b18c8ab355f1c07879cce5a3e58620dd7"

    strings:
        $data1 = "NimMain" ascii wide
        /* RC4 Decrypt
        8b b4 b5 e8 fb ff ff:   MOV   ESI, dword ptr [EBP+ESI*0x4 + 0xfffffbe8]
        0f b6 44 3b 08:         MOVZX EAX, byte ptr[EBX + EDI*0x1 + 0x8]
        31 f0:                  XOR   EAX, ESI
        3d ff 00 00 00:         CMP   EAX, 0xff        
        */
        $enc = {8b b4 b5 e8 fb ff ff 0f b6 44 3b 08 31 f0 3d ff 00 00 00}

    condition:
        uint16(0) == 0x5A4D and all of them
}
