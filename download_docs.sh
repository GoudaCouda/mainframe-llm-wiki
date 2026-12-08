#!/usr/bin/env bash
# Download all 55 official mainframe PDF manuals into ./docs (or MAINFRAME_DOCS_DIR).
set -euo pipefail

DEST="${MAINFRAME_DOCS_DIR:-$(cd "$(dirname "$0")" && pwd)/docs}"
mkdir -p "$DEST"/{ibm-zos-3.1/{jcl,jes2,tso-rexx,uss,ispf,utilities,mvs,java-jzos,cobol,le,program-mgmt,comm-server},broadcom/{ca7,sysview,elips-librarian},software-ag/{adabas,natural},oracle}

dl() {
  local rel="$1"
  local url="$2"
  local out="$DEST/$rel"
  if [[ -s "$out" ]]; then
    echo "  SKIP (exists): $rel"
    return
  fi
  echo "  GET: $rel"
  curl -L -f -s -S -o "$out" "$url" || { rm -f "$out"; echo "  FAIL: $rel ($url)"; }
}

IBM="https://www.ibm.com/docs/en/SSLTBW_3.1.0/pdf"

# --- IBM z/OS 3.1 ---
dl "ibm-zos-3.1/jcl/zOS_MVS_JCL_Reference_3.1.pdf"                               "$IBM/ieab600_v3r1.pdf" &
dl "ibm-zos-3.1/jcl/zOS_MVS_JCL_Users_Guide_3.1.pdf"                             "$IBM/ieab500_v3r1.pdf" &
dl "ibm-zos-3.1/jes2/zOS_JES2_Commands_3.1.pdf"                                  "$IBM/hasa200_v3r1.pdf" &
dl "ibm-zos-3.1/jes2/zOS_JES2_Init_and_Tuning_Guide_3.1.pdf"                     "$IBM/hasa300_v3r1.pdf" &
dl "ibm-zos-3.1/jes2/zOS_JES2_Init_and_Tuning_Reference_3.1.pdf"                 "$IBM/hasa400_v3r1.pdf" &
dl "ibm-zos-3.1/jes2/zOS_JES2_Introduction_3.1.pdf"                              "$IBM/hasa800_v3r1.pdf" &
dl "ibm-zos-3.1/tso-rexx/zOS_TSOE_Users_Guide_3.1.pdf"                           "$IBM/ikjc200_v3r1.pdf" &
dl "ibm-zos-3.1/tso-rexx/zOS_TSOE_Command_Reference_3.1.pdf"                     "$IBM/ikjc500_v3r1.pdf" &
dl "ibm-zos-3.1/tso-rexx/zOS_TSOE_Primer_3.1.pdf"                                "$IBM/ikjp100_v3r1.pdf" &
dl "ibm-zos-3.1/tso-rexx/zOS_TSOE_REXX_Users_Guide_3.1.pdf"                      "$IBM/ikjc300_v3r1.pdf" &
dl "ibm-zos-3.1/tso-rexx/zOS_TSOE_REXX_Reference_3.1.pdf"                        "$IBM/ikja300_v3r1.pdf" &
dl "ibm-zos-3.1/uss/zOS_USS_Users_Guide_3.1.pdf"                                 "$IBM/bpxa400_v3r1.pdf" &
dl "ibm-zos-3.1/uss/zOS_USS_Command_Reference_3.1.pdf"                           "$IBM/bpxa500_v3r1.pdf" &
dl "ibm-zos-3.1/uss/Using_REXX_and_zOS_USS_3.1.pdf"                              "$IBM/bpxb600_v3r1.pdf" &
dl "ibm-zos-3.1/ispf/zOS_ISPF_Reference_Summary_3.1.pdf"                         "$IBM/f54rs00_v3r1.pdf" &
dl "ibm-zos-3.1/ispf/zOS_ISPF_Planning_and_Customizing_3.1.pdf"                  "$IBM/f54pc00_v3r1.pdf" &
dl "ibm-zos-3.1/ispf/zOS_ISPF_Edit_and_Edit_Macros_3.1.pdf"                      "$IBM/f54em00_v3r1.pdf" &
dl "ibm-zos-3.1/ispf/zOS_ISPF_Services_Guide_3.1.pdf"                            "$IBM/f54sg00_v3r1.pdf" &
dl "ibm-zos-3.1/ispf/zOS_ISPF_Users_Guide_Vol1_3.1.pdf"                          "$IBM/f54ug00_v3r1.pdf" &
dl "ibm-zos-3.1/ispf/zOS_ISPF_Users_Guide_Vol2_3.1.pdf"                          "$IBM/f54u200_v3r1.pdf" &
dl "ibm-zos-3.1/ispf/zOS_SDSF_Users_Guide_3.1.pdf"                               "$IBM/isfa600_v3r1.pdf" &
wait

