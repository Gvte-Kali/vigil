/*
 * Conservative, offline Vigil rules. Matches are indicators for analyst
 * review, not automatic malware verdicts. Rule updates require code review.
 */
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
