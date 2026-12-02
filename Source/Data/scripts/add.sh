#!/bin/bash
set -euo pipefail
python3 -m curation.builders.occurrence_counter -j 1 <(echo $@) > cand.occ
test -e cand.occ || exit 1
if grep "^$1 " phrase.occ; then
  grep "^$1 " BPMFMappings.txt
  exit 0
fi
python3 -m curation.builders.reading_guesser >> BPMFMappings.txt
cat cand.occ >> phrase.occ
echo added
tail -n1 phrase.occ BPMFMappings.txt |grep -v -e '==' -e '^$'
make check sort data.txt > /dev/null 2>&1
