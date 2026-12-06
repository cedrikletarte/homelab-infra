<?php
// Nextcloud's configuration, read after the config.php it writes, and winning over it: what is
// here cannot be changed from the administration or occ. Private values come from the stack's
// environment (compose.yaml). Mounted read-only: the image does not copy its own config files
// into a config folder that is not empty, so their settings (apps, caches) are here.
$CONFIG = [
  // Kept from the AIO: secret encrypts the TOTP secrets and the app passwords, instanceid
  // names the appdata folder of the data directory.
  'secret' => getenv('NEXTCLOUD_SECRET'),
  'passwordsalt' => getenv('NEXTCLOUD_PASSWORDSALT'),
  'instanceid' => getenv('NEXTCLOUD_INSTANCEID'),

  'dbtype' => 'pgsql',
  'dbhost' => 'database',
  'dbname' => 'nextcloud_database',
  'dbuser' => 'oc_nextcloud',
  'dbpassword' => getenv('NEXTCLOUD_DB_PASSWORD'),
  'dbtableprefix' => 'oc_',
  'datadirectory' => '/mnt/ncdata',

  'apps_paths' => [
    ['path' => '/var/www/html/apps', 'url' => '/apps', 'writable' => false],
    ['path' => '/var/www/html/custom_apps', 'url' => '/custom_apps', 'writable' => true],
  ],
  'memcache.local' => '\OC\Memcache\APCu',
  'memcache.distributed' => '\OC\Memcache\Redis',
  'memcache.locking' => '\OC\Memcache\Redis',
  'redis' => ['host' => 'redis', 'port' => 6379],

  // The public name, through the tunnel, and the private one, for large files (Cloudflare
  // refuses requests above 100 MB). No overwritehost: each name keeps its own links.
  'trusted_domains' => [getenv('NEXTCLOUD_PUBLIC_HOST'), getenv('NEXTCLOUD_PRIVATE_HOST')],
  'overwrite.cli.url' => 'https://' . getenv('NEXTCLOUD_PUBLIC_HOST'),
  'overwriteprotocol' => 'https',
  'htaccess.RewriteBase' => '/',
  // Requests come from Traefik, in the Platform VM. The visitor is the rightmost address of
  // X-Forwarded-For that is not a private one: from the tunnel, Cloudflare appends it.
  'trusted_proxies' => ['127.0.0.1', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'],
  'forwarded_for_headers' => ['HTTP_X_FORWARDED_FOR'],

  // Major versions are merged by hand (a new image), never from the web.
  'updatechecker' => false,
  'upgrade.disable-web' => true,

  // Logs on the container's output, read in Dozzle.
  'log_type' => 'errorlog',
  'loglevel' => 2,

  // The night window starts at 01:00 in Toronto: 06:00 UTC in winter.
  'maintenance_window_start' => 6,
  'default_phone_region' => 'CA',

  // Kept from the AIO.
  'trashbin_retention_obligation' => 'auto, 30',
  'versions_retention_obligation' => 'auto, 30',
  'activity_expire_days' => 30,
  'share_folder' => '/Shared',
  'simpleSignUpLink.shown' => false,
  'preview_max_x' => 2048,
  'preview_max_y' => 2048,
  'jpeg_quality' => 60,
];
