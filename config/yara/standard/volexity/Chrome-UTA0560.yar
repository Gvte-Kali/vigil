// Modified by Vigil on 2026-12-01: selected declarations only.

rule apt_malware_win_uta0560_grimwedge_loader: UTA0560
{
  meta:
    author = "threatintel@volexity.com"
    date = "2026-09-04"
    description = "Detects UTA0560 MSI installers that contain the GRIMWEDGE RAT loader."
    hash = "56eda0ac82e06ee609b034306025e67df161c5877399c305c8eaea136e80c951"
    os = "win"
    os_arch = "all"
    scan_context = "file"
    severity = "high"
    report1 = "TIB-20260908"
    last_modified = "2026-09-08T20:01:22Z"
    license = "See license at https://github.com/volexity/threat-intel/blob/main/LICENSE.txt"
    rule_id = 13424
    version = 3

  strings:
    // Advanced Installer inline-script custom action structure.
    $msi_action = "ExecuteScriptCode" ascii
    $js_activex = "new ActiveXObject" ascii
    $js_getobject = "GetObject(" ascii

    // WMI LocalTime event query used as the RAT polling timer.
    $timer_plain = "__InstanceModificationEvent WITHIN 1 WHERE TargetInstance ISA 'Win32_LocalTime'" ascii
    $timer_obfuscated_1 = "'Inst','Modi','Even','THIN'" ascii
    $timer_obfuscated_2 = "'getI','nsta','nce\\x20','ISA\\x20','32_L','Time'" ascii

    // Synchronous WinHTTP request and response processing.
    $http_plain = "WinHttp.WinHttpRequest.5.1" ascii nocase
    $http_obfuscated = "'ttp.','WinH','ttpR','eque','st.5'" ascii
    $response_plain = "ResponseText" ascii
    $response_obfuscated = "'Resp','onse','Text'" ascii

    // Two tab delimiters separate state, victim identity, and output.
    $protocol_tab = { 2B 27 5C 78 30 39 27 2B }
    $handler_eval = /eval\([A-Za-z_$][A-Za-z0-9_$]*\[(0x)?7\]\)/ ascii

  condition:
    filesize > 100KB and filesize < 5MB and
    uint32be(0) == 0xD0CF11E0 and
    $msi_action and
    all of ($js_*) and
    (
      $timer_plain or
      all of ($timer_obfuscated_*)
    ) and
    (
      $http_plain or
      $http_obfuscated
    ) and
    (
      $response_plain or
      $response_obfuscated
    ) and
    #protocol_tab >= 2 and
    $handler_eval
}

