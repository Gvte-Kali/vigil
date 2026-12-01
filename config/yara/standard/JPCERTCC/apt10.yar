// Modified by Vigil on 2026-12-01: selected rules only.
// Source: https://github.com/JPCERTCC/jpcert-yara/blob/7837438e7bcb100bcc7f9d2be09152b19d967c0c/APT10/apt10.yara

rule APT10_ANEL_dll {
    meta:
	description = "ANEL loader dll"
        author = "JPCERT/CC Incident Response Group"
        hash = "ad81f5ca47f250198afeed733abde459fb83447f1a77d5fcb1548af387643b54"

    strings:
	$text_b = {3c 3e 44 3e 4c 3e 54 3e 5c 3e 64 3e 6c 3e 74 3e}
        $text_s = "hprOBnaeloheSredDyrctbuo"

    condition:
        uint16(0) == 0x5a4d and
		uint32(uint32(0x3c)) == 0x00004550 and 
		filesize < 1000KB and
		all of them
}

rule APT10_ANEL_str {
    meta:
	description = "ANEL malware"
        author = "JPCERT/CC Incident Response Group"
        hash = "08533b6ba7801e6393be661190394eb0605cad465438fbc9806058ae8864468e"

    strings:
        $s1 = "dll_size %Iu bytes, compress_size %Iu bytes, dllhash 0x%08x"
        $s2 = "The file does not exist on this server!"
        $s3 = "WARNING: loading PE file without .reloc section!"
        $s4 = "x86 version supports x86 shellcode only!"

    condition:
        uint16(0) == 0x5A4D and
        uint32(uint32(0x3c)) == 0x00004550 and
        3 of them
}
