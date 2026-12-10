// SPDX-License-Identifier: Apache-2.0

pub const SPEED_TO_TEST_CAN_ID: u32 = 0x321;
pub const SPEED_FROM_TEST_CAN_ID: u32 = 0x322;
pub const MAX_SPEED_KMH: f32 = 300.0;

include!("can_dbc_generated.rs");

pub const HORN_TO_TEST_CAN_ID: u32 = HORN_TARGET_CAN_ID;
pub const HORN_FROM_TEST_CAN_ID: u32 = HORN_FEEDBACK_CAN_ID;

pub fn encode_horn(active: bool) -> Result<Vec<u8>, &'static str> {
    encode_horn_signal(active, HORN_TARGET_DLC, HORN_TARGET_START_BIT)
}

pub fn decode_horn(payload: &[u8]) -> Result<bool, &'static str> {
    decode_horn_signal(payload, HORN_FEEDBACK_DLC, HORN_FEEDBACK_START_BIT)
}

fn encode_horn_signal(active: bool, dlc: usize, start_bit: usize) -> Result<Vec<u8>, &'static str> {
    if dlc == 0 || dlc > 8 || start_bit >= dlc * 8 {
        return Err("horn DBC signal does not fit its CAN message");
    }
    let mut payload = vec![0; dlc];
    if active {
        payload[start_bit / 8] |= 1 << (start_bit % 8);
    }
    Ok(payload)
}

fn decode_horn_signal(
    payload: &[u8],
    dlc: usize,
    start_bit: usize,
) -> Result<bool, &'static str> {
    if payload.len() != dlc || dlc == 0 || dlc > 8 || start_bit >= dlc * 8 {
        return Err("horn CAN payload does not match the DBC message");
    }
    let signal_mask = 1 << (start_bit % 8);
    let signal_byte = payload[start_bit / 8];
    if signal_byte != 0 && signal_byte != signal_mask {
        return Err("horn CAN payload has nonzero unused signal bits");
    }
    if payload
        .iter()
        .enumerate()
        .any(|(index, byte)| index != start_bit / 8 && *byte != 0)
    {
        return Err("horn CAN payload has nonzero unused bytes");
    }
    Ok(payload[start_bit / 8] & signal_mask != 0)
}

pub fn encode_speed_kmh(speed: f32) -> Result<[u8; 4], &'static str> {
    validate_speed_kmh(speed)?;
    Ok(speed.to_le_bytes())
}

pub fn decode_speed_kmh(payload: &[u8]) -> Result<f32, &'static str> {
    let bytes: [u8; 4] = payload
        .try_into()
        .map_err(|_| "Vehicle.Speed CAN payload must contain exactly four bytes")?;
    let speed = f32::from_le_bytes(bytes);
    validate_speed_kmh(speed)?;
    Ok(speed)
}

fn validate_speed_kmh(speed: f32) -> Result<(), &'static str> {
    if speed.is_finite() && (0.0..=MAX_SPEED_KMH).contains(&speed) {
        Ok(())
    } else {
        Err("Vehicle.Speed must be finite and between 0 and 300 km/h")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn horn_accepts_both_states_and_rejects_malformed_payloads() {
        assert_eq!(encode_horn(false), Ok(vec![0]));
        assert_eq!(encode_horn(true), Ok(vec![1]));
        assert_eq!(decode_horn(&[0]), Ok(false));
        assert_eq!(decode_horn(&[1]), Ok(true));
        for payload in [&[][..], &[2][..], &[1, 0][..]] {
            assert!(decode_horn(payload).is_err());
        }
    }

    #[test]
    fn speed_round_trips_as_little_endian_float32() {
        let payload = encode_speed_kmh(42.5).unwrap();
        assert_eq!(payload, 42.5_f32.to_le_bytes());
        assert_eq!(decode_speed_kmh(&payload).unwrap(), 42.5);
    }

    #[test]
    fn rejects_invalid_speed_values_and_payload_lengths() {
        for speed in [-0.1, 300.1, f32::NAN, f32::INFINITY] {
            assert!(encode_speed_kmh(speed).is_err());
        }

        assert!(decode_speed_kmh(&[1, 2, 3]).is_err());
        assert!(decode_speed_kmh(&f32::NAN.to_le_bytes()).is_err());
    }
}
