"""Constants for the Speidel Braumeister integration."""

from typing import Final

from homeassistant.helpers.entity import EntityCategory

from homeassistant.components.sensor import SensorEntityDescription
from homeassistant.components.binary_sensor import BinarySensorEntityDescription

# Integration domain
DOMAIN: Final = "speidel_braumeister"

# Enum sensor states, translated via strings.json (anything else -> no state / unknown)
ACTUATOR_STATES: Final = ["on", "off"]
CONNECTION_STATES: Final = ["online", "offline", "invalid_uuid"]
PAYMENT_STATES: Final = ["yes", "no"]
PROCESS_STATES: Final = ["idle", "waiting", "running", "paused", "finished", "aborted"]

# Manufacturer and device info
MANUFACTURER: Final = "Speidel"
NAME: Final = "Braumeister"

# Configuration keys
CONF_USERNAME: Final = "username"
CONF_PASSWORD: Final = "password"
CONF_MACHINE_UUID: Final = "machine_uuid"
CONF_SCAN_INTERVAL: Final = "scan_interval"

# Default values
DEFAULT_SCAN_INTERVAL: Final = 30  # seconds

# Braumeister Bridge app (local receiver for the device's cloud traffic)
BRIDGE_STATUS_URL: Final = "http://127.0.0.1:8642/api/status"
BRIDGE_RECIPES_URL: Final = "http://127.0.0.1:8642/api/recipes"
BRIDGE_MAX_AGE: Final = 30  # seconds; older messages mean the device is not sending

# API configuration
API_BASE_URL: Final = "https://api.cloud.myspeidel.com/v1.0"
WEB_API_BASE_URL: Final = "https://www.myspeidel.com/braumeister"

# Sensor types using SensorEntityDescription
# Note: Names are provided via translations (strings.json and translations/*.json)
SENSOR_TYPES: Final[tuple[SensorEntityDescription, ...]] = (
    SensorEntityDescription(
        key="rtc_offset",
        translation_key="rtc_offset",
        native_unit_of_measurement="min",
        state_class="measurement",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="connection_status",
        translation_key="connection_status",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class="enum",
        options=CONNECTION_STATES,
    ),
    SensorEntityDescription(
        key="payment_required",
        translation_key="payment_required",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        device_class="enum",
        options=PAYMENT_STATES,
    ),
    SensorEntityDescription(
        key="temperature",
        translation_key="temperature",
        native_unit_of_measurement="°C",
        device_class="temperature",
        state_class="measurement",
    ),
    SensorEntityDescription(
        key="target_temperature",
        translation_key="target_temperature",
        native_unit_of_measurement="°C",
        device_class="temperature",
        state_class="measurement",
    ),
    SensorEntityDescription(
        key="pump_status",
        translation_key="pump_status",
        device_class="enum",
        options=ACTUATOR_STATES,
    ),
    SensorEntityDescription(
        key="heating_status",
        translation_key="heating_status",
        device_class="enum",
        options=ACTUATOR_STATES,
    ),
    SensorEntityDescription(
        key="process_status",
        translation_key="process_status",
        device_class="enum",
        options=PROCESS_STATES,
    ),
    SensorEntityDescription(
        key="current_phase",
        translation_key="current_phase",
    ),
    SensorEntityDescription(
        key="elapsed_time",
        translation_key="elapsed_time",
        native_unit_of_measurement="s",
        device_class="duration",
    ),
    SensorEntityDescription(
        key="remaining_time",
        translation_key="remaining_time",
        native_unit_of_measurement="min",
        device_class="duration",
    ),
    SensorEntityDescription(
        key="next_hop_addition",
        translation_key="next_hop_addition",
        native_unit_of_measurement="min",
        device_class="duration",
    ),
    SensorEntityDescription(
        key="brew_name",
        translation_key="brew_name",
    ),
    SensorEntityDescription(
        key="device_type",
        translation_key="device_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    SensorEntityDescription(
        key="device_mode",
        translation_key="device_mode",
        entity_registry_enabled_default=False,
    ),
    SensorEntityDescription(
        key="current_step",
        translation_key="current_step",
    ),
    SensorEntityDescription(
        key="progress",
        translation_key="progress",
        native_unit_of_measurement="%",
        state_class="measurement",
    ),
    SensorEntityDescription(
        key="last_online",
        translation_key="last_online",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="device_recipes",
        translation_key="device_recipes",
    ),
)

# Binary sensor types using BinarySensorEntityDescription
# Note: Names are provided via translations (strings.json and translations/*.json)
BINARY_SENSOR_TYPES: Final[tuple[BinarySensorEntityDescription, ...]] = (
    BinarySensorEntityDescription(
        key="connection_warning",
        translation_key="connection_warning",
        device_class="problem",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BinarySensorEntityDescription(
        key="rtc_warning",
        translation_key="rtc_warning",
        device_class="problem",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BinarySensorEntityDescription(
        key="alarm",
        translation_key="alarm",
    ),
)

CONF_LOCAL_ONLY: Final = "local_only"
LOCAL_SCAN_INTERVAL: Final = 5