dl "ibm-zos-3.1/utilities/zOS_DFSMS_Access_Method_Services_Commands_3.1.pdf"     "$IBM/idai200_v3r1.pdf" &
dl "ibm-zos-3.1/utilities/zOS_DFSMSdfp_Utilities_3.1.pdf"                        "$IBM/idau100_v3r1.pdf" &
dl "ibm-zos-3.1/utilities/zOS_DFSORT_Application_Programming_Guide_3.1.pdf"      "$IBM/icea100_v3r1.pdf" &
dl "ibm-zos-3.1/utilities/zOS_DFSMS_Managing_Catalogs_3.1.pdf"                   "$IBM/idac100_v3r1.pdf" &
dl "ibm-zos-3.1/utilities/zOS_DFSMS_Using_Data_Sets_3.1.pdf"                     "$IBM/idad400_v3r1.pdf" &
dl "ibm-zos-3.1/utilities/zOS_DFSMSdss_Storage_Admin_3.1.pdf"                    "$IBM/adru000_v3r1.pdf" &
dl "ibm-zos-3.1/mvs/zOS_MVS_System_Codes_3.1.pdf"                                "$IBM/ieah700_v3r1.pdf" &
dl "ibm-zos-3.1/mvs/zOS_MVS_System_Commands_3.1.pdf"                             "$IBM/ieag100_v3r1.pdf" &
dl "ibm-zos-3.1/le/zOS_LE_Programming_Guide_3.1.pdf"                             "$IBM/ceea200_v3r1.pdf" &
dl "ibm-zos-3.1/le/zOS_LE_Programming_Reference_3.1.pdf"                         "$IBM/ceea300_v3r1.pdf" &
dl "ibm-zos-3.1/program-mgmt/zOS_MVS_Program_Management_Users_Guide_and_Ref_3.1.pdf" "$IBM/ieab100_v3r1.pdf" &
dl "ibm-zos-3.1/comm-server/zOS_Comm_Server_IP_Users_Guide_and_Commands_3.1.pdf" "$IBM/halu001_v3r1.pdf" &
dl "ibm-zos-3.1/java-jzos/JZOS_Users_Guide_v8.pdf"                               "https://public.dhe.ibm.com/software/Java/Java80/JZOS/jzos_users_guide_v8.pdf" &
dl "ibm-zos-3.1/cobol/Enterprise_COBOL_6.4_Language_Reference.pdf"               "https://publibfp.dhe.ibm.com/epubs/pdf/igy6lr40.pdf" &
dl "ibm-zos-3.1/cobol/Enterprise_COBOL_6.4_Programming_Guide.pdf"                "https://publibfp.dhe.ibm.com/epubs/pdf/igy6pg40.pdf" &
wait

# --- Broadcom ---
CA7="https://ftpdocs.broadcom.com/cadocs/0/CA%20Workload%20Automation%20CA%207%20Edition%20-%20Public%2012%200%2000-ENU/Bookshelf_Files/PDF"
dl "broadcom/ca7/CA_WA_CA7_CommandRef.pdf"                                       "$CA7/WA_CA7_CommandRef_ENU.pdf" &
dl "broadcom/ca7/CA_WA_CA7_QuickRef.pdf"                                         "$CA7/WA_CA7_QuickRef_ENU.pdf" &
dl "broadcom/ca7/CA_WA_CA7_Primer.pdf"                                           "$CA7/WA_CA7_Primer_ENU.pdf" &
dl "broadcom/ca7/CA_WA_CA7_BestPractices.pdf"                                    "$CA7/WA_CA7_BestPractices_ENU.pdf" &
dl "broadcom/ca7/CA_WA_CA7_ReportRef.pdf"                                        "$CA7/WA_CA7_ReportRef_ENU.pdf" &
dl "broadcom/sysview/SYSVIEW_17.0.pdf"                                           "https://techdocs.broadcom.com/content/dam/broadcom/techdocs/us/en/pdf/ca-mainframe-software/performance-and-storage/ca-sysview-performance-management/baseline-170/sysview-performance-management-17-00.pdf" &
dl "broadcom/elips-librarian/CA_Librarian_4.4.pdf"                               "https://techdocs.broadcom.com/content/dam/broadcom/techdocs/us/en/pdf/ca-mainframe-software/devops/ca-librarian/baseline-44/ca-librarian-4-4.pdf" &

# --- Oracle Precompilers ---
dl "oracle/Oracle_ProCOBOL_Programmers_Guide_21c.pdf"                            "https://docs.oracle.com/en/database/oracle/oracle-database/21/lnpcb/cobol-programmers-guide.pdf" &
dl "oracle/Oracle_Precompilers_Programmers_Guide_21c.pdf"                        "https://docs.oracle.com/en/database/oracle/oracle-database/21/zzpre/programmers-guide-oracle-precompilers.pdf" &

# --- Software AG Natural & Adabas ---
NAT="https://documentation.softwareag.com/natmf/9.2.2/en/webhelp/natmf-webhelp/pdf"
ADA="https://documentation.softwareag.com/adamf/8.6.1/en/webhelp/adamf-webhelp/pdf"
dl "software-ag/natural/Natural_9.2.2_Programming_Guide_MF.pdf"                  "$NAT/pg.pdf" &
dl "software-ag/natural/Natural_9.2.2_Statements_MF.pdf"                         "$NAT/sm.pdf" &
dl "software-ag/natural/Natural_9.2.2_System_Commands_MF.pdf"                    "$NAT/syscom.pdf" &
dl "software-ag/natural/Natural_9.2.2_System_Variables_MF.pdf"                   "$NAT/vari.pdf" &
dl "software-ag/natural/Natural_9.2.2_Editors_MF.pdf"                            "$NAT/edis.pdf" &
dl "software-ag/natural/Natural_9.2.2_Utilities_MF.pdf"                          "$NAT/utis.pdf" &
dl "software-ag/natural/Natural_9.3.3_First_Steps.pdf"                           "https://documentation.softwareag.com/natwin/9.3.3/en/webhelp/natwin-webhelp/pdf/firststeps.pdf" &
dl "software-ag/natural/Natural_9.3.2_Tools_and_Utilities.pdf"                   "https://documentation.softwareag.com/natux/9.3.2/en/webhelp/natux-webhelp/pdf/utis.pdf" &
dl "software-ag/adabas/Adabas_8.6.1_Concepts_and_Facilities_MF.pdf"              "$ADA/concepts.pdf" &
dl "software-ag/adabas/Adabas_8.6.1_Command_Reference_MF.pdf"                    "$ADA/comref.pdf" &
wait

echo "All downloads complete in $DEST"
