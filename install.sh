#!/bin/sh
set -e
if command -v pkg >/dev/null 2>&1; then
  command -v python >/dev/null 2>&1 || pkg install -y python
  command -v git >/dev/null 2>&1 || pkg install -y git
fi
[ -d Project-Ruche ] || git clone https://github.com/h12eheh/Project-Ruche
cd Project-Ruche
git pull -q || true
python -m ruche setup
