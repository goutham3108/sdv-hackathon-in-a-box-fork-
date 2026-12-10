// SPDX-License-Identifier: Apache-2.0

include!("volvo_dbc_generated.rs");

pub fn decode_speed_set(payload: &[u8]) -> Result<Option<f32>, &'static str> {
    if payload.len() != VOLVO_SPEEDSET_DLC {
        return Err("Volvo CAN payload length does not match the DBC");
    }
    let raw = payload[VOLVO_SPEEDSET_BYTE_INDEX];
    if raw < VOLVO_SPEEDSET_MIN_RAW || raw > VOLVO_SPEEDSET_MAX_VALID_RAW {
        return Ok(None);
    }
    Ok(Some(f32::from(raw)))
}

pub fn encode_speed_set(
    value: f32,
    previous_payload: Option<&[u8]>,
) -> Result<Vec<u8>, &'static str> {
    if !value.is_finite() || value.fract() != 0.0 {
        return Err("CruiseControl.SpeedSet must be a finite integer");
    }
    if value < f32::from(VOLVO_SPEEDSET_MIN_RAW)
        || value > f32::from(VOLVO_SPEEDSET_MAX_VALID_RAW)
    {
        return Err("CruiseControl.SpeedSet is outside the valid Volvo CAN range");
    }

    let mut payload = match previous_payload {
        Some(previous) if previous.len() == VOLVO_SPEEDSET_DLC => previous.to_vec(),
        Some(_) => return Err("previous Volvo CAN payload length does not match the DBC"),
        None => vec![0; VOLVO_SPEEDSET_DLC],
    };
    payload[VOLVO_SPEEDSET_BYTE_INDEX] = value as u8;
    Ok(payload)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decodes_only_documented_speed_set_values() {
        let mut payload = vec![0; VOLVO_SPEEDSET_DLC];
        payload[VOLVO_SPEEDSET_BYTE_INDEX] = 80;
        assert_eq!(decode_speed_set(&payload), Ok(Some(80.0)));

        payload[VOLVO_SPEEDSET_BYTE_INDEX] = VOLVO_SPEEDSET_MAX_VALID_RAW + 1;
        assert_eq!(decode_speed_set(&payload), Ok(None));
        assert!(decode_speed_set(&[]).is_err());
    }

    #[test]
    fn encodes_speed_set_and_preserves_other_signals() {
        let mut previous = vec![0xA5; VOLVO_SPEEDSET_DLC];
        previous[VOLVO_SPEEDSET_BYTE_INDEX] = 20;
        let encoded = encode_speed_set(90.0, Some(&previous)).unwrap();
        assert_eq!(encoded[VOLVO_SPEEDSET_BYTE_INDEX], 90);
        for index in 0..encoded.len() {
            if index != VOLVO_SPEEDSET_BYTE_INDEX {
                assert_eq!(encoded[index], previous[index]);
            }
        }
        assert!(encode_speed_set(250.0, None).is_err());
        assert!(encode_speed_set(80.5, None).is_err());
    }
}