rule apt_malware_win_uta0560_wscdll: UTA0560
{
  meta:
    author = "threatintel@volexity.com"
    date = "2026-09-03"
    description = "Detects close variants of the x86 UTA0560 wsc.dll downloader used in an AVG DLL side-loading chain."
    hash = "5984343880792fd0dbb3968fe6db894d699831a4c009e8ff14a140cec9b61114"
    os = "win"
    os_arch = "x86"
    scan_context = "file"
    severity = "high"
    report1 = "TIB-20260908"
    last_modified = "2026-09-08T16:02:13Z"
    license = "See license at https://github.com/volexity/threat-intel/blob/main/LICENSE.txt"
    rule_id = 13423
    version = 2

  strings:
    // The exported entry point is the stable side-loading contract.
    $export_run = "_run@4" ascii fullword

    // The malware resolves this process and file API set at run time.
    $api_expand_environment = "ExpandEnvironmentStringsW" ascii fullword
    $api_get_file_attributes = "GetFileAttributesW" ascii fullword
    $api_create_process = "CreateProcessW" ascii fullword
    $api_wait_for_process = "WaitForSingleObject" ascii fullword
    $api_get_exit_code = "GetExitCodeProcess" ascii fullword
    $api_terminate_process = "TerminateProcess" ascii fullword
    $api_close_handle = "CloseHandle" ascii fullword
    $api_get_module_filename = "GetModuleFileNameW" ascii fullword

    // Resolver thunks at RVA 0x1020 onward call LoadLibraryW and
    // GetProcAddress, then save each result. Image addresses vary.
    $code_api_resolver = {
      68 ?? ?? ?? ?? 68 ?? ?? ?? ?? FF 15 ?? ?? ?? ??
      50 FF 15 ?? ?? ?? ?? A3 ?? ?? ?? ?? C3 CC CC CC
    }

    // The task-check function builds "schtasks /query /tn \"" as UTF-16
    // DWORD immediates. Stack offsets vary between compiler builds.
    $code_task_query = {
      C7 45 ?? 73 00 63 00 [0-8] C7 45 ?? 68 00 74 00
      C7 45 ?? 61 00 73 00 C7 45 ?? 6B 00 73 00
      C7 45 ?? 20 00 2F 00 C7 45 ?? 71 00 75 00
      C7 45 ?? 65 00 72 00 C7 45 ?? 79 00 20 00
      C7 45 ?? 2F 00 74 00 C7 45 ?? 6E 00 20 00
    }

    // The main routine builds "schtasks /create /sc MINUTE /tn \"" as
    // UTF-16 immediates. Frame displacements and setup code vary.
    $code_task_create = {
      C7 85 ?? ?? ?? ?? 73 00 63 00
      [0-20] C7 85 ?? ?? ?? ?? 68 00 74 00
      [0-12] C7 85 ?? ?? ?? ?? 61 00 73 00
      C7 85 ?? ?? ?? ?? 6B 00 73 00
      C7 85 ?? ?? ?? ?? 20 00 2F 00
      C7 85 ?? ?? ?? ?? 63 00 72 00
      C7 85 ?? ?? ?? ?? 65 00 61 00
      C7 85 ?? ?? ?? ?? 74 00 65 00
      C7 85 ?? ?? ?? ?? 20 00 2F 00
      C7 85 ?? ?? ?? ?? 73 00 63 00
      C7 85 ?? ?? ?? ?? 20 00 4D 00
      C7 85 ?? ?? ?? ?? 49 00 4E 00
      C7 85 ?? ?? ?? ?? 55 00 54 00
      C7 85 ?? ?? ?? ?? 45 00 20 00
      C7 85 ?? ?? ?? ?? 2F 00 74 00
      C7 85 ?? ?? ?? ?? 6E 00 20 00
    }

    // The main routine builds "cmd.exe /c curl -f -sS -o \"" as UTF-16
    // immediates. Stack offsets and two short setup regions vary.
    $code_curl_download = {
      C7 45 ?? 63 00 6D 00 [0-8] C7 45 ?? 64 00 2E 00
      [0-8] C7 45 ?? 65 00 78 00 C7 45 ?? 65 00 20 00
      C7 45 ?? 2F 00 63 00 C7 45 ?? 20 00 63 00
      C7 45 ?? 75 00 72 00 C7 45 ?? 6C 00 20 00
      C7 45 ?? 2D 00 66 00 C7 45 ?? 20 00 2D 00
      C7 45 ?? 73 00 53 00 C7 45 ?? 20 00 2D 00
      C7 45 ?? 6F 00 20 00 C7 45 ?? 22 00 00 00
    }

  condition:
    filesize > 30KB and
    filesize < 1MB and
    uint16be(0) == 0x4D5A and
    uint32(uint32(0x3C)) == 0x00004550 and
    uint16(uint32(0x3C) + 0x04) == 0x014C and
    uint16(uint32(0x3C) + 0x18) == 0x010B and
    (uint16(uint32(0x3C) + 0x16) & 0x2000) == 0x2000 and
    $export_run and
    6 of ($api_*) and
    #code_api_resolver >= 7 and
    all of ($code_task_*) and
    $code_curl_download
}

