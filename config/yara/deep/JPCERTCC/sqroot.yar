// Modified by Vigil on 2026-12-01: selected rules only.
// Source: https://github.com/JPCERTCC/jpcert-yara/blob/7837438e7bcb100bcc7f9d2be09152b19d967c0c/other/sqroot.yara

rule malware_sqroot_lnk {
     meta:
        description = "sqroot drop lnk file using unknown actors"
        author = "JPCERT/CC Incident Response Group"
        hash = "16ac092af64bbab7dbaef60cd796e47c5d2a6fec6164906c1fbd0c9c51861936"

     strings:
       $command1 = "bwBuACAAZQByAHIAbwByACAAcgBlAHMA" wide
       $command2 = "%temp%\\ex.lnk" wide nocase
       $command3 = "%temp%\\f.vbs" wide nocase
       $command4 = "%temp%\\b64.txt" wide nocase
       $command5 = "%temp%\\i.log" wide nocase
       $command6 = "%temp%\\result.vbs" wide nocase
       $command7 = ".position = .size-12" wide
       $command8 = "AscW(.read(2))=^&" wide

     condition:
       uint16(0) == 0x004c and
       filesize>1MB and
       4 of ($command*)
}

rule malware_sqroot_webphp {
     meta:
        description = "sqroot drop web page using unknown actors"
        author = "JPCERT/CC Incident Response Group"
        hash = "8b9f229012512b9e4fb924434caa054275410574c5b0c364b850bb2ef70a0f3d"

     strings:
       $func1 = "send_download_file_as_exe($filename)" ascii
       $func2 = "check_remote_client()" ascii
       $func3 = "mylog('[e]');" ascii
       $func4 = "mylog('[z]');" ascii
       $func5 = "mylog('[4]');" ascii
       $func6 = "mylog('[*]');" ascii
       $func7 = "mylog('[p]');" ascii
       $func8 = "mylog($flag)" ascii
       $func9 = "get_remote_ip()" ascii

     condition:
       uint32(0) == 0x68703f3c and
       4 of ($func*)
}

rule malware_sqroot_snapshot {
   meta:
     description = "snapshot plugin downloaded by sqroot"
     author = "JPCERT/CC Incident Response Group"
     
   strings:
     $s1 = "e:\\vsprojects\\crataegus\\snaptik\\maz\\miniz.c" wide
     $s2 = "%s-%02d%02d_%02d%02d%02d.maz" wide
     $s3 = "%s%s_%02d%02d%02d(%d).png" wide
     $s4 = "gdi_cache" wide
     $s5 = "capture_flag.ini" wide
     $s6 = "cf_mptmb" wide
     $s7 = "cf_pakdir" wide
     $s8 = "DoGdiCapture" ascii
     
   condition:
     uint16(0) == 0x5A4D and
     uint32(uint32(0x3c)) == 0x00004550 and
     4 of them
}

rule malware_sqroot_keylogger {
   meta:
     description = "keylog plugin downloaded by sqroot"
     author = "JPCERT/CC Incident Response Group"
     
   strings:
     $s1 = "record-%04d%02d%02d-%02d%02d%02d.ini" ascii
     $s2 = "g_hKeyLogMsgLoopThread exit" ascii
     $s3 = "OCR_INI_DEBUG.abc" ascii
     $s4 = {59 6F 75 27 72 65 20 61  63 74 69 76 61 74 65 64 00 00 00 00 52 33 32 41 63 74 69 76 65}

   condition:
     uint16(0) == 0x5A4D and
     uint32(uint32(0x3c)) == 0x00004550 and
     2 of them
}

rule malware_sqroot_pluginloader {
   meta:
     description = "plugin loader downloaded by sqroot"
     author = "JPCERT/CC Incident Response Group"
     
   strings:
     $a1 = "Active() found" ascii
     $a2 = "Active:Thread created!" ascii
     $b1 = {6A 74 70 61 00}
     $b2 = {6A 74 70 63 00}
     $b3 = {6A 74 70 74 00}
     $b4 = "%s*.tmp" ascii
     $c1 = "SignalS1" ascii
     $c2 = "SignalS2" ascii
     $c3 = "SignalS3" ascii
     
   condition:
     uint16(0) == 0x5A4D and
     uint32(uint32(0x3c)) == 0x00004550 and
     5 of them
}
