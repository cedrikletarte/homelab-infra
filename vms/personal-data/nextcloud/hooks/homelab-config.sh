#!/bin/sh
# Run by the image's entrypoint, as www-data, before the first install and at every start: puts
# homelab.config.php in the config folder, last in alphabetical order so that it wins over the
# image's own config files. A bind mount there instead would leave the folder to root.
set -eu
cp /homelab/homelab.config.php /var/www/html/config/zz-homelab.config.php
