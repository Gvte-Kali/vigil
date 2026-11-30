/*
 * Conservative, offline Vigil rules. Matches are indicators for analyst
 * review, not automatic malware verdicts. Rule updates require code review.
 */
rule Vigil_PowerShell_EncodedCommand
{
    meta:
        description = "PowerShell command with encoded command-line payload"
        category = "script"
        confidence = "medium"
    strings:
        $a = "-EncodedCommand" nocase ascii wide
        $b = " -enc " nocase ascii wide
    condition:
        any of them
}

rule Vigil_PowerShell_DownloadAndExecution
{
    meta:
        description = "PowerShell download and execution indicators"
        category = "script"
        confidence = "medium"
    strings:
        $download = "DownloadString" nocase ascii wide
        $execute = "Invoke-Expression" nocase ascii wide
        $shortcut = "IEX(" nocase ascii wide
    condition:
        $download and ($execute or $shortcut)
}

rule Vigil_EICAR_Test_File
{
    meta:
        description = "EICAR harmless antivirus test pattern"
        category = "test"
        confidence = "high"
    strings:
        $eicar = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    condition:
        $eicar
}
