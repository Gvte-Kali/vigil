// Modified by Vigil on 2026-12-01: selected rules only.
// Source: https://github.com/JPCERTCC/jpcert-yara/blob/7837438e7bcb100bcc7f9d2be09152b19d967c0c/other/sysrvbot.yara

rule backdoor_SysrvBot_tomcat {
    meta:
        description = "downloader used by SysrvBot"
        author = "JPCERT/CC Incident Response Group"
        hash = "1e2d12a65ea0f79ed8aaf5f14700ac1413375fcff7e600762f9ccdc268391f8b"

    strings:
        $s1 = "&echo ----file ROOT good----" ascii
        $s2 = "application.getRealPath(\"tomcat.jsp\").split(\"\\\\\\\\tomcat.jsp\");" ascii
        $s3 = "ldr.sh?tomcat)|bash" ascii

    condition:
        all of them
}

rule backdoor_SysrvBot_downloader {
    meta:
        description = "downloader used by SysrvBot"
        author = "JPCERT/CC Incident Response Group"
        hash = "a1fbaee0915edd8568fcea9868fd511adb43faf93bd0abd63788a61febcff13b"

    strings:
        $s1 = "echo \"Detected Zen4 CPU\"" ascii
        $s2 = "key $user@$host \"(curl $cc/" ascii
        $s3 = "$i/hugepages/hugepages-1048576kB/nr_hugepages" ascii

    condition:
        all of them
}
