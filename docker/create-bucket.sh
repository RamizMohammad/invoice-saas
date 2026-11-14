#!/bin/sh
# Wait for the local S3 service and create the documents bucket if missing.
attempt=0
while [ "$attempt" -lt 30 ]; do
  if aws --endpoint-url "$ENDPOINT" s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
    echo "Bucket $BUCKET ready"
    exit 0
  fi
  aws --endpoint-url "$ENDPOINT" s3 mb "s3://$BUCKET" 2>/dev/null && echo "Bucket $BUCKET created" && exit 0
  attempt=$((attempt + 1))
  sleep 2
done
echo "S3 at $ENDPOINT did not become ready" >&2
exit 1
