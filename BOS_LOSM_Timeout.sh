#!/bin/bash
#
# BOS_LOSM_Timeout
#
# Linux shell script to kill LibreOffice ServiceManager after a timeout
#
# This is called from the BOS (BibleOrganizationalSystem) Formats/ODFBible.py (on Linux only)
#
# Written: February 2018 by R.J. Hunt
#
# Last modified: 2026-12-14 by RJH
#
# Usage: BOS_LOSM_Timeout.sh [seconds]   (default 200)
# Public domain
#

# Timeout should be the maximum it takes to process one long book
#   (BibleWriter.toODF passes a timeout based on the length of the book)
/bin/sleep "${1:-200}s"

# Hopefully this script will be killed before it gets this far
/usr/bin/pkill -kill -f "ServiceManager"
