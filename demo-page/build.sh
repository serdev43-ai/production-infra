#!/bin/sh
# Collects the files of the page: ./demo-page/build.sh <folder>
set -eu
cd "$(dirname "$0")"
mkdir -p "$1"
cp -R index.html style.css app.js explain.js rules.json data "$1"
