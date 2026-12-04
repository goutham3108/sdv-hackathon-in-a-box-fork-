// SPDX-License-Identifier: Apache-2.0

use score_com::{CommData, ProviderInfo, Publisher, Reloc, Subscriber};
use std::io;

#[derive(Debug, Reloc, CommData)]
#[repr(C, align(16))]
#[comm_data(id = "HighBeamCommand")]
pub struct HighBeamCommand {
    pub size: usize,
    pub padding: [u8; 8],
    pub data: [u8; 16],
}

impl HighBeamCommand {
    pub fn boolean(&self) -> io::Result<bool> {
        match (self.size, self.data[0]) {
            (1, 0) => Ok(false),
            (1, 1) => Ok(true),
            _ => Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "horn SHM command must contain one byte, 0 or 1",
            )),
        }
    }
}

#[derive(Debug, Reloc, CommData)]
#[repr(C)]
#[comm_data(id = "HighBeamState")]
pub struct HighBeamState {
    pub value: bool,
}

score_com::interface!(interface BodyControlModuleTx {
    Id = "BodyControlModuleTx",
    horn_state: Event<HighBeamCommand>,
});

score_com::interface!(interface BodyControlModuleRx {
    Id = "BodyControlModuleRx",
    horn_state: Event<HighBeamState>,
});
