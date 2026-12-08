#!/usr/bin/env bash
# One-time setup for the Phoebus oracle tests (pytest -m phoebus_oracle).
#
# Usage: tests/phoebus_oracle/setup.sh <cache-dir>
#
# Needs a JDK 21 or newer (JAVA_HOME) and Maven (mvn on PATH, or MVN=/path/to/mvn).
# Copies the Phoebus jars named in oracle/pom.xml into <cache-dir>/lib and links the
# JDK as <cache-dir>/jdk. MAVEN_REPO (default <cache-dir>/m2) is the local Maven
# repository used for the download. Then:
#
#   export PHOEBUS_ORACLE_HOME=<cache-dir>
set -euo pipefail

if [ $# -ne 1 ]; then
    echo "usage: $0 <cache-dir>" >&2
    exit 2
fi
: "${JAVA_HOME:?set JAVA_HOME to a JDK 21 or newer}"
if [ ! -x "$JAVA_HOME/bin/javac" ]; then
    echo "$JAVA_HOME/bin/javac not found: JAVA_HOME must name a JDK" >&2
    exit 1
fi

here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$1"
cache="$(cd "$1" && pwd)"
repo="${MAVEN_REPO:-$cache/m2}"

rm -rf "$cache/lib"
"${MVN:-mvn}" -q -f "$here/oracle/pom.xml" -Dmaven.repo.local="$repo" \
    dependency:copy-dependencies -DoutputDirectory="$cache/lib" -DincludeScope=runtime
ln -sfn "$JAVA_HOME" "$cache/jdk"
echo "Phoebus oracle ready: export PHOEBUS_ORACLE_HOME=$cache"
