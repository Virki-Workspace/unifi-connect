"""Constants for UniFi Connect Signage (unofficial)."""

from datetime import timedelta

DOMAIN = "unifi_connect_signage"
MANUFACTURER = "Ubiquiti"

CONF_VERIFY_SSL = "verify_ssl"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 10
CONTENT_REFRESH = timedelta(minutes=5)  # playlists and layouts change less often than screen state

PLATFORMS = ["binary_sensor", "button", "image", "number", "select", "sensor", "switch"]

# Connect mode names <-> what Home Assistant shows
MODE_OPTIONS = {"digitalSignage": "signage", "web": "web", "app": "app"}
