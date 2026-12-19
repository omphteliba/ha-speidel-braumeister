"""Display context reaches the actual current-step sensor without changing status."""
from unittest.mock import MagicMock

import pytest
from homeassistant.components.sensor import SensorEntityDescription

from custom_components.speidel_braumeister.brew_display import brew_display
from custom_components.speidel_braumeister.sensor import SpeidelBraumeisterSensor


@pytest.mark.parametrize(('code', 'flags'), [(3010, '0D0'), (3010, '120'), (2120, '000')])
def test_current_step_exposes_display_context(code, flags):
    fields = ['0', '17:42', 'C', str(code), '960', '94.5', '600', '23',
              '1', '0', '0', '0', '100', 'A00S', 'qH', flags, '0', '3599']
    data = brew_display(fields)
    data.update(remaining_seconds=577, start_delay_seconds=3599, heating='on', pump='off')
    coordinator = MagicMock(data=data, machine_uuid='TEST')
    sensor = SpeidelBraumeisterSensor(coordinator, SensorEntityDescription(key='current_step'))
    assert sensor.native_value == data['current_step']
    keys = {'display_clock', 'display_pump_flag', 'display_heater_flag',
            'display_time_target_seconds', 'display_time_elapsed_seconds',
            'display_button_labels', 'display_editor_flags', 'display_start_delay_seconds'}
    assert keys <= sensor.extra_state_attributes.keys()
    assert all(sensor.extra_state_attributes[key] == data[key] for key in keys)
    status = SpeidelBraumeisterSensor(coordinator, SensorEntityDescription(key='process_status'))
    assert status.extra_state_attributes == {
        'remaining_seconds': 577, 'start_delay_seconds': 3599, 'heating': 'on', 'pump': 'off',
    }
    coordinator.data = {}
    assert sensor.extra_state_attributes is None


def test_fast_changing_attributes_are_not_recorded():
    unrecorded = SpeidelBraumeisterSensor._unrecorded_attributes
    assert {'display_clock', 'display_time_elapsed_seconds', 'display_start_delay_seconds',
            'remaining_seconds', 'start_delay_seconds'} <= unrecorded
    assert 'display_button_labels' not in unrecorded


def test_next_hop_addition_sensor():
    from custom_components.speidel_braumeister.const import SENSOR_TYPES

    description = next(d for d in SENSOR_TYPES if d.key == 'next_hop_addition')
    assert (description.native_unit_of_measurement, description.device_class) == ('min', 'duration')
    hop = {'minutes': 40, 'number': 2, 'total': 2, 'minutes_before_end': 20}
    coordinator = MagicMock(data={'next_hop_addition': hop}, machine_uuid='TEST')
    sensor = SpeidelBraumeisterSensor(coordinator, description)
    assert sensor.native_value == 40
    assert sensor.extra_state_attributes == {'number': 2, 'total': 2, 'minutes_before_end': 20}
    coordinator.data = {'next_hop_addition': None}
    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {'number': None, 'total': None, 'minutes_before_end': None}