rule apt_malware_win_uta0560_downloader: UTA0560
{
  meta:
    author = "threatintel@volexity.com"
    date = "2026-09-03"
    description = "Detects close variants of the x86 UTA0560 downloader DLL that stages an MSI and creates scheduled-task persistence."
    hash = "3b71d721c39fad92a44ddd764bbb34afeae44a5db886d0a4827a399a5fbd367f"
    os = "win"
    os_arch = "x86"
    scan_context = "file"
    severity = "high"
    report1 = "TIB-20260908"
    last_modified = "2026-09-08T16:02:19Z"
    license = "See license at https://github.com/volexity/threat-intel/blob/main/LICENSE.txt"
    rule_id = 13422
    version = 2

  strings:
    // The malware resolves this process and file API set at run time.
    $api_expand_environment = "ExpandEnvironmentStringsW" ascii fullword
    $api_get_file_attributes = "GetFileAttributesW" ascii fullword
    $api_create_process = "CreateProcessW" ascii fullword
    $api_wait_for_process = "WaitForSingleObject" ascii fullword
    $api_get_exit_code = "GetExitCodeProcess" ascii fullword
    $api_terminate_process = "TerminateProcess" ascii fullword
    $api_close_handle = "CloseHandle" ascii fullword
    $api_get_module_filename = "GetModuleFileNameW" ascii fullword

    // Resolver stubs at 0x10001020-0x10001100 call LoadLibraryW and
    // GetProcAddress, then save the result. All absolute addresses vary.
    $code_api_resolver = {
      68 ?? ?? ?? ?? 68 ?? ?? ?? ?? FF 15 ?? ?? ?? ??
      50 FF 15 ?? ?? ?? ?? A3 ?? ?? ?? ?? C3 CC CC CC
    }

    // mw_check_schtask_exists at 0x10001440 builds the UTF-16 command
    // "schtasks /query /tn \"" from DWORD immediates. The one bounded
    // gap covers a LEA; stack offsets vary.
    $code_task_query = {
      C7 45 ?? 73 00 63 00 [0-8] C7 45 ?? 68 00 74 00
      C7 45 ?? 61 00 73 00 C7 45 ?? 6B 00 73 00
      C7 45 ?? 20 00 2F 00 C7 45 ?? 71 00 75 00
      C7 45 ?? 65 00 72 00 C7 45 ?? 79 00 20 00
      C7 45 ?? 2F 00 74 00 C7 45 ?? 6E 00 20 00
    }

    // mw_main_logic at 0x10001689 builds "%TEMP%\\Temp.txt". The one
    // bounded gap covers a LEA. Stack offsets vary, and the path is
    // supporting evidence because a variant can change its stage name.
    $code_temp_path = {
      C7 45 ?? 25 00 54 00 [0-8] C7 45 ?? 45 00 4D 00
      C7 45 ?? 50 00 25 00 C7 45 ?? 5C 00 54 00
      C7 45 ?? 65 00 6D 00 C7 45 ?? 70 00 2E 00
      C7 45 ?? 74 00 78 00 C7 45 ?? 74 00 00 00
    }

    // mw_main_logic at 0x1000187F builds the campaign URL suffix
    // "/chrome/%COMPUTERNAME%.txt". The domain is intentionally omitted.
    // C7 85 and C7 45 are the compiler's long and short stack forms.
    $code_victim_url_path = {
      C7 85 ?? ?? ?? ?? 2F 00 63 00
      C7 85 ?? ?? ?? ?? 68 00 72 00
      C7 85 ?? ?? ?? ?? 6F 00 6D 00
      C7 85 ?? ?? ?? ?? 65 00 2F 00
      C7 45 ?? 25 00 43 00 C7 45 ?? 4F 00 4D 00
      C7 45 ?? 50 00 55 00 C7 45 ?? 54 00 45 00
      C7 45 ?? 52 00 4E 00 C7 45 ?? 41 00 4D 00
      C7 45 ?? 45 00 25 00 C7 45 ?? 2E 00 74 00
      C7 45 ?? 78 00 74 00
    }

    // mw_main_logic at 0x10001B42 builds
    // "cmd.exe /c curl -f -sS -o \"". Two bounded gaps cover setup
    // instructions before the contiguous command writes.
    $code_curl_download = {
      C7 45 ?? 63 00 6D 00 [0-8] C7 45 ?? 64 00 2E 00
      [0-8] C7 45 ?? 65 00 78 00 C7 45 ?? 65 00 20 00
      C7 45 ?? 2F 00 63 00 C7 45 ?? 20 00 63 00
      C7 45 ?? 75 00 72 00 C7 45 ?? 6C 00 20 00
      C7 45 ?? 2D 00 66 00 C7 45 ?? 20 00 2D 00
      C7 45 ?? 73 00 53 00 C7 45 ?? 20 00 2D 00
      C7 45 ?? 6F 00 20 00 C7 45 ?? 22 00 00 00
    }

    // mw_main_logic at 0x10001DA0 builds "msiexec /i \"". The bounded
    // gaps cover setup instructions; stack offsets vary.
    $code_msi_install = {
      C7 45 ?? 6D 00 73 00 [0-16] C7 45 ?? 69 00 65 00
      [0-12] C7 45 ?? 78 00 65 00 C7 45 ?? 63 00 20 00
      C7 45 ?? 2F 00 69 00 C7 45 ?? 20 00 22 00
    }

    // mw_main_logic at 0x100020A1 builds
    // "schtasks /create /sc MINUTE /tn \"". The first two bounded gaps
    // cover setup instructions. Stack offsets vary. The task name is
    // omitted so renamed variants can match.
    $code_task_create = {
      C7 85 ?? ?? ?? ?? 73 00 63 00
      [0-20] C7 85 ?? ?? ?? ?? 68 00 74 00
      [0-12] C7 85 ?? ?? ?? ?? 61 00 73 00
      C7 85 ?? ?? ?? ?? 6B 00 73 00
      C7 85 ?? ?? ?? ?? 20 00 2F 00
      C7 85 ?? ?? ?? ?? 63 00 72 00
      C7 85 ?? ?? ?? ?? 65 00 61 00
      C7 85 ?? ?? ?? ?? 74 00 65 00
      C7 85 ?? ?? ?? ?? 20 00 2F 00
      C7 85 ?? ?? ?? ?? 73 00 63 00
      C7 85 ?? ?? ?? ?? 20 00 4D 00
      C7 85 ?? ?? ?? ?? 49 00 4E 00
      C7 85 ?? ?? ?? ?? 55 00 54 00
      C7 85 ?? ?? ?? ?? 45 00 20 00
      C7 85 ?? ?? ?? ?? 2F 00 74 00
      C7 85 ?? ?? ?? ?? 6E 00 20 00
      C7 85 ?? ?? ?? ?? 22 00 57 00
    }

  condition:
    filesize > 30KB and
    filesize < 1MB and
    uint16be(0) == 0x4D5A and
    uint32(uint32(0x3C)) == 0x00004550 and
    uint16(uint32(0x3C) + 0x04) == 0x014C and
    uint16(uint32(0x3C) + 0x18) == 0x010B and
    (uint16(uint32(0x3C) + 0x16) & 0x2000) == 0x2000 and
    6 of ($api_*) and
    #code_api_resolver >= 6 and
    3 of ($code_task_query, $code_temp_path, $code_victim_url_path,
      $code_curl_download, $code_msi_install, $code_task_create)
}

