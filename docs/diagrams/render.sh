#!/bin/sh
# Renders every view (*.d2, but common.d2) into rendered/<view>.svg, logos included.
# Needs Podman or Docker, nothing else: ./render.sh
set -eu

cd "$(dirname "$0")"
image=docker.io/terrastruct/d2:v0.10.1

if command -v podman >/dev/null 2>&1; then
    # Podman's root is the current user, who then owns the files.
    engine="podman run --user 0:0"
else
    engine="docker run --user $(id -u):$(id -g)"
fi

mkdir -p rendered
for view in *.d2; do
    [ "$view" = common.d2 ] && continue
    # label=disable: SELinux would refuse the mounted folder (Fedora).
    $engine --rm --network none --security-opt label=disable \
        -v "$PWD:/work" -w /work "$image" "$view" "rendered/${view%.d2}.svg"
done
