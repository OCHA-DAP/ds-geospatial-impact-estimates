#!/bin/zsh
# Reset the proof-of-concept registry on dev blob: organisation records, contact index, and the
# dated submission folders under projects/ds-geospatial-impact-estimates/spike/submissions/.
# Needs DSCI_AZ_BLOB_DEV_SAS_WRITE (the account SAS with delete) in the environment; the
# directory-scoped SPIKE_BLOB_SAS cannot delete. Dry run unless --delete is given.
set -e
PREFIX="ds-geospatial-impact-estimates/spike/submissions/"
BASE="https://imb0chd0dev.blob.core.windows.net/projects"
SAS="${DSCI_AZ_BLOB_DEV_SAS_WRITE#\?}"
[[ -n "$SAS" ]] || { echo "DSCI_AZ_BLOB_DEV_SAS_WRITE is not set" >&2; exit 1; }
# children before their directory entries (the account has a hierarchical namespace: a directory deletes only once empty)
names=$(curl -sf "$BASE?restype=container&comp=list&prefix=$PREFIX&$SAS" | grep -o '<Name>[^<]*</Name>' | sed 's/<[^>]*>//g' | sort -r)
[[ -n "$names" ]] || { echo "nothing under $PREFIX"; exit 0; }
n=$(echo "$names" | wc -l | tr -d ' ')
if [[ "$1" != "--delete" ]]; then echo "would delete $n blobs (pass --delete to do it):"; echo "$names" | sed "s#^$PREFIX#  #"; exit 0; fi
echo "$names" | while read -r name; do
  code=$(curl -s -o /dev/null -w '%{http_code}' -X DELETE "$BASE/$name?$SAS")
  [[ "$code" == "202" ]] || { echo "delete failed ($code): $name" >&2; exit 1; }
done
echo "deleted $n blobs under $PREFIX"
