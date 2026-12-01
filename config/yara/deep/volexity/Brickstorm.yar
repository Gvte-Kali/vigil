// Modified by Vigil on 2026-12-01: selected declarations only.

rule apt_malware_golang_brickstorm: VerdantBamboo BRICKSTORM
{
    meta:
        author = "threatintel@volexity.com"
        date = "2025-09-04"
        description = "Detects the BRICKSTORM backdoor using common strings."
        hash1 = "40d264cf9c73923932c3dfd52d20f46ff602be3fea8dc6ecc71aca46e6067bf5"
        hash2 = "e981fc4eaaa6417e6034e21438e55c0360773674a6fc0b63c1b95026449e5254"
        os = "all"
        os_arch = "all"
        reference = "https://blog.nviso.eu/wp-content/uploads/2025/04/NVISO-BRICKSTORM-Report.pdf"
        scan_context = "file,memory"
        severity = "critical"
        report1 = "TIB-20251104"
        last_modified = "2025-10-30T17:14:18Z"
        license = "See license at https://github.com/volexity/threat-intel/blob/main/LICENSE.txt"
        rule_id = 12298
        version = 7

    strings:
        $dns1 = "https://1.1.1.1/dns-query" ascii
        $dns2 = "https://8.8.4.4/dns-query" ascii
        $dns3 = "https://8.8.8.8/dns-query" ascii

        $pack1 = "wsshell/core" ascii
        $pack2 = "wssoft/core" ascii

        $s1 = "github.com/hashicorp/yamux" ascii
        $s2 = "winbindd:" ascii
        $s3 = "WEE1=true" ascii
        $s4 = "WEE2=true" ascii

    condition:
        all of ($dns*) and
        all of ($s*) and
        any of ($pack*)
}

rule apt_malware_any_brickstorm_rust: VerdantBamboo BRICKSTORM
{
    meta:
        author = "threatintel@volexity.com"
        date = "2026-02-24"
        description = "Detects Rust variants of the BRICKSTORM malware."
        hash1 = "45313a6745803a7f57ff35f5397fdf117eaec008a76417e6e2ac8a6280f7d830"
        os = "linux"
        os_arch = "all"
        scan_context = "file"
        severity = "high"
        report1 = "MAR-20260224"
        last_modified = "2026-02-24T15:29:52Z"
        license = "See license at https://github.com/volexity/threat-intel/blob/main/LICENSE.txt"
        rule_id = 12816
        version = 2

    strings:
        $package1 = "Yamux"
        $package2 = "/lib.rs"

        $str1 = "/opt/vmware/bin/vmisupport"
        $str2 = "Socks5CmdNotSupported"
        $str3 = "/dev/ptmx"
        $str4 = "8tr9y8e4df1h6515fthderth"

    condition:
        all of ($package*) and
        3 of ($str*)
}