rule apt_malware_win_uta0560_dropper: UTA0560
{
  meta:
    author = "threatintel@volexity.com"
    date = "2026-09-03"
    description = "Detects close variants of the x86 UTA0560 resource dropper used to install an AVG DLL side-loading pair."
    hash = "69c1603f3f9015beb0097d0a3bb0f17400c314e2eae65a7eceacd3b93ea570dc"
    os = "win"
    os_arch = "x86"
    scan_context = "file"
    severity = "high"
    report1 = "TIB-20260908"
    last_modified = "2026-09-08T16:02:32Z"
    license = "See license at https://github.com/volexity/threat-intel/blob/main/LICENSE.txt"
    rule_id = 13421
    version = 4

  strings:
    // The dropper resolves this resource-to-process API set at run time.
    $api_find_resource = "FindResourceW" ascii fullword
    $api_size_resource = "SizeofResource" ascii fullword
    $api_load_resource = "LoadResource" ascii fullword
    $api_lock_resource = "LockResource" ascii fullword
    $api_create_file = "CreateFileW" ascii fullword
    $api_write_file = "WriteFile" ascii fullword
    $api_create_process = "CreateProcessW" ascii fullword
    $api_get_file_attributes = "GetFileAttributesW" ascii fullword

    // The initialization region contains 11 padded LoadLibraryW and
    // GetProcAddress thunks. Absolute data and function addresses vary.
    $code_api_resolver = {
      68 ?? ?? ?? ?? 68 ?? ?? ?? ?? FF 15 ?? ?? ?? ??
      50 FF 15 ?? ?? ?? ?? A3 ?? ?? ?? ?? C3 CC CC CC
    }

    // extract_resource_to_file at 0x4014D0 maps one resource, gets its
    // size and bytes, then passes them to the file-writing path. Absolute
    // function-pointer addresses and failure-branch targets vary.
    $code_extract_resource = {
      52 0F B7 C1 50 6A 00 FF 15 ?? ?? ?? ??
      8B F8 85 FF 0F 84 ?? ?? ?? ??
      57 6A 00 FF 15 ?? ?? ?? ??
      8B D8 85 DB 0F 84 ?? ?? ?? ??
      57 6A 00 FF 15 ?? ?? ?? ??
      53 8B F8 FF 15 ?? ?? ?? ??
    }

    // main calls the same extraction helper for resource IDs 101 and
    // 103. Stack offsets and relative call targets can change at link time.
    $code_extract_resource_pair = {
      50 8D 55 ?? B9 65 00 00 00 E8 ?? ?? ?? ??
      8D 45 ?? B9 67 00 00 00 50 8D 55 ??
      E8 ?? ?? ?? ?? 83 C4 08
    }

    // main builds the misspelled UTF-16 name "wsc_updata.exe" from
    // immediate values. Stack offsets and short scheduling gaps vary.
    $code_build_drop_name = {
      C7 85 ?? ?? FF FF 77 00 73 00 [0-8]
      C7 85 ?? ?? FF FF 63 00 5F 00 [0-8]
      C7 85 ?? ?? FF FF 75 00 70 00 [0-8]
      C7 85 ?? ?? FF FF 64 00 61 00 [0-8]
      C7 85 ?? ?? FF FF 74 00 61 00 [0-8]
      C7 85 ?? ?? FF FF 2E 00 65 00 [0-8]
      C7 85 ?? ?? FF FF 78 00 65 00
    }

  condition:
    filesize > 100KB and
    filesize < 5MB and
    uint16be(0) == 0x4D5A and
    uint32(uint32(0x3C)) == 0x00004550 and
    uint16(uint32(0x3C) + 0x04) == 0x014C and
    (uint16(uint32(0x3C) + 0x16) & 0x2000) == 0 and
    7 of ($api_*) and
    #code_api_resolver >= 6 and
    $code_extract_resource and
    (
      $code_extract_resource_pair or
      $code_build_drop_name
    )
}
