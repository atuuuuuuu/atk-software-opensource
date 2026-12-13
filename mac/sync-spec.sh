#!/bin/sh
# The Mac app bundles a copy of the shared spec; atk/web/atk.json is the original.
cp "$(dirname "$0")/../atk/web/atk.json" "$(dirname "$0")/Sources/ATKCore/Resources/atk.json"
